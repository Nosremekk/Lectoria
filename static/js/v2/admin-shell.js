/**
 * Entrypoint ES Module do Shell Administrativo Definitivo (`static/admin.html`, `/admin/*`).
 * Fase 13.8: 9 áreas coerentes com dados 100% reais, zero pontes de transição,
 * edição bibliográfica individual/lote, central de capas e upload web em streaming.
 */
import { fetchAuthStatus, isAdminUser } from "./core/auth.js";
import { createRouter } from "./core/router.js";
import { mountShell } from "./layouts/shell.js";
import { createButton, createEmptyState } from "./components/ui.js";
import { renderAdminLibrariesView, renderAdminOverview } from "./admin/overview-and-sources.js";
import { renderAdminCatalogView, renderAdminQualityView } from "./admin/catalog-and-quality.js";
import { renderAdminCoversView, renderAdminImportsView } from "./admin/covers-and-imports.js";
import {
  renderAdminDiagnosticsView,
  renderAdminTasksView,
  renderAdminUsersView,
} from "./admin/users-tasks-diagnostics.js";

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
      { path: "/admin/libraries", handler: (ctx) => renderAdminLibrariesView(layout.main, ctx) },
      { path: "/admin/catalog", handler: (ctx) => renderAdminCatalogView(layout.main, ctx) },
      { path: "/admin/quality", handler: (ctx) => renderAdminQualityView(layout.main, ctx) },
      { path: "/admin/covers", handler: (ctx) => renderAdminCoversView(layout.main, ctx) },
      { path: "/admin/imports", handler: (ctx) => renderAdminImportsView(layout.main, ctx) },
      { path: "/admin/tasks", handler: (ctx) => renderAdminTasksView(layout.main, ctx) },
      { path: "/admin/users", handler: (ctx) => renderAdminUsersView(layout.main, ctx) },
      { path: "/admin/diagnostics", handler: (ctx) => renderAdminDiagnosticsView(layout.main, ctx) },
      // Aliases de compatibilidade para rotas legadas da Fase 13.2
      { path: "/admin/metadata", handler: (ctx) => renderAdminQualityView(layout.main, ctx) },
      { path: "/admin/storage", handler: (ctx) => renderAdminDiagnosticsView(layout.main, ctx) },
      { path: "/admin/backups", handler: (ctx) => renderAdminDiagnosticsView(layout.main, ctx) },
      { path: "/admin/security", handler: (ctx) => renderAdminDiagnosticsView(layout.main, ctx) },
      { path: "/admin/logs", handler: (ctx) => renderAdminDiagnosticsView(layout.main, ctx) },
    ],
    notFoundHandler: () => {
      layout.main.innerHTML = "";
      layout.main.appendChild(
        createEmptyState({
          title: "Seção administrativa não encontrada",
          action: createButton({ label: "Voltar à visão geral", variant: "primary", onClick: () => router.navigate("/admin") }),
        })
      );
    },
    onRouteChange: (ctx) => layout.setActivePath(ctx.pathname),
  });

  router.start();
}

boot();
