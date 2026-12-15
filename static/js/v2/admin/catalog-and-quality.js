/**
 * Módulos administrativos: Catálogo Bibliográfico (`/admin/catalog`) e
 * Qualidade dos Metadados (`/admin/quality`) — Subfases 13.8.2 e 13.8.3.
 */
import { apiFetch } from "../core/http.js";
import {
  createButton,
  createEmptyState,
  createErrorState,
  createLoadingState,
  createPageHeader,
  createSectionHeader,
  showToast,
} from "../components/ui.js";
import { createAdminStat, formatAuditActionPt, pluralPt, translateReviewTypePt } from "./overview-and-sources.js";

const ISSUE_LABELS = {
  unclassified: "Sem classificação",
  missing_or_invalid_author: "Autor ausente/inválido",
  possible_duplicate_authors: "Autores duplicados",
  composite_authors: "Autores compostos",
  inconsistent_capitalization: "Capitalização inconsistente",
  filename_contaminated_title: "Título com nome de arquivo",
  technical_metadata_noise: "Ruído técnico",
  invalid_or_conflicting_isbn: "ISBN inválido/conflitante",
  incomplete_series: "Séries incompletas",
  possible_duplicates: "Possíveis duplicidades",
  missing_covers: "Capas ausentes",
  low_confidence_or_incomplete: "Baixa confiança / incompletos",
};

export async function renderAdminQualityView(main, ctx) {
  async function paint() {
    main.innerHTML = "";
    main.appendChild(
      createPageHeader({
        title: "Qualidade dos metadados",
        subtitle: "Central de diagnóstico bibliográfico real — clique em qualquer classe para abrir os itens no editor.",
        actions: [
          createButton({
            label: "Analisar duplicidades",
            variant: "secondary",
            onClick: async () => {
              try {
                await apiFetch("/api/v2/bibliographic/review/analyze", { method: "POST" });
                showToast("Análise de duplicidades concluída");
                paint();
              } catch (err) {
                showToast(err.message || "Falha na análise");
              }
            },
          }),
          createButton({
            label: "Abrir editor do catálogo",
            variant: "primary",
            onClick: () => ctx.navigate("/admin/catalog"),
          }),
        ],
      })
    );
    main.appendChild(createLoadingState("Executando diagnóstico bibliográfico real..."));

    try {
      const [diag, rev] = await Promise.all([
        apiFetch("/api/v2/admin/bibliographic/diagnostics"),
        apiFetch("/api/v2/bibliographic/review?status=pending&limit=20").catch(() => ({ items: [] })),
      ]);

      main.innerHTML = "";
      main.appendChild(
        createPageHeader({
          title: "Qualidade dos metadados",
          subtitle: `Diagnóstico de ${diag.total_active_books || 0} obras ativas em 12 critérios bibliográficos.`,
          actions: [
            createButton({
              label: "Analisar duplicidades",
              variant: "secondary",
              onClick: async () => {
                try {
                  await apiFetch("/api/v2/bibliographic/review/analyze", { method: "POST" });
                  showToast("Análise concluída");
                  paint();
                } catch (err) {
                  showToast(err.message || "Erro na análise");
                }
              },
            }),
            createButton({ label: "Editor bibliográfico", variant: "primary", onClick: () => ctx.navigate("/admin/catalog") }),
          ],
        })
      );

      const grid = document.createElement("div");
      grid.className = "v2-me-stats-grid";
      const summary = diag.summary || {};
      for (const [key, label] of Object.entries(ISSUE_LABELS)) {
        const count = summary[key] ?? 0;
        grid.appendChild(
          createAdminStat(label, count, count > 0 ? "Clique para filtrar" : "Sem ocorrências", () => {
            ctx.navigate(`/admin/catalog?issue=${encodeURIComponent(key)}`);
          })
        );
      }
      main.appendChild(grid);

      // Revisões pendentes de duplicidades / traduções (reversíveis)
      const pending = rev.items || [];
      main.appendChild(createSectionHeader({ title: "Possíveis duplicidades e associações pendentes", subtitle: `${pluralPt(pending.length, "item", "itens")} aguardando revisão humana` }));
      if (pending.length === 0) {
        main.appendChild(createEmptyState({ title: "Nenhuma duplicidade pendente", description: "Clique em 'Analisar duplicidades' para reavaliar o acervo." }));
      } else {
        const list = document.createElement("div");
        list.className = "v2-work-sections";
        for (const item of pending) {
          const row = document.createElement("div");
          row.className = "v2-file-row";
          const info = document.createElement("div");
          const st = document.createElement("strong");
          st.textContent = `${item.primary_title || item.primary_book_id} ↔ ${item.secondary_title || item.secondary_book_id || ""}`;
          const meta = document.createElement("div");
          meta.className = "v2-editorial-card-meta";
          meta.textContent = `Tipo: ${translateReviewTypePt(item.review_type)} · Confiança: ${item.confidence}`;
          info.append(st, meta);

          const btns = document.createElement("div");
          btns.className = "v2-form-row";
          btns.appendChild(
            createButton({
              label: "Associar como edições",
              variant: "secondary",
              size: "sm",
              onClick: async () => {
                try {
                  await apiFetch(`/api/v2/bibliographic/review/${encodeURIComponent(item.id)}/approve`, {
                    method: "POST",
                    body: { merge_as_same_edition: false },
                  });
                  showToast("Associação aprovada (reversível)");
                  paint();
                } catch (err) {
                  showToast(err.message || "Falha ao aprovar");
                }
              },
            })
          );
          row.append(info, btns);
          list.appendChild(row);
        }
        main.appendChild(list);
      }
    } catch (err) {
      main.innerHTML = "";
      main.appendChild(createErrorState({ title: "Erro no diagnóstico", description: err.message, onRetry: paint }));
    }
  }

  await paint();
}

export async function renderAdminCatalogView(main, ctx) {
  const urlParams = new URLSearchParams(window.location.search);
  let query = urlParams.get("q") || "";
  let issue = urlParams.get("issue") || "";
  let editingBook = null;
  const selectedIds = new Set();

  async function paint() {
    main.innerHTML = "";
    main.appendChild(
      createPageHeader({
        title: "Catálogo bibliográfico",
        subtitle: "Edição individual e em lote com prévia, proteção contra sobrescrita automática e histórico reversível.",
      })
    );
    main.appendChild(createLoadingState("Carregando catálogo..."));

    try {
      const qs = new URLSearchParams({ limit: "60" });
      if (query) qs.set("q", query);
      if (issue) qs.set("issue", issue);

      const [catRes, catsRes, histRes] = await Promise.all([
        apiFetch(`/api/v2/admin/bibliographic/catalog?${qs.toString()}`),
        apiFetch("/api/categories").catch(() => ({ categories: [] })),
        apiFetch("/api/v2/admin/bibliographic/history?limit=12").catch(() => ({ items: [] })),
      ]);

      const items = catRes.items || [];
      const categories = catsRes.categories || [];
      const history = histRes.items || [];

      main.innerHTML = "";
      main.appendChild(
        createPageHeader({
          title: "Catálogo bibliográfico",
          subtitle: `${pluralPt(catRes.total || 0, "obra encontrada", "obras encontradas")}${issue ? ` · Filtro: ${ISSUE_LABELS[issue] || issue}` : ""}`,
        })
      );

      // Barra de busca e filtro de diagnóstico
      const filterForm = document.createElement("form");
      filterForm.className = "v2-form-card";
      const fRow = document.createElement("div");
      fRow.className = "v2-form-row";

      const fQ = document.createElement("div");
      fQ.className = "v2-field";
      const lQ = document.createElement("label");
      lQ.htmlFor = "v2-cat-q";
      lQ.textContent = "Buscar por título, autor, ISBN ou arquivo";
      const iQ = document.createElement("input");
      iQ.id = "v2-cat-q";
      iQ.className = "v2-input";
      iQ.value = query;
      fQ.append(lQ, iQ);

      const fIss = document.createElement("div");
      fIss.className = "v2-field";
      const lIss = document.createElement("label");
      lIss.htmlFor = "v2-cat-issue";
      lIss.textContent = "Critério de diagnóstico";
      const sIss = document.createElement("select");
      sIss.id = "v2-cat-issue";
      sIss.className = "v2-select";
      const allOpt = document.createElement("option");
      allOpt.value = "";
      allOpt.textContent = "Todos os livros";
      sIss.appendChild(allOpt);
      for (const [k, v] of Object.entries(ISSUE_LABELS)) {
        const o = document.createElement("option");
        o.value = k;
        o.textContent = v;
        if (k === issue) o.selected = true;
        sIss.appendChild(o);
      }
      fIss.append(lIss, sIss);

      fRow.append(fQ, fIss, createButton({ label: "Filtrar", variant: "primary", type: "submit" }));
      filterForm.appendChild(fRow);
      filterForm.addEventListener("submit", (e) => {
        e.preventDefault();
        query = iQ.value.trim();
        issue = sIss.value;
        paint();
      });
      main.appendChild(filterForm);

      // Editor individual aberto
      if (editingBook) {
        const edForm = document.createElement("form");
        edForm.className = "v2-form-card";
        const h3 = document.createElement("h3");
        h3.className = "v2-editorial-card-title";
        h3.textContent = `Editando: ${editingBook.title}`;
        edForm.appendChild(h3);

        const mkField = (id, label, val, type = "text") => {
          const f = document.createElement("div");
          f.className = "v2-field";
          const l = document.createElement("label");
          l.htmlFor = id;
          l.textContent = label;
          const inp = document.createElement(type === "textarea" ? "textarea" : "input");
          inp.id = id;
          inp.className = type === "textarea" ? "v2-textarea" : "v2-input";
          if (type !== "textarea") inp.type = type;
          inp.value = val == null ? "" : String(val);
          f.append(l, inp);
          return { f, inp };
        };

        const r1 = document.createElement("div");
        r1.className = "v2-form-row";
        const fTitle = mkField("ed-title", "Título", editingBook.title);
        const fSub = mkField("ed-sub", "Subtítulo", editingBook.subtitle);
        const fAuth = mkField("ed-auth", "Autores (use ; para múltiplos)", editingBook.author);
        r1.append(fTitle.f, fSub.f, fAuth.f);

        const r2 = document.createElement("div");
        r2.className = "v2-form-row";
        const fPub = mkField("ed-pub", "Editora", editingBook.publisher);
        const fYear = mkField("ed-year", "Ano", editingBook.publish_year, "number");
        const fLang = mkField("ed-lang", "Idioma (ex.: pt, en)", editingBook.language);
        const fIsbn = mkField("ed-isbn", "ISBN-13", editingBook.isbn13);
        r2.append(fPub.f, fYear.f, fLang.f, fIsbn.f);

        const r3 = document.createElement("div");
        r3.className = "v2-form-row";
        const fSeries = mkField("ed-series", "Série", editingBook.series_name);
        const fVol = mkField("ed-vol", "Volume", editingBook.volume);

        const fCat = document.createElement("div");
        fCat.className = "v2-field";
        const lCat = document.createElement("label");
        lCat.htmlFor = "ed-cat";
        lCat.textContent = "Categoria";
        const sCat = document.createElement("select");
        sCat.id = "ed-cat";
        sCat.className = "v2-select";
        const cNone = document.createElement("option");
        cNone.value = "";
        cNone.textContent = "Sem categoria";
        sCat.appendChild(cNone);
        for (const c of categories) {
          const o = document.createElement("option");
          o.value = String(c.id);
          o.textContent = c.name;
          if (String(editingBook.category_id || "") === String(c.id)) o.selected = true;
          sCat.appendChild(o);
        }
        fCat.append(lCat, sCat);
        const fSubc = mkField("ed-subcat", "Subcategoria", editingBook.subcategory);
        r3.append(fSeries.f, fVol.f, fCat, fSubc.f);

        const fDesc = mkField("ed-desc", "Descrição bibliográfica", editingBook.description, "textarea");

        const actRow = document.createElement("div");
        actRow.className = "v2-form-row";
        actRow.append(
          createButton({ label: "Salvar alterações (travar campos manuais)", variant: "primary", type: "submit" }),
          createButton({ label: "Cancelar", variant: "secondary", onClick: () => { editingBook = null; paint(); } })
        );

        edForm.append(r1, r2, r3, fDesc.f, actRow);
        edForm.addEventListener("submit", async (e) => {
          e.preventDefault();
          const body = {
            title: fTitle.inp.value.trim(),
            subtitle: fSub.inp.value.trim(),
            author: fAuth.inp.value.trim(),
            publisher: fPub.inp.value.trim(),
            language: fLang.inp.value.trim(),
            isbn13: fIsbn.inp.value.trim(),
            series_name: fSeries.inp.value.trim(),
            volume: fVol.inp.value.trim(),
            subcategory: fSubc.inp.value.trim(),
            description: fDesc.inp.value.trim(),
          };
          if (fYear.inp.value.trim()) body.publish_year = Number(fYear.inp.value.trim());
          body.category_id = sCat.value ? Number(sCat.value) : null;
          try {
            await apiFetch(`/api/v2/admin/bibliographic/books/${encodeURIComponent(editingBook.id)}`, {
              method: "PUT",
              body,
            });
            showToast("Metadados salvos com histórico reversível");
            editingBook = null;
            paint();
          } catch (err) {
            showToast(err.message || "Falha ao salvar metadados");
          }
        });
        main.appendChild(edForm);
      }

      // Barra de edição em lote (quando há selecionados)
      if (selectedIds.size > 0) {
        const bCard = document.createElement("form");
        bCard.className = "v2-form-card";
        const bt = document.createElement("strong");
        bt.textContent = `Operação em lote (${selectedIds.size} selecionados)`;
        const bRow = document.createElement("div");
        bRow.className = "v2-form-row";

        const bCat = document.createElement("select");
        bCat.id = "v2-batch-cat";
        bCat.className = "v2-select";
        bCat.style.maxWidth = "220px";
        const opt0 = document.createElement("option");
        opt0.value = "";
        opt0.textContent = "— Manter categoria —";
        bCat.appendChild(opt0);
        for (const c of categories) {
          const o = document.createElement("option");
          o.value = String(c.id);
          o.textContent = c.name;
          bCat.appendChild(o);
        }

        const bLang = document.createElement("input");
        bLang.id = "v2-batch-lang";
        bLang.className = "v2-input";
        bLang.style.maxWidth = "140px";
        bLang.placeholder = "Idioma (ex: pt)";

        const previewBox = document.createElement("div");
        previewBox.className = "v2-editorial-card-meta";

        const buildChanges = () => {
          const ch = {};
          if (bCat.value) ch.category_id = Number(bCat.value);
          if (bLang.value.trim()) ch.language = bLang.value.trim();
          return ch;
        };

        bRow.append(
          bCat,
          bLang,
          createButton({
            label: "Prévia do lote",
            variant: "secondary",
            size: "sm",
            onClick: async () => {
              const ch = buildChanges();
              if (Object.keys(ch).length === 0) return showToast("Defina ao menos um campo para o lote");
              const res = await apiFetch("/api/v2/admin/bibliographic/batch", {
                method: "POST",
                body: { book_ids: Array.from(selectedIds), changes: ch, dry_run: true },
              });
              previewBox.textContent = `Prévia pronta: ${pluralPt(res.affected_count, "obra será atualizada", "obras serão atualizadas")} com histórico reversível.`;
            },
          }),
          createButton({
            label: "Aplicar em lote",
            variant: "primary",
            size: "sm",
            type: "submit",
          }),
          createButton({
            label: "Limpar seleção",
            variant: "secondary",
            size: "sm",
            onClick: () => { selectedIds.clear(); paint(); },
          })
        );
        bCard.append(bt, bRow, previewBox);
        bCard.addEventListener("submit", async (e) => {
          e.preventDefault();
          const ch = buildChanges();
          if (Object.keys(ch).length === 0) return showToast("Defina ao menos um campo para aplicar");
          try {
            const res = await apiFetch("/api/v2/admin/bibliographic/batch", {
              method: "POST",
              body: { book_ids: Array.from(selectedIds), changes: ch, dry_run: false },
            });
            showToast(`Lote aplicado em ${pluralPt(res.affected_count, "obra", "obras")}`);
            selectedIds.clear();
            paint();
          } catch (err) {
            showToast(err.message || "Falha no lote");
          }
        });
        main.appendChild(bCard);
      }

      // Lista do catálogo
      if (items.length === 0) {
        main.appendChild(createEmptyState({ title: "Nenhuma obra encontrada", description: "Ajuste os filtros acima." }));
      } else {
        const list = document.createElement("div");
        list.className = "v2-work-sections";
        for (const b of items) {
          const row = document.createElement("div");
          row.className = "v2-file-row";
          const left = document.createElement("div");
          left.style.display = "flex";
          left.style.gap = "10px";
          left.style.alignItems = "center";

          const cb = document.createElement("input");
          cb.type = "checkbox";
          cb.checked = selectedIds.has(b.id);
          cb.setAttribute("aria-label", `Selecionar ${b.title}`);
          cb.addEventListener("change", () => {
            if (cb.checked) selectedIds.add(b.id);
            else selectedIds.delete(b.id);
            paint();
          });

          const info = document.createElement("div");
          const st = document.createElement("strong");
          st.textContent = b.title;
          const meta = document.createElement("div");
          meta.className = "v2-editorial-card-meta";
          meta.textContent = [
            b.author || "Sem autor",
            (b.format || "pdf").toUpperCase(),
            b.publisher || null,
            b.publish_year || null,
            b.isbn13 ? `ISBN ${b.isbn13}` : null,
          ].filter(Boolean).join(" · ");
          info.append(st, meta);
          left.append(cb, info);

          const right = document.createElement("div");
          right.className = "v2-form-row";
          right.appendChild(
            createButton({
              label: "Editar",
              variant: "secondary",
              size: "sm",
              onClick: () => {
                editingBook = b;
                paint();
              },
            })
          );
          row.append(left, right);
          list.appendChild(row);
        }
        main.appendChild(list);
      }

      // Histórico recente de alterações com reversão segura
      if (history.length > 0) {
        const hSec = document.createElement("section");
        hSec.className = "v2-section";
        hSec.appendChild(createSectionHeader({ title: "Histórico recente de alterações bibliográficas" }));
        for (const h of history) {
          const row = document.createElement("div");
          row.className = "v2-file-row";
          const info = document.createElement("div");
          info.textContent = `${h.current_title || h.book_id} · ${formatAuditActionPt(h.action)} (${h.admin_username || "admin"})`;
          row.appendChild(info);
          if (!h.is_reverted) {
            row.appendChild(
              createButton({
                label: "Reverter",
                variant: "secondary",
                size: "sm",
                onClick: async () => {
                  try {
                    await apiFetch(`/api/v2/admin/bibliographic/history/${encodeURIComponent(h.id)}/revert`, { method: "POST" });
                    showToast("Alteração revertida com sucesso");
                    paint();
                  } catch (err) {
                    showToast(err.message || "Falha ao reverter");
                  }
                },
              })
            );
          } else {
            const b = document.createElement("span");
            b.className = "v2-badge-soft";
            b.textContent = "Revertida";
            row.appendChild(b);
          }
          hSec.appendChild(row);
        }
        main.appendChild(hSec);
      }
    } catch (err) {
      main.innerHTML = "";
      main.appendChild(createErrorState({ title: "Erro ao carregar catálogo", description: err.message, onRetry: paint }));
    }
  }

  await paint();
}
