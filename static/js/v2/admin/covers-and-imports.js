/**
 * Módulos administrativos: Central de Capas (`/admin/covers`) e
 * Importação & Upload Web (`/admin/imports`) — Subfases 13.8.4, 13.8.6 e 13.8.7.
 */
import { apiFetch } from "../core/http.js";
import {
  createButton,
  createEmptyState,
  createErrorState,
  createLoadingState,
  createPageHeader,
  createProgressBar,
  createSectionHeader,
  showToast,
} from "../components/ui.js";
import { formatBytes, pluralPt, translateCoverTypePt, translateStatusPt } from "./overview-and-sources.js";

function readCsrfCookie() {
  const m = document.cookie.match(/(?:^|;\s*)lectoria_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

// =========================================================================
// 1. Central de Gerenciamento de Capas (`/admin/covers`)
// =========================================================================
export async function renderAdminCoversView(main, ctx) {
  let filterType = "all";
  let query = "";

  async function paint() {
    main.innerHTML = "";
    main.appendChild(
      createPageHeader({
        title: "Gerenciamento de capas",
        subtitle: "Extraia capas de EPUB, escolha páginas de PDF, envie imagens personalizadas, restaure capas anteriores ou regenere derivados WebP.",
        actions: [
          createButton({
            label: "Regenerar derivados WebP",
            variant: "secondary",
            onClick: async () => {
              try {
                const res = await apiFetch("/api/v2/admin/covers/regenerate", { method: "POST" });
                showToast(`Derivados regeneráveis limpos (${res.regenerated_count || 0})`);
              } catch (err) {
                showToast(err.message || "Falha ao regenerar derivados");
              }
            },
          }),
        ],
      })
    );
    main.appendChild(createLoadingState("Carregando capas..."));

    try {
      const qs = new URLSearchParams({ filter_type: filterType, limit: "36" });
      if (query) qs.set("q", query);
      const res = await apiFetch(`/api/v2/admin/covers?${qs.toString()}`);
      const items = res.items || [];

      main.innerHTML = "";
      main.appendChild(
        createPageHeader({
          title: "Gerenciamento de capas",
          subtitle: `${pluralPt(res.total || 0, "obra exibida", "obras exibidas")} · Originais PDF/EPUB nunca são modificados.`,
          actions: [
            createButton({
              label: "Regenerar derivados WebP",
              variant: "secondary",
              onClick: async () => {
                const r = await apiFetch("/api/v2/admin/covers/regenerate", { method: "POST" });
                showToast(`Derivados limpos para regeneração sob demanda (${r.regenerated_count || 0})`);
              },
            }),
          ],
        })
      );

      const bar = document.createElement("div");
      bar.className = "v2-tab-strip";
      for (const [k, l] of [["all", "Todas"], ["missing", "Sem capa"], ["custom", "Personalizadas"], ["extracted", "Extraídas"]]) {
        bar.appendChild(
          createButton({
            label: l,
            variant: filterType === k ? "primary" : "secondary",
            size: "sm",
            onClick: () => { filterType = k; paint(); },
          })
        );
      }
      const inp = document.createElement("input");
      inp.className = "v2-input";
      inp.style.maxWidth = "260px";
      inp.placeholder = "Filtrar por título...";
      inp.value = query;
      inp.addEventListener("change", () => { query = inp.value.trim(); paint(); });
      bar.appendChild(inp);
      main.appendChild(bar);

      if (items.length === 0) {
        main.appendChild(createEmptyState({ title: "Nenhuma capa encontrada", description: "Altere o filtro acima." }));
        return;
      }

      const grid = document.createElement("div");
      grid.className = "v2-editorial-grid";
      for (const b of items) {
        const card = document.createElement("article");
        card.className = "v2-editorial-card";

        const top = document.createElement("div");
        top.style.display = "flex";
        top.style.gap = "12px";

        const img = document.createElement("img");
        img.src = `${b.cover_url}&t=${Date.now()}`;
        img.alt = `Capa de ${b.title}`;
        img.style.width = "64px";
        img.style.height = "96px";
        img.style.objectFit = "cover";
        img.style.borderRadius = "6px";
        img.style.flexShrink = "0";

        const info = document.createElement("div");
        const t = document.createElement("h3");
        t.className = "v2-editorial-card-title";
        t.textContent = b.title;
        const meta = document.createElement("div");
        meta.className = "v2-editorial-card-meta";
        meta.textContent = `Origem: ${translateCoverTypePt(b.cover_type)} · ${(b.format || "pdf").toUpperCase()}`;
        info.append(t, meta);
        top.append(img, info);

        const acts = document.createElement("div");
        acts.className = "v2-form-row";

        // Upload manual de capa
        const fileInp = document.createElement("input");
        fileInp.type = "file";
        fileInp.accept = "image/png,image/jpeg,image/webp";
        fileInp.style.display = "none";
        fileInp.addEventListener("change", async () => {
          const f = fileInp.files && fileInp.files[0];
          if (!f) return;
          try {
            const buf = await f.arrayBuffer();
            const r = await fetch(`/api/v2/admin/covers/${encodeURIComponent(b.id)}/upload`, {
              method: "POST",
              headers: {
                "Content-Type": f.type || "application/octet-stream",
                "X-CSRF-Token": readCsrfCookie(),
              },
              body: buf,
            });
            if (!r.ok) {
              const errJson = await r.json().catch(() => ({}));
              throw new Error(errJson.detail || `Erro HTTP ${r.status}`);
            }
            showToast("Capa personalizada aplicada");
            paint();
          } catch (err) {
            showToast(err.message || "Falha no upload da capa");
          }
        });
        acts.appendChild(fileInp);
        acts.appendChild(createButton({ label: "Enviar imagem", variant: "secondary", size: "sm", onClick: () => fileInp.click() }));

        if ((b.format || "").toLowerCase() === "epub") {
          acts.appendChild(
            createButton({
              label: "Extrair do EPUB",
              variant: "secondary",
              size: "sm",
              onClick: async () => {
                try {
                  await apiFetch(`/api/v2/admin/covers/${encodeURIComponent(b.id)}/extract-epub`, { method: "POST" });
                  showToast("Capa extraída do EPUB");
                  paint();
                } catch (err) {
                  showToast(err.message || "Falha ao extrair capa EPUB");
                }
              },
            })
          );
        } else {
          acts.appendChild(
            createButton({
              label: "Usar pág. 1 do PDF",
              variant: "secondary",
              size: "sm",
              onClick: async () => {
                try {
                  await apiFetch(`/api/v2/admin/covers/${encodeURIComponent(b.id)}/extract-pdf-page`, {
                    method: "POST",
                    body: { page_number: 1 },
                  });
                  showToast("Capa extraída da página 1");
                  paint();
                } catch (err) {
                  showToast(err.message || "Sem imagem extraível na pág. 1");
                }
              },
            })
          );
        }

        if (b.has_previous_backup) {
          acts.appendChild(
            createButton({
              label: "Restaurar anterior",
              variant: "secondary",
              size: "sm",
              onClick: async () => {
                try {
                  await apiFetch(`/api/v2/admin/covers/${encodeURIComponent(b.id)}/restore`, { method: "POST" });
                  showToast("Capa anterior restaurada");
                  paint();
                } catch (err) {
                  showToast(err.message || "Falha ao restaurar");
                }
              },
            })
          );
        }

        card.append(top, acts);
        grid.appendChild(card);
      }
      main.appendChild(grid);
    } catch (err) {
      main.innerHTML = "";
      main.appendChild(createErrorState({ title: "Erro ao carregar capas", description: err.message, onRetry: paint }));
    }
  }

  await paint();
}

// =========================================================================
// 2. Importação e Upload Web (`/admin/imports`) — Subfases 13.8.6 & 13.8.7
// =========================================================================
export async function renderAdminImportsView(main, ctx) {
  let activeXhr = null;

  async function paint() {
    main.innerHTML = "";
    main.appendChild(
      createPageHeader({
        title: "Importação e upload web",
        subtitle: "Envie PDFs e EPUBs diretamente pelo navegador (desktop, celular ou tablet) para destinos gerenciados autorizados.",
      })
    );
    main.appendChild(createLoadingState("Carregando destinos autorizados e tarefas..."));

    try {
      const [destRes, jobsRes] = await Promise.all([
        apiFetch("/api/v2/imports/destinations"),
        apiFetch("/api/v2/imports/jobs?limit=30"),
      ]);
      const writableDests = (destRes.destinations || []).filter((d) => d.writable && d.can_upload);
      const jobs = jobsRes.jobs || [];
      const maxMb = Math.round((destRes.max_upload_bytes || 262144000) / (1024 * 1024));

      main.innerHTML = "";
      main.appendChild(
        createPageHeader({
          title: "Importação e upload web",
          subtitle: `Streaming incremental até ${maxMb} MiB por arquivo · Validação estrutural, anti-duplicidade e processamento assíncrono.`,
          actions: [
            createButton({ label: "Atualizar fila", variant: "secondary", onClick: paint }),
          ],
        })
      );

      if (writableDests.length === 0) {
        main.appendChild(
          createEmptyState({
            title: "Nenhum destino gravável configurado",
            description: "As fontes externas existentes são somente para leitura (:ro). Crie uma biblioteca gerenciada gravável para habilitar o upload web.",
            action: createButton({
              label: "Criar destino gravável em Bibliotecas",
              variant: "primary",
              onClick: () => ctx.navigate("/admin/libraries"),
            }),
          })
        );
      } else {
        const box = document.createElement("section");
        box.className = "v2-form-card";

        const row = document.createElement("div");
        row.className = "v2-form-row";

        const fDest = document.createElement("div");
        fDest.className = "v2-field";
        const lDest = document.createElement("label");
        lDest.htmlFor = "v2-up-dest";
        lDest.textContent = "Destino autorizado";
        const sDest = document.createElement("select");
        sDest.id = "v2-up-dest";
        sDest.className = "v2-select";
        for (const d of writableDests) {
          const o = document.createElement("option");
          o.value = String(d.source_id);
          o.textContent = d.name;
          sDest.appendChild(o);
        }
        fDest.append(lDest, sDest);

        const fSub = document.createElement("div");
        fSub.className = "v2-field";
        const lSub = document.createElement("label");
        lSub.htmlFor = "v2-up-sub";
        lSub.textContent = "Subdiretório opcional";
        const iSub = document.createElement("input");
        iSub.id = "v2-up-sub";
        iSub.className = "v2-input";
        iSub.placeholder = "Ex.: filosofia/2026";
        fSub.append(lSub, iSub);

        row.append(fDest, fSub);
        box.appendChild(row);

        // Área de drag-and-drop e seleção múltipla
        const dropZone = document.createElement("div");
        dropZone.id = "v2-upload-dropzone";
        dropZone.style.border = "2px dashed var(--v2-border-strong)";
        dropZone.style.borderRadius = "10px";
        dropZone.style.padding = "1.5rem";
        dropZone.style.textAlign = "center";
        dropZone.style.cursor = "pointer";

        const dzText = document.createElement("p");
        dzText.className = "v2-editorial-copy";
        dzText.style.margin = "0 0 0.75rem";
        dzText.textContent = "Arraste arquivos PDF ou EPUB aqui, ou clique para selecionar um ou vários arquivos.";

        const fileInput = document.createElement("input");
        fileInput.id = "v2-upload-file-input";
        fileInput.type = "file";
        fileInput.multiple = true;
        fileInput.accept = ".pdf,.epub,application/pdf,application/epub+zip";
        fileInput.style.display = "none";

        const pickBtn = createButton({
          label: "Selecionar PDF / EPUB",
          variant: "primary",
          onClick: (e) => { e.stopPropagation(); fileInput.click(); },
        });
        dropZone.append(dzText, pickBtn, fileInput);
        dropZone.addEventListener("click", () => fileInput.click());
        dropZone.addEventListener("dragover", (e) => { e.preventDefault(); dropZone.style.borderColor = "var(--v2-accent)"; });
        dropZone.addEventListener("dragleave", () => { dropZone.style.borderColor = "var(--v2-border-strong)"; });
        dropZone.addEventListener("drop", (e) => {
          e.preventDefault();
          dropZone.style.borderColor = "var(--v2-border-strong)";
          if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
            uploadFiles(Array.from(e.dataTransfer.files));
          }
        });
        fileInput.addEventListener("change", () => {
          if (fileInput.files && fileInput.files.length) {
            uploadFiles(Array.from(fileInput.files));
          }
        });
        box.appendChild(dropZone);

        const progressArea = document.createElement("div");
        progressArea.id = "v2-upload-progress-area";
        box.appendChild(progressArea);

        async function uploadFiles(files) {
          progressArea.innerHTML = "";
          const sourceId = sDest.value;
          const subdir = iSub.value.trim();

          for (let i = 0; i < files.length; i++) {
            const file = files[i];
            const itemBox = document.createElement("div");
            itemBox.className = "v2-edition-box";
            const lbl = document.createElement("div");
            lbl.textContent = `Enviando (${i + 1}/${files.length}): ${file.name} (${formatBytes(file.size)})`;
            const barWrap = document.createElement("div");
            barWrap.appendChild(createProgressBar(0));
            const cancelBtn = createButton({
              label: "Cancelar envio",
              variant: "secondary",
              size: "sm",
              onClick: () => { if (activeXhr) activeXhr.abort(); },
            });
            itemBox.append(lbl, barWrap, cancelBtn);
            progressArea.appendChild(itemBox);

            try {
              const qs = new URLSearchParams({ source_id: sourceId, filename: file.name });
              if (subdir) qs.set("subdir", subdir);
              await new Promise((resolve, reject) => {
                const xhr = new XMLHttpRequest();
                activeXhr = xhr;
                xhr.open("POST", `/api/v2/imports/upload?${qs.toString()}`);
                xhr.setRequestHeader("X-CSRF-Token", readCsrfCookie());
                xhr.setRequestHeader("Content-Type", "application/octet-stream");
                xhr.upload.onprogress = (ev) => {
                  if (ev.lengthComputable) {
                    const pct = Math.round((ev.loaded / ev.total) * 100);
                    barWrap.innerHTML = "";
                    barWrap.appendChild(createProgressBar(pct));
                    lbl.textContent = `Enviando (${i + 1}/${files.length}): ${file.name} — ${pct}%`;
                  }
                };
                xhr.onload = () => {
                  activeXhr = null;
                  if (xhr.status >= 200 && xhr.status < 300) {
                    const parsed = JSON.parse(xhr.responseText || "{}");
                    const st = parsed.job ? parsed.job.status : "queued";
                    lbl.textContent = `${file.name}: ${st === "duplicate" ? "Duplicata detectada (arquivo preservado)" : "Recebido e enfileirado"}`;
                    cancelBtn.remove();
                    resolve();
                  } else {
                    let msg = `Erro HTTP ${xhr.status}`;
                    try { msg = JSON.parse(xhr.responseText).detail || msg; } catch {}
                    reject(new Error(msg));
                  }
                };
                xhr.onerror = () => { activeXhr = null; reject(new Error("Falha de rede durante o upload.")); };
                xhr.onabort = () => { activeXhr = null; reject(new Error("Upload cancelado pelo usuário.")); };
                xhr.send(file);
              });
            } catch (err) {
              lbl.textContent = `Erro em ${file.name}: ${err.message}`;
              cancelBtn.remove();
            }
          }
          showToast("Envio concluído");
          setTimeout(paint, 600);
        }

        main.appendChild(box);
      }

      // Histórico e fila de importações
      main.appendChild(createSectionHeader({ title: "Relatório e fila de importações", subtitle: pluralPt(jobs.length, "tarefa recente", "tarefas recentes") }));
      if (jobs.length === 0) {
        main.appendChild(createEmptyState({ title: "Nenhuma importação registrada", description: "Os arquivos enviados aparecerão aqui com seu estado real." }));
      } else {
        const list = document.createElement("div");
        list.className = "v2-work-sections";
        for (const j of jobs) {
          const row = document.createElement("div");
          row.className = "v2-file-row";
          const info = document.createElement("div");
          const st = document.createElement("strong");
          st.textContent = j.book_title || j.original_filename;
          const meta = document.createElement("div");
          meta.className = "v2-editorial-card-meta";
          meta.textContent = [
            `Estado: ${translateStatusPt(j.status)}`,
            `${j.progress_percent ?? 0}%`,
            formatBytes(j.filesize || 0),
            j.source_name || null,
            j.error_message || null,
          ].filter(Boolean).join(" · ");
          info.append(st, meta);

          const acts = document.createElement("div");
          acts.className = "v2-form-row";
          if (j.book_id && (j.status === "completed" || j.status === "duplicate")) {
            acts.appendChild(
              createButton({
                label: "Abrir obra",
                variant: "primary",
                size: "sm",
                onClick: () => window.location.assign(`/book/${encodeURIComponent(j.book_id)}`),
              })
            );
          }
          if (j.status === "queued") {
            acts.appendChild(
              createButton({
                label: "Cancelar",
                variant: "secondary",
                size: "sm",
                onClick: async () => {
                  await apiFetch(`/api/v2/imports/jobs/${encodeURIComponent(j.id)}/cancel`, { method: "POST" });
                  showToast("Importação cancelada");
                  paint();
                },
              })
            );
          }
          row.append(info, acts);
          list.appendChild(row);
        }
        main.appendChild(list);
      }
    } catch (err) {
      main.innerHTML = "";
      main.appendChild(createErrorState({ title: "Erro ao carregar Importações", description: err.message, onRetry: paint }));
    }
  }

  await paint();
}
