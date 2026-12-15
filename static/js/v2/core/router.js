/**
 * Roteador History API enxuto para os shells independentes da Biblioteca 2.0.
 *
 * Garantias:
 * - Links reais `<a href>`, respeitando Ctrl/Cmd/Shift+clique, botão do meio e `target="_blank"`.
 * - Voltar/Avançar via `popstate` e atualização direta de página.
 * - Preservação de query strings e `#fragments`.
 * - Cancelamento automático de requisições obsoletas (`AbortController` por navegação).
 * - Limpeza determinística de listeners ao desmontar views (`cleanup()`).
 * - Restauração de posição de scroll via `sessionStorage`.
 * - Gerenciamento de foco acessível no conteúdo principal após transição.
 */

const SCROLL_PREFIX = "lectoria_v2_scroll:";

function compilePattern(pattern) {
  const paramNames = [];
  const escaped = pattern
    .replace(/[.+*?^${}()|[\]\\]/g, "\\$&")
    .replace(/:([A-Za-z0-9_]+)/g, (_, name) => {
      paramNames.push(name);
      return "([^/]+)";
    });
  return {
    regex: new RegExp(`^${escaped}/?$`),
    paramNames,
  };
}

export function createRouter({
  basePrefix = "",
  routes = [],
  notFoundHandler = null,
  onRouteChange = null,
  focusTargetSelector = "#v2-main",
} = {}) {
  const compiled = routes.map((r) => ({
    ...r,
    ...compilePattern(r.path),
  }));

  let activeController = null;
  let activeCleanup = null;
  let activeRouteKey = "";
  let mounted = false;
  const globalAbort = new AbortController();

  function saveScroll(key) {
    if (!key) return;
    try {
      sessionStorage.setItem(`${SCROLL_PREFIX}${key}`, String(window.scrollY || 0));
    } catch {
      // Ignora
    }
  }

  function restoreScroll(key, hasHash) {
    if (hasHash) {
      const targetId = window.location.hash.slice(1);
      const el = targetId ? document.getElementById(decodeURIComponent(targetId)) : null;
      if (el) {
        el.scrollIntoView();
        return;
      }
    }
    try {
      const saved = sessionStorage.getItem(`${SCROLL_PREFIX}${key}`);
      if (saved !== null) {
        window.scrollTo(0, parseInt(saved, 10) || 0);
        return;
      }
    } catch {
      // Ignora
    }
    window.scrollTo(0, 0);
  }

  function matchRoute(pathname) {
    for (const entry of compiled) {
      const m = pathname.match(entry.regex);
      if (m) {
        const params = {};
        entry.paramNames.forEach((name, idx) => {
          params[name] = decodeURIComponent(m[idx + 1] || "");
        });
        return { route: entry, params };
      }
    }
    return null;
  }

  function isManagedPath(pathname) {
    if (!basePrefix) {
      return !pathname.startsWith("/api/") && !pathname.startsWith("/static/") && !pathname.startsWith("/reader");
    }
    return pathname === basePrefix || pathname.startsWith(`${basePrefix}/`);
  }

  async function renderCurrent({ isPopState = false } = {}) {
    if (activeController) {
      activeController.abort();
    }
    if (typeof activeCleanup === "function") {
      try {
        activeCleanup();
      } catch {
        // Garante desmontagem segura
      }
      activeCleanup = null;
    }

    const controller = new AbortController();
    activeController = controller;

    const url = new URL(window.location.href);
    const pathname = url.pathname;
    const query = url.searchParams;
    const hash = url.hash || "";
    const routeKey = `${pathname}${url.search}`;
    activeRouteKey = routeKey;

    const matched = matchRoute(pathname);
    const ctx = {
      pathname,
      params: matched ? matched.params : {},
      query,
      hash,
      signal: controller.signal,
      navigate,
    };

    if (typeof onRouteChange === "function") {
      onRouteChange(ctx, matched ? matched.route : null);
    }

    let cleanup = null;
    if (matched && typeof matched.route.handler === "function") {
      cleanup = await matched.route.handler(ctx);
    } else if (typeof notFoundHandler === "function") {
      cleanup = await notFoundHandler(ctx);
    }

    if (controller.signal.aborted) {
      if (typeof cleanup === "function") cleanup();
      return;
    }

    activeCleanup = typeof cleanup === "function" ? cleanup : null;

    if (isPopState) {
      restoreScroll(routeKey, Boolean(hash));
    } else if (hash) {
      restoreScroll(routeKey, true);
    } else {
      window.scrollTo(0, 0);
    }

    const focusEl = document.querySelector(focusTargetSelector);
    if (focusEl && typeof focusEl.focus === "function") {
      focusEl.focus({ preventScroll: true });
    }
  }

  function navigate(targetUrl, { replace = false } = {}) {
    const resolved = new URL(targetUrl, window.location.origin);
    if (resolved.origin !== window.location.origin || !isManagedPath(resolved.pathname)) {
      window.location.assign(resolved.href);
      return;
    }
    saveScroll(activeRouteKey);
    const nextHref = `${resolved.pathname}${resolved.search}${resolved.hash}`;
    if (replace) {
      window.history.replaceState({ lectoriaV2: true }, "", nextHref);
    } else {
      window.history.pushState({ lectoriaV2: true }, "", nextHref);
    }
    renderCurrent({ isPopState: false });
  }

  function onDocumentClick(event) {
    if (event.defaultPrevented) return;
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }
    const anchor = event.target && event.target.closest ? event.target.closest("a[href]") : null;
    if (!anchor) return;
    if (anchor.hasAttribute("download") || anchor.getAttribute("target") === "_blank") return;
    if (anchor.dataset.external === "true") return;

    const href = anchor.getAttribute("href");
    if (!href || href.startsWith("#") || href.startsWith("mailto:") || href.startsWith("javascript:")) {
      return;
    }
    const resolved = new URL(href, window.location.origin);
    if (resolved.origin !== window.location.origin) return;
    if (!isManagedPath(resolved.pathname)) return;

    event.preventDefault();
    navigate(resolved.href);
  }

  function onPopState() {
    renderCurrent({ isPopState: true });
  }

  function start() {
    if (mounted) return;
    mounted = true;
    document.addEventListener("click", onDocumentClick, { signal: globalAbort.signal });
    window.addEventListener("popstate", onPopState, { signal: globalAbort.signal });
    renderCurrent({ isPopState: false });
  }

  function destroy() {
    globalAbort.abort();
    if (activeController) activeController.abort();
    if (typeof activeCleanup === "function") activeCleanup();
    activeCleanup = null;
    mounted = false;
  }

  return { start, destroy, navigate, matchRoute };
}
