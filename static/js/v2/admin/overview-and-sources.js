/**
 * Módulos administrativos: Visão Geral (`/admin`) e Bibliotecas & Fontes (`/admin/libraries`).
 * Fase 13.8 (Subfases 13.8.1 e 13.8.5) — Zero placeholders, dados 100% reais.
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

export function pluralPt(count, singular, plural) {
  const n = Number(count || 0);
  return `${n} ${n === 1 ? singular : plural}`;
}

export function translateStatusPt(raw) {
  const k = String(raw || "").trim().toLowerCase();
  const map = {
    disabled: "Desativado",
    enabled: "Ativo",
    active: "Ativo",
    completed: "Concluído",
    duplicate: "Duplicado",
    queued: "Na fila",
    pending: "Pendente",
    running: "Em andamento",
    idle: "Ociosa",
    failed: "Falhou",
    error: "Erro",
    healthy: "Disponível",
    available: "Disponível",
    degraded: "Degradado",
    rate_limited: "Limitado (taxa)",
    unavailable: "Indisponível",
    on_demand: "Sob demanda",
    automatic: "Automático",
  };
  return map[k] || raw || "Desconhecido";
}

export function formatProviderName(raw) {
  const k = String(raw || "").trim().toLowerCase();
  const map = {
    brasilapi: "BrasilAPI",
    crossref: "Crossref",
    google_books: "Google Books",
    googlebooks: "Google Books",
    open_library: "Open Library",
    openlibrary: "Open Library",
  };
  return map[k] || raw || "Provedor";
}

export function translateCoverTypePt(raw) {
  const k = String(raw || "").trim().toLowerCase();
  const map = {
    extracted: "Extraída",
    custom: "Personalizada",
    fallback: "Editorial (fallback)",
    none: "Ausente",
  };
  return map[k] || raw || "Desconhecida";
}

export function translateReviewTypePt(raw) {
  const k = String(raw || "").trim().toLowerCase();
  const map = {
    volume_separation: "Separação de volume",
    possible_duplicate: "Possível duplicidade",
    edition_match: "Associação de edição",
    translation_match: "Possível tradução",
    author_merge: "Unificação de autor",
  };
  return map[k] || raw || "Revisão bibliográfica";
}

export function formatAuditActionPt(raw) {
  const s = String(raw || "").trim();
  if (s.startsWith("curation_batch:")) return `Curadoria em lote (${s.slice(15)})`;
  if (s.startsWith("revert:")) return "Reversão bibliográfica";
  const map = {
    manual_bibliographic_edit: "Edição bibliográfica individual",
    batch_bibliographic_edit: "Edição bibliográfica em lote",
    admin_cover_extract_pdf_page: "Extração de capa (página PDF)",
    admin_cover_upload: "Upload manual de capa",
    admin_cover_restore: "Restauração de capa anterior",
    admin_cover_extract_epub: "Extração de capa embutida (EPUB)",
    admin_cover_regenerate: "Regeneração de derivados WebP",
    admin_create_source: "Criação de fonte de biblioteca",
    admin_update_source: "Atualização de fonte de biblioteca",
    admin_delete_source: "Remoção de fonte de biblioteca",
    admin_backup_create: "Criação de backup local",
    admin_scan_library: "Varredura de acervo",
    admin_import_upload: "Importação web de arquivo",
  };
  return map[s] || s.replace(/_/g, " ");
}

export function formatBytes(bytes) {
  const n = Number(bytes) || 0;
  if (n < 1024) return `${n} B`;
  const units = ["KiB", "MiB", "GiB", "TiB"];
  let val = n / 1024;
  let u = 0;
  while (val >= 1024 && u < units.length - 1) {
    val /= 1024;
    u += 1;
  }
  return `${val.toFixed(1)} ${units[u]}`;
}

export function createAdminStat(label, value, sub = "", onClick = null) {
  const card = document.createElement(onClick ? "button" : "div");
  if (onClick) card.type = "button";
  card.className = `v2-stat-card${onClick ? " is-clickable" : ""}`;
  const v = document.createElement("span");
  v.className = "v2-stat-value";
  v.textContent = String(value);
  const l = document.createElement("span");
  l.className = "v2-stat-label";
  l.textContent = label;
  card.append(v, l);
  if (sub) {
    const s = document.createElement("span");
    s.className = "v2-editorial-card-meta";
    s.textContent = sub;
    card.appendChild(s);
  }
  if (onClick) card.addEventListener("click", onClick);
  return card;
}

export async function renderAdminOverview(main, ctx) {
  main.innerHTML = "";
  main.appendChild(
    createPageHeader({
      title: "Visão geral da administração",
      subtitle: "Indicadores reais do servidor, acervo, armazenamento, provedores e qualidade bibliográfica.",
      actions: [
        createButton({ label: "Importar livros", variant: "primary", onClick: () => ctx.navigate("/admin/imports") }),
        createButton({ label: "Qualidade bibliográfica", variant: "secondary", onClick: () => ctx.navigate("/admin/quality") }),
      ],
    })
  );
  main.appendChild(createLoadingState("Carregando métricas reais do servidor..."));

  try {
    const [dash, opt, diag] = await Promise.all([
      apiFetch("/api/admin/dashboard", { signal: ctx.signal }),
      apiFetch("/api/admin/optimization/status", { signal: ctx.signal }).catch(() => null),
      apiFetch("/api/v2/admin/bibliographic/diagnostics", { signal: ctx.signal }).catch(() => null),
    ]);
    if (ctx.signal && ctx.signal.aborted) return;

    main.innerHTML = "";
    main.appendChild(
      createPageHeader({
        title: "Visão geral da administração",
        subtitle: `Lectoria v${dash.version || "?"} · Schema SQLite v${dash.schema_version || "?"}`,
        actions: [
          createButton({ label: "Importar PDF/EPUB", variant: "primary", onClick: () => ctx.navigate("/admin/imports") }),
          createButton({ label: "Catálogo bibliográfico", variant: "secondary", onClick: () => ctx.navigate("/admin/catalog") }),
        ],
      })
    );

    const lib = dash.library || {};
    const usr = dash.users || {};
    const stg = dash.storage || {};
    const ds = (diag && diag.summary) || {};

    const grid = document.createElement("div");
    grid.className = "v2-me-stats-grid v2-stat-grid";
    grid.append(
      createAdminStat("Documentos ativos", lib.total_books || 0, `${lib.pdf_books || 0} PDFs · ${lib.epub_books || 0} EPUBs`, () => ctx.navigate("/admin/catalog")),
      createAdminStat("Tamanho do acervo", formatBytes(stg.books_bytes || 0), `Capas: ${formatBytes(stg.covers_size_bytes || 0)}`, () => ctx.navigate("/admin/diagnostics")),
      createAdminStat("Espaço livre", formatBytes(stg.disk_free_bytes || 0), `Banco: ${formatBytes(stg.db_bytes || 0)}`, () => ctx.navigate("/admin/diagnostics")),
      createAdminStat("Usuários ativos", usr.active_users || 0, pluralPt(usr.active_sessions || 0, "sessão", "sessões"), () => ctx.navigate("/admin/users")),
      createAdminStat("Sem classificação", ds.unclassified ?? 0, "Revisar em Qualidade", () => ctx.navigate("/admin/quality")),
      createAdminStat("Capas ausentes", ds.missing_covers ?? 0, "Gerenciar em Capas", () => ctx.navigate("/admin/covers")),
      createAdminStat(
        "Otimização PDF",
        opt && opt.config ? translateStatusPt(opt.config.mode) : "Desativado",
        opt && opt.qpdf && opt.qpdf.available ? opt.qpdf.version : "QPDF indisponível",
        () => ctx.navigate("/admin/tasks")
      )
    );
    main.appendChild(grid);

    // Provedores bibliográficos reais
    const provs = (dash.providers && dash.providers.providers) || [];
    if (provs.length > 0) {
      main.appendChild(createSectionHeader({ title: "Provedores bibliográficos", subtitle: "Status e latência real medida" }));
      const pGrid = document.createElement("div");
      pGrid.className = "v2-editorial-grid";
      for (const p of provs) {
        const card = document.createElement("article");
        card.className = "v2-editorial-card";
        const head = document.createElement("div");
        head.className = "v2-editorial-card-head";
        const t = document.createElement("h3");
        t.className = "v2-editorial-card-title";
        t.textContent = formatProviderName(p.name || p.provider);
        const b = document.createElement("span");
        b.className = `v2-badge-soft${p.status === "healthy" || p.status === "available" ? " is-accent" : ""}`;
        b.textContent = translateStatusPt(p.status || "available");
        head.append(t, b);
        const meta = document.createElement("div");
        meta.className = "v2-editorial-card-meta";
        meta.textContent = `Latência média: ${p.avg_latency_ms != null ? `${Math.round(p.avg_latency_ms)} ms` : "sem amostras"} · Consultas: ${p.requests_total ?? 0}`;
        card.append(head, meta);
        pGrid.appendChild(card);
      }
      main.appendChild(pGrid);
    }
  } catch (err) {
    if (ctx.signal && ctx.signal.aborted) return;
    main.innerHTML = "";
    main.appendChild(createErrorState({ title: "Erro na Visão Geral", description: err.message, onRetry: () => renderAdminOverview(main, ctx) }));
  }
}

export async function renderAdminLibrariesView(main, ctx) {
  async function paint() {
    main.innerHTML = "";
    main.appendChild(
      createPageHeader({
        title: "Bibliotecas e fontes",
        subtitle: "Fontes externas somente-leitura (:ro) e destinos gerenciados graváveis para upload web.",
        actions: [
          createButton({
            label: "Varrer todas as fontes",
            variant: "secondary",
            onClick: async () => {
              try {
                await apiFetch("/api/scan", { method: "POST" });
                showToast("Varredura concluída");
                paint();
              } catch (err) {
                showToast(err.message || "Falha na varredura");
              }
            },
          }),
        ],
      })
    );
    main.appendChild(createLoadingState("Carregando fontes e destinos..."));

    try {
      const [srcRes, destRes] = await Promise.all([
        apiFetch("/api/sources"),
        apiFetch("/api/v2/imports/destinations"),
      ]);
      const sources = srcRes.sources || [];
      const destById = new Map((destRes.destinations || []).map((d) => [d.source_id, d]));

      main.innerHTML = "";
      main.appendChild(
        createPageHeader({
          title: "Bibliotecas e fontes",
          subtitle: "Fontes externas originais permanecem somente-leitura por padrão; crie destinos gerenciados para receber uploads web.",
          actions: [
            createButton({
              label: "Varrer acervo",
              variant: "secondary",
              onClick: async () => {
                try {
                  await apiFetch("/api/scan", { method: "POST" });
                  showToast("Varredura concluída");
                  paint();
                } catch (err) {
                  showToast(err.message || "Falha na varredura");
                }
              },
            }),
          ],
        })
      );

      // Criar novo destino gerenciado gravável
      const form = document.createElement("form");
      form.className = "v2-form-card";
      const fTitle = document.createElement("h3");
      fTitle.className = "v2-editorial-card-title";
      fTitle.textContent = "Criar biblioteca gerenciada gravável (para upload web)";
      const row = document.createElement("div");
      row.className = "v2-form-row";

      const fName = document.createElement("div");
      fName.className = "v2-field";
      const lName = document.createElement("label");
      lName.htmlFor = "v2-ms-name";
      lName.textContent = "Nome do destino";
      const iName = document.createElement("input");
      iName.id = "v2-ms-name";
      iName.className = "v2-input";
      iName.placeholder = "Ex.: Importados Web, Artigos e Apostilas";
      iName.required = true;
      fName.append(lName, iName);

      const fSub = document.createElement("div");
      fSub.className = "v2-field";
      const lSub = document.createElement("label");
      lSub.htmlFor = "v2-ms-sub";
      lSub.textContent = "Subdiretório interno (opcional)";
      const iSub = document.createElement("input");
      iSub.id = "v2-ms-sub";
      iSub.className = "v2-input";
      iSub.placeholder = "Ex.: importados";
      fSub.append(lSub, iSub);

      row.append(fName, fSub, createButton({ label: "Criar destino gravável", variant: "primary", type: "submit" }));
      form.append(fTitle, row);
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          await apiFetch("/api/v2/admin/sources/managed", {
            method: "POST",
            body: { name: iName.value.trim(), subdir: iSub.value.trim() },
          });
          showToast("Destino gerenciado gravável criado");
          paint();
        } catch (err) {
          showToast(err.message || "Falha ao criar destino");
        }
      });
      main.appendChild(form);

      if (sources.length === 0) {
        main.appendChild(createEmptyState({ title: "Nenhuma fonte cadastrada", description: "Adicione uma fonte acima." }));
        return;
      }

      const grid = document.createElement("div");
      grid.className = "v2-editorial-grid";
      for (const s of sources) {
        const dInfo = destById.get(s.id) || {};
        const isManaged = (dInfo.source_mode || s.source_mode) === "managed_writable" && Boolean(dInfo.allow_upload || s.allow_upload);
        const card = document.createElement("article");
        card.className = "v2-editorial-card";

        const head = document.createElement("div");
        head.className = "v2-editorial-card-head";
        const t = document.createElement("h3");
        t.className = "v2-editorial-card-title";
        t.textContent = s.name;
        const badge = document.createElement("span");
        badge.className = `v2-badge-soft${isManaged ? " is-accent" : ""}`;
        badge.textContent = isManaged ? "Gravável (Upload)" : "Somente leitura";
        head.append(t, badge);

        const meta = document.createElement("div");
        meta.className = "v2-editorial-card-meta";
        meta.textContent = `${s.path} · ${s.is_active ? "Ativa" : "Inativa"}`;

        const acts = document.createElement("div");
        acts.className = "v2-form-row";
        acts.appendChild(
          createButton({
            label: "Varrer fonte",
            variant: "secondary",
            size: "sm",
            onClick: async () => {
              try {
                await apiFetch(`/api/sources/${encodeURIComponent(s.id)}/scan`, { method: "POST" });
                showToast(`Varredura da fonte "${s.name}" concluída`);
              } catch (err) {
                showToast(err.message || "Erro na varredura");
              }
            },
          })
        );
        acts.appendChild(
          createButton({
            label: isManaged ? "Tornar somente leitura" : "Habilitar upload",
            variant: "secondary",
            size: "sm",
            onClick: async () => {
              try {
                await apiFetch(`/api/v2/admin/sources/${encodeURIComponent(s.id)}/policy`, {
                  method: "PATCH",
                  body: {
                    source_mode: isManaged ? "readonly_external" : "managed_writable",
                    allow_upload: !isManaged,
                  },
                });
                showToast("Política da fonte atualizada");
                paint();
              } catch (err) {
                showToast(err.message || "Falha ao alterar política (diretório pode ser somente leitura)");
              }
            },
          })
        );
        card.append(head, meta, acts);
        grid.appendChild(card);
      }
      main.appendChild(grid);
    } catch (err) {
      main.innerHTML = "";
      main.appendChild(createErrorState({ title: "Erro ao carregar fontes", description: err.message, onRetry: paint }));
    }
  }

  await paint();
}
