/**
 * Entrypoint ES Module do Shell Administrativo Independente (`static/admin.html`, `/admin/*`).
 * Carregado exclusivamente para administradores autorizados pelo backend.
 */
import { fetchAuthStatus, isAdminUser } from "./core/auth.js";
import { apiFetch } from "./core/http.js";
import { createRouter } from "./core/router.js";
import { mountShell } from "./layouts/shell.js";
import { openLegacySurface } from "./adapters/legacy-bridge.js";
import {
  createButton,
  createEmptyState,
  createErrorState,
  createLoadingState,
  createPageHeader,
} from "./components/ui.js";

function formatBytes(bytes) {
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

function createStatCard(label, value, sub = "") {
  const card = document.createElement("div");
  card.className = "v2-panel";
  const l = document.createElement("div");
  l.className = "v2-label";
  l.textContent = label;
  const v = document.createElement("div");
  v.className = "v2-stat-value";
  v.textContent = value;
  card.append(l, v);
  if (sub) {
    const s = document.createElement("div");
    s.className = "v2-stat-sub";
    s.textContent = sub;
    card.appendChild(s);
  }
  return card;
}

async function renderAdminOverview(main, ctx) {
  main.innerHTML = "";
  main.appendChild(createPageHeader({
    title: "Visão geral do servidor",
    subtitle: "Fundação administrativa independente (Fase 13.2).",
    actions: [
      createButton({
        label: "Abrir painel administrativo completo (legado)",
        variant: "secondary",
        onClick: () => openLegacySurface("adminPanel"),
      }),
    ],
  }));
  const loading = createLoadingState("Carregando métricas do servidor...");
  main.appendChild(loading);
  try {
    const [dash, opt] = await Promise.all([
      apiFetch("/api/admin/dashboard", { signal: ctx.signal }),
      apiFetch("/api/admin/optimization/status", { signal: ctx.signal }).catch(() => null),
    ]);
    if (ctx.signal.aborted) return;
    loading.remove();

    const grid = document.createElement("div");
    grid.className = "v2-stat-grid";
    const lib = dash.library || {};
    const usr = dash.users || {};
    const stg = dash.storage || {};
    grid.append(
      createStatCard("Documentos", String(lib.total_books || 0), `${lib.pdf_books || 0} PDFs · ${lib.epub_books || 0} EPUBs`),
      createStatCard("Usuários ativos", String(usr.active_users || 0), `${usr.active_sessions || 0} sessões ativas`),
      createStatCard("Versão e schema", `v${dash.version || "?"}`, `Schema SQLite v${dash.schema_version || "?"}`),
      createStatCard("Espaço livre", formatBytes(stg.disk_free_bytes || 0), `Banco: ${formatBytes(stg.db_bytes || 0)}`),
      createStatCard(
        "Otimização PDF",
        opt && opt.config ? opt.config.mode : "indisponível",
        opt && opt.qpdf && opt.qpdf.available ? opt.qpdf.version : "QPDF não detectado",
      ),
    );
    main.appendChild(grid);
  } catch (err) {
    if (ctx.signal.aborted) return;
    loading.remove();
    main.appendChild(createErrorState({ description: err.message, onRetry: () => renderAdminOverview(main, ctx) }));
  }
}

function renderAdminSectionBridge(main, { title, subtitle }) {
  main.innerHTML = "";
  main.appendChild(createPageHeader({
    title,
    subtitle,
    actions: [
      createButton({
        label: "Gerenciar no painel legado",
        variant: "primary",
        onClick: () => openLegacySurface("adminPanel"),
      }),
    ],
  }));
  const panel = document.createElement("div");
  panel.className = "v2-panel";
  const p = document.createElement("p");
  p.className = "v2-page-subtitle";
  p.textContent = "Estrutura de rota e autorização estabelecida na Fase 13.2. A migração definitiva dos formulários desta seção ocorre na Fase 13.8.";
  panel.appendChild(p);
  main.appendChild(panel);
}

async function boot() {
  const root = document.getElementById("v2-admin-app");
  if (!root) return;

  const auth = await fetchAuthStatus();
  if (!auth.authenticated || !isAdminUser(auth.user)) {
    window.location.assign("/");
    return;
  }

  let router = null;
  const layout = mountShell({
    root,
    mode: "admin",
    user: auth.user,
    onNavigate: (url) => router && router.navigate(url),
  });

  router = createRouter({
    basePrefix: "/admin",
    routes: [
      { path: "/admin", handler: (ctx) => renderAdminOverview(layout.main, ctx) },
      { path: "/admin/libraries", handler: () => renderAdminSectionBridge(layout.main, { title: "Bibliotecas e fontes", subtitle: "Diretórios, scanner e categorias." }) },
      { path: "/admin/metadata", handler: () => renderAdminSectionBridge(layout.main, { title: "Metadados e revisão", subtitle: "Provedores bibliográficos, confiança e capas." }) },
      { path: "/admin/users", handler: () => renderAdminSectionBridge(layout.main, { title: "Usuários e sessões", subtitle: "Contas, papéis e controle de acesso." }) },
      { path: "/admin/tasks", handler: () => renderAdminSectionBridge(layout.main, { title: "Tarefas agendadas", subtitle: "Scanner, enriquecimento, miniaturas e otimização PDF." }) },
      { path: "/admin/storage", handler: () => renderAdminSectionBridge(layout.main, { title: "Armazenamento", subtitle: "Uso de disco e limpeza de derivados regeneráveis." }) },
      { path: "/admin/backups", handler: () => renderAdminSectionBridge(layout.main, { title: "Backups", subtitle: "Backups locais, integridade SQLite e restauração." }) },
      { path: "/admin/security", handler: () => renderAdminSectionBridge(layout.main, { title: "Rede e segurança", subtitle: "Políticas suportadas pela aplicação (CSP, CSRF e cookies)." }) },
      { path: "/admin/logs", handler: () => renderAdminSectionBridge(layout.main, { title: "Logs e auditoria", subtitle: "Histórico administrativo e eventos recentes." }) },
    ],
    notFoundHandler: () => {
      layout.main.innerHTML = "";
      layout.main.appendChild(createEmptyState({
        title: "Seção administrativa não encontrada",
        action: createButton({ label: "Voltar à visão geral", variant: "primary", onClick: () => router.navigate("/admin") }),
      }));
    },
    onRouteChange: (ctx) => layout.setActivePath(ctx.pathname),
  });

  router.start();
}

boot();
