/**
 * Entrypoint ES Module da Biblioteca 2.0 (`static/library-v2.html`).
 * Fase 13.5: Início pessoal, Bibliotecas com colagem real de capas,
 * navegação por abas (Obras, Autores, Séries, Categorias), catálogo grade/lista,
 * filtros hierárquicos compactos com drawer mobile e busca unificada.
 */
import { fetchAuthStatus } from "./core/auth.js";
import { apiFetch } from "./core/http.js";
import { createRouter } from "./core/router.js";
import { mountShell } from "./layouts/shell.js";
import { openLegacySurface } from "./adapters/legacy-bridge.js";
import { renderWorkDetailView } from "./views/work-detail.js";
import {
  renderCollectionsView,
  renderCommunityView,
  renderMySpaceOverview,
  renderNotebookView,
  renderPersonalListView,
  renderSettingsView,
} from "./views/my-space.js";
import { renderAtlasView } from "./views/atlas.js";
import {
  renderClubDetailView,
  renderClubsListView,
  renderCollectiveReadView,
} from "./views/clubs.js";
import {
  createBookCard,
  createBookListItem,
  createButton,
  createEmptyState,
  createErrorState,
  createFilterChip,
  createLibraryCard,
  createLoadingState,
  createPageHeader,
  createSectionHeader,
  showToast,
} from "./components/ui.js";

function plural(n, singular, pluralForm) {
  const num = Number(n || 0);
  return `${num} ${num === 1 ? singular : pluralForm}`;
}

function workToCardBook(work) {
  const authorNames = Array.isArray(work.authors)
    ? work.authors.map((a) => a.name).filter(Boolean).join(", ")
    : "";
  const extraParts = [];
  if (work.volume_label) extraParts.push(work.volume_label);
  const subtitle = [authorNames, extraParts.join(" · ")].filter(Boolean).join(" — ");
  return {
    id: work.primary_book_id || work.id,
    work_id: work.id,
    title: work.title || "Sem título",
    author: subtitle || "",
    format: Array.isArray(work.formats) ? work.formats.join(" / ").toUpperCase() : "",
    edition_count: work.edition_count || 1,
    file_count: work.file_count || 1,
    progress_percent: work.progress_percent || 0,
    is_favorite: Boolean(work.is_favorite),
    want_to_read: Boolean(work.want_to_read),
  };
}

function saveScrollPosition(key) {
  try {
    sessionStorage.setItem(`lectoria_v2_scroll:${key}`, String(window.scrollY || 0));
  } catch {
    // ignore storage errors
  }
}

function restoreScrollPosition(key) {
  try {
    const raw = sessionStorage.getItem(`lectoria_v2_scroll:${key}`);
    if (raw) {
      const y = Number(raw);
      if (Number.isFinite(y) && y > 0) {
        requestAnimationFrame(() => window.scrollTo(0, y));
      }
    }
  } catch {
    // ignore
  }
}

function getViewMode() {
  try {
    return sessionStorage.getItem("lectoria_v2_view_mode") === "list" ? "list" : "grid";
  } catch {
    return "grid";
  }
}

function setViewMode(mode) {
  try {
    sessionStorage.setItem("lectoria_v2_view_mode", mode === "list" ? "list" : "grid");
  } catch {
    // ignore
  }
}

async function handleBookAction(action, book, navigate, onMutated = null) {
  if (action === "details") {
    saveScrollPosition(window.location.pathname + window.location.search);
    navigate(`/book/${encodeURIComponent(book.id)}`);
  } else if (action === "read") {
    window.location.assign(`/reader/${encodeURIComponent(book.id)}`);
  } else if (action === "download") {
    window.location.assign(`/api/books/${encodeURIComponent(book.id)}/download`);
  } else if (action === "toggle_favorite" || action === "toggle_want_to_read") {
    const payload = action === "toggle_favorite"
      ? { is_favorite: !book.is_favorite }
      : { want_to_read: !book.want_to_read };
    try {
      await apiFetch(`/api/books/${encodeURIComponent(book.id)}/reviews/me`, {
        method: "PUT",
        body: payload,
      });
      if (action === "toggle_favorite") {
        book.is_favorite = !book.is_favorite;
        showToast(book.is_favorite ? "Adicionado aos favoritos" : "Removido dos favoritos");
      } else {
        book.want_to_read = !book.want_to_read;
        showToast(book.want_to_read ? "Adicionado à lista Quero ler" : "Removido de Quero ler");
      }
      if (typeof onMutated === "function") onMutated();
    } catch (err) {
      showToast(err.message || "Não foi possível atualizar a lista pessoal");
    }
  }
}

function renderBookCollection(container, works, viewMode, navigate, onMutated = null) {
  if (viewMode === "list") {
    const list = document.createElement("div");
    list.className = "v2-book-list";
    for (const w of works) {
      list.appendChild(createBookListItem({
        book: workToCardBook(w),
        onMenuAction: (act, b) => handleBookAction(act, b, navigate, onMutated),
      }));
    }
    container.appendChild(list);
    return list;
  }
  const grid = document.createElement("div");
  grid.className = "v2-book-grid";
  for (const w of works) {
    grid.appendChild(createBookCard({
      book: workToCardBook(w),
      onMenuAction: (act, b) => handleBookAction(act, b, navigate, onMutated),
    }));
  }
  container.appendChild(grid);
  return grid;
}

/* ============================================================================
 * 1. PÁGINA INICIAL PESSOAL (/)
 * ========================================================================== */
async function renderHomeView(main, ctx, user) {
  main.innerHTML = "";
  const displayName = (user && (user.display_name || user.username)) || "Leitor";
  main.appendChild(createPageHeader({
    title: "Início",
    subtitle: `Bem-vindo de volta, ${displayName}.`,
    actions: [
      createButton({
        label: "Explorar acervo",
        variant: "secondary",
        onClick: () => ctx.navigate("/libraries"),
      }),
    ],
  }));

  const loading = createLoadingState("Preparando sua estante...");
  main.appendChild(loading);

  try {
    const home = await apiFetch("/api/v2/home", { signal: ctx.signal });
    if (ctx.signal.aborted) return;
    loading.remove();

    const cont = home.continue_reading || [];
    const wtr = home.want_to_read || [];
    const recent = home.recently_added || [];
    const rediscover = home.rediscover || [];
    const shortcuts = home.explore_shortcuts || {};

    const renderShelf = (title, items, actionLabel = "", actionHref = "") => {
      if (!items || items.length === 0) return;
      const sec = document.createElement("section");
      sec.className = "v2-section";
      sec.appendChild(createSectionHeader({ title, actionLabel, actionHref }));
      renderBookCollection(sec, items, "grid", ctx.navigate, () => renderHomeView(main, ctx, user));
      main.appendChild(sec);
    };

    renderShelf("Continuar lendo", cont, "Ver bibliotecas", "/libraries");
    renderShelf("Quero ler", wtr, "Ver lista completa", "/me/want-to-read");
    renderShelf("Adicionados recentemente", recent, "Ordenar por recentes", "/libraries?sort=recent");
    renderShelf("Redescobrir no acervo", rediscover, "Explorar obras", "/libraries");

    // Atalhos de exploração
    const scSec = document.createElement("section");
    scSec.className = "v2-section";
    scSec.appendChild(createSectionHeader({ title: "Explorar o acervo" }));
    const scGrid = document.createElement("div");
    scGrid.className = "v2-shortcuts-grid";
    const scDefs = [
      { label: "Obras", count: shortcuts.works || 0, href: "/libraries" },
      { label: "Autores", count: shortcuts.authors || 0, href: "/authors" },
      { label: "Séries", count: shortcuts.series || 0, href: "/series" },
      { label: "Categorias", count: shortcuts.categories || 0, href: "/categories" },
    ];
    for (const sc of scDefs) {
      const a = document.createElement("a");
      a.className = "v2-shortcut-card";
      a.href = sc.href;
      const c = document.createElement("span");
      c.className = "v2-shortcut-count";
      c.textContent = String(sc.count);
      const l = document.createElement("span");
      l.className = "v2-shortcut-label";
      l.textContent = sc.label;
      a.append(c, l);
      scGrid.appendChild(a);
    }
    scSec.appendChild(scGrid);
    main.appendChild(scSec);

    if (cont.length === 0 && wtr.length === 0 && recent.length === 0 && rediscover.length === 0) {
      main.appendChild(createEmptyState({
        title: "Sua biblioteca está pronta para começar",
        description: "Adicione fontes de documentos na administração para ver suas obras aqui.",
        action: createButton({ label: "Abrir bibliotecas", variant: "primary", onClick: () => ctx.navigate("/libraries") }),
      }));
    }
  } catch (err) {
    if (ctx.signal.aborted) return;
    loading.remove();
    main.appendChild(createErrorState({
      description: err.message,
      onRetry: () => renderHomeView(main, ctx, user),
    }));
  }
}

/* ============================================================================
 * 2. FILTROS COMPACTOS + DRAWER MOBILE
 * ========================================================================== */
function buildFilterControls(filters, state, onApply) {
  const makeSelect = (ariaLabel, value, options, onChange) => {
    const sel = document.createElement("select");
    sel.className = "v2-select";
    sel.setAttribute("aria-label", ariaLabel);
    for (const opt of options) {
      const o = document.createElement("option");
      o.value = opt.value;
      o.textContent = opt.label;
      if (String(opt.value) === String(value || "")) o.selected = true;
      sel.appendChild(o);
    }
    sel.addEventListener("change", () => onChange(sel.value));
    return sel;
  };

  const catOpts = [
    { value: "", label: "Todas as categorias" },
    ...(filters.categories || []).map((c) => ({ value: String(c.id), label: `${c.name} (${c.work_count})` })),
  ];
  if ((filters.unclassified_count || 0) > 0) {
    catOpts.push({ value: "__unclassified__", label: `Sem classificação (${filters.unclassified_count})` });
  }

  const subOpts = [
    { value: "", label: "Todas as subcategorias" },
    ...(filters.subcategories || []).map((s) => ({ value: String(s.id), label: `${s.name} (${s.work_count})` })),
  ];

  const fmtOpts = [
    { value: "", label: "Todos os formatos" },
    ...(filters.formats || []).map((f) => ({ value: f.format, label: `${f.format.toUpperCase()} (${f.work_count})` })),
  ];

  const langOpts = [
    { value: "", label: "Todos os idiomas" },
    ...(filters.languages || []).map((l) => ({ value: l.code, label: `${l.code.toUpperCase()} (${l.work_count})` })),
  ];

  const statusOpts = [
    { value: "", label: "Qualquer leitura" },
    { value: "reading", label: "Em andamento" },
    { value: "unstarted", label: "Não iniciadas" },
    { value: "completed", label: "Concluídas" },
  ];

  const catValue = state.unclassifiedOnly ? "__unclassified__" : (state.categoryId || "");

  const wrap = document.createElement("div");
  wrap.className = "v2-desktop-filters";

  wrap.appendChild(makeSelect("Filtrar por categoria", catValue, catOpts, (val) => {
    if (val === "__unclassified__") {
      onApply({ ...state, categoryId: null, subcategoryId: null, unclassifiedOnly: true });
    } else {
      onApply({ ...state, categoryId: val || null, subcategoryId: null, unclassifiedOnly: false });
    }
  }));

  if (state.categoryId && !state.unclassifiedOnly && (filters.subcategories || []).length > 0) {
    wrap.appendChild(makeSelect("Filtrar por subcategoria", state.subcategoryId || "", subOpts, (val) => {
      onApply({ ...state, subcategoryId: val || null });
    }));
  }

  if ((filters.formats || []).length > 1) {
    wrap.appendChild(makeSelect("Filtrar por formato", state.format || "", fmtOpts, (val) => {
      onApply({ ...state, format: val || null });
    }));
  }

  if ((filters.languages || []).length > 0) {
    wrap.appendChild(makeSelect("Filtrar por idioma", state.language || "", langOpts, (val) => {
      onApply({ ...state, language: val || null });
    }));
  }

  wrap.appendChild(makeSelect("Filtrar por estado de leitura", state.readingStatus || "", statusOpts, (val) => {
    onApply({ ...state, readingStatus: val || null });
  }));

  return { desktopWrap: wrap, catOpts, subOpts, fmtOpts, langOpts, statusOpts, catValue };
}

function openMobileFilterDrawer({ filters, state, onApply, anchorEl }) {
  const backdrop = document.createElement("div");
  backdrop.className = "v2-filter-drawer-backdrop";
  const drawer = document.createElement("div");
  drawer.className = "v2-filter-drawer";
  drawer.setAttribute("role", "dialog");
  drawer.setAttribute("aria-modal", "true");
  drawer.setAttribute("aria-label", "Filtros do catálogo");

  const abort = new AbortController();
  const close = () => {
    abort.abort();
    backdrop.remove();
    drawer.remove();
    if (anchorEl && typeof anchorEl.focus === "function") anchorEl.focus();
  };

  backdrop.addEventListener("click", close, { signal: abort.signal });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      e.preventDefault();
      close();
    }
  }, { signal: abort.signal });

  const header = document.createElement("div");
  header.className = "v2-row";
  header.style.justifyContent = "space-between";
  const title = document.createElement("h2");
  title.className = "v2-section-title";
  title.textContent = "Filtros";
  const closeBtn = createButton({ label: "Fechar", variant: "ghost", onClick: close });
  header.append(title, closeBtn);
  drawer.appendChild(header);

  const draft = { ...state };
  const addField = (labelText, value, options, onChange) => {
    const box = document.createElement("div");
    box.className = "v2-stack";
    box.style.gap = "0.35rem";
    const lbl = document.createElement("label");
    lbl.className = "v2-label";
    lbl.textContent = labelText;
    const sel = document.createElement("select");
    sel.className = "v2-select";
    sel.style.maxWidth = "100%";
    sel.style.width = "100%";
    for (const opt of options) {
      const o = document.createElement("option");
      o.value = opt.value;
      o.textContent = opt.label;
      if (String(opt.value) === String(value || "")) o.selected = true;
      sel.appendChild(o);
    }
    sel.addEventListener("change", () => onChange(sel.value), { signal: abort.signal });
    box.append(lbl, sel);
    drawer.appendChild(box);
  };

  const built = buildFilterControls(filters, state, () => {});
  addField("Categoria", built.catValue, built.catOpts, (val) => {
    if (val === "__unclassified__") {
      draft.categoryId = null;
      draft.subcategoryId = null;
      draft.unclassifiedOnly = true;
    } else {
      draft.categoryId = val || null;
      draft.subcategoryId = null;
      draft.unclassifiedOnly = false;
    }
  });
  if (state.categoryId && !state.unclassifiedOnly && (filters.subcategories || []).length > 0) {
    addField("Subcategoria", state.subcategoryId || "", built.subOpts, (val) => {
      draft.subcategoryId = val || null;
    });
  }
  if ((filters.formats || []).length > 1) {
    addField("Formato", state.format || "", built.fmtOpts, (val) => {
      draft.format = val || null;
    });
  }
  if ((filters.languages || []).length > 0) {
    addField("Idioma", state.language || "", built.langOpts, (val) => {
      draft.language = val || null;
    });
  }
  addField("Estado de leitura", state.readingStatus || "", built.statusOpts, (val) => {
    draft.readingStatus = val || null;
  });

  const footer = document.createElement("div");
  footer.className = "v2-row";
  footer.style.marginTop = "auto";
  footer.style.justifyContent = "space-between";
  footer.appendChild(createButton({
    label: "Limpar filtros",
    variant: "secondary",
    onClick: () => {
      close();
      onApply({ categoryId: null, subcategoryId: null, format: null, language: null, readingStatus: null, unclassifiedOnly: false, sort: state.sort });
    },
  }));
  footer.appendChild(createButton({
    label: "Aplicar",
    variant: "primary",
    onClick: () => {
      close();
      onApply(draft);
    },
  }));
  drawer.appendChild(footer);

  document.body.append(backdrop, drawer);
  closeBtn.focus();
}

function countActiveFilters(state) {
  let n = 0;
  if (state.categoryId) n++;
  if (state.subcategoryId) n++;
  if (state.format) n++;
  if (state.language) n++;
  if (state.readingStatus) n++;
  if (state.unclassifiedOnly) n++;
  return n;
}

/* ============================================================================
 * 3. BIBLIOTECAS E NAVEGAÇÃO POR ABAS (Obras, Autores, Séries, Categorias)
 * ========================================================================== */
function buildLibraryTabs(activeTab, basePath, navigate) {
  const tabs = document.createElement("div");
  tabs.className = "v2-tabs";
  tabs.setAttribute("role", "tablist");
  tabs.setAttribute("aria-label", "Navegação bibliográfica");

  const defs = [
    { key: "works", label: "Obras", href: basePath },
    { key: "authors", label: "Autores", href: `${basePath}?tab=authors` },
    { key: "series", label: "Séries", href: `${basePath}?tab=series` },
    { key: "categories", label: "Categorias", href: `${basePath}?tab=categories` },
  ];

  for (const d of defs) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `v2-tab${activeTab === d.key ? " is-active" : ""}`;
    btn.setAttribute("role", "tab");
    btn.setAttribute("aria-selected", String(activeTab === d.key));
    btn.textContent = d.label;
    btn.addEventListener("click", () => navigate(d.href));
    tabs.appendChild(btn);
  }
  return tabs;
}

async function renderLibrariesView(main, ctx, forcedTab = null) {
  const libraryId = ctx.params.id || null;
  const activeTab = forcedTab || ctx.query.get("tab") || "works";
  const basePath = libraryId ? `/library/${encodeURIComponent(libraryId)}` : "/libraries";

  const state = {
    categoryId: ctx.query.get("category_id") || null,
    subcategoryId: ctx.query.get("subcategory_id") || null,
    format: ctx.query.get("format") || null,
    language: ctx.query.get("language") || null,
    readingStatus: ctx.query.get("reading_status") || null,
    unclassifiedOnly: ctx.query.get("unclassified") === "1",
    sort: ctx.query.get("sort") || "title",
  };

  const navigateWithState = (next) => {
    const sp = new URLSearchParams();
    if (next.unclassifiedOnly) {
      sp.set("unclassified", "1");
    } else {
      if (next.categoryId) sp.set("category_id", String(next.categoryId));
      if (next.subcategoryId) sp.set("subcategory_id", String(next.subcategoryId));
    }
    if (next.format) sp.set("format", next.format);
    if (next.language) sp.set("language", next.language);
    if (next.readingStatus) sp.set("reading_status", next.readingStatus);
    if (next.sort && next.sort !== "title") sp.set("sort", next.sort);
    const qs = sp.toString();
    ctx.navigate(qs ? `${basePath}?${qs}` : basePath);
  };

  main.innerHTML = "";
  const loading = createLoadingState("Carregando acervo...");
  main.appendChild(loading);

  try {
    const libsData = await apiFetch("/api/v2/libraries", { signal: ctx.signal });
    if (ctx.signal.aborted) return;
    const libraries = (libsData && libsData.libraries) || [];
    const activeLib = libraryId ? libraries.find((l) => l.id === libraryId) : null;

    loading.remove();

    // Cabeçalho sóbrio com pluralização correta
    const headerTitle = activeLib ? activeLib.name : (
      forcedTab === "authors" ? "Autores"
        : forcedTab === "series" ? "Séries"
          : forcedTab === "categories" ? "Categorias"
            : "Bibliotecas"
    );
    const headerSub = activeLib
      ? `${plural(activeLib.work_count, "obra", "obras")} · ${plural(activeLib.file_count, "arquivo", "arquivos")}`
      : (libraries.length === 1
        ? `${libraries[0].name} · ${plural(libraries[0].work_count, "obra", "obras")}`
        : `${plural(libraries.length, "biblioteca disponível", "bibliotecas disponíveis")}`);

    const headerActions = [];
    if (libraryId) {
      headerActions.push(createButton({ label: "Todas as bibliotecas", variant: "secondary", onClick: () => ctx.navigate("/libraries") }));
    }
    main.appendChild(createPageHeader({ title: headerTitle, subtitle: headerSub, actions: headerActions }));

    // Exibição inteligente de bibliotecas (múltiplas -> colagem de capas; única -> faixa compacta)
    if (!libraryId && !forcedTab && libraries.length > 1) {
      const libSection = document.createElement("section");
      libSection.className = "v2-section";
      libSection.appendChild(createSectionHeader({ title: "Suas bibliotecas" }));
      const libGrid = document.createElement("div");
      libGrid.className = "v2-library-grid";
      for (const lib of libraries) {
        const coverUrls = (lib.sample_book_ids || []).slice(0, 4).map(
          (bid) => `/api/books/${encodeURIComponent(bid)}/cover?variant=card`
        );
        libGrid.appendChild(createLibraryCard({
          title: lib.name,
          subtitle: `${plural(lib.work_count, "obra", "obras")} · ${plural(lib.file_count, "arquivo", "arquivos")}`,
          href: `/library/${encodeURIComponent(lib.id)}`,
          coverUrls,
        }));
      }
      libSection.appendChild(libGrid);
      main.appendChild(libSection);
    } else if (!libraryId && !forcedTab && libraries.length === 1) {
      const only = libraries[0];
      const strip = document.createElement("div");
      strip.className = "v2-library-strip";
      const info = document.createElement("div");
      const nameEl = document.createElement("strong");
      nameEl.textContent = only.name;
      const metaEl = document.createElement("div");
      metaEl.className = "v2-page-subtitle";
      metaEl.textContent = `${plural(only.work_count, "obra", "obras")} · ${plural(only.file_count, "arquivo", "arquivos")}`;
      info.append(nameEl, metaEl);

      const thumbs = document.createElement("div");
      thumbs.className = "v2-library-strip-thumbs";
      for (const bid of (only.sample_book_ids || []).slice(0, 4)) {
        const img = document.createElement("img");
        img.src = `/api/books/${encodeURIComponent(bid)}/cover?variant=card`;
        img.alt = "";
        img.loading = "lazy";
        thumbs.appendChild(img);
      }
      strip.append(info, thumbs);
      main.appendChild(strip);
    }

    // Abas integradas: Obras | Autores | Séries | Categorias
    main.appendChild(buildLibraryTabs(activeTab, basePath, ctx.navigate));

    const tabPanel = document.createElement("div");
    tabPanel.setAttribute("role", "tabpanel");
    main.appendChild(tabPanel);

    if (activeTab === "authors") {
      await renderAuthorsDirectory(tabPanel, ctx);
    } else if (activeTab === "series") {
      await renderSeriesDirectory(tabPanel, ctx);
    } else if (activeTab === "categories") {
      await renderCategoriesDirectory(tabPanel, ctx, libraryId);
    } else {
      await renderWorksCatalog(tabPanel, ctx, libraryId, state, navigateWithState);
      restoreScrollPosition(window.location.pathname + window.location.search);
    }
  } catch (err) {
    if (ctx.signal.aborted) return;
    loading.remove();
    main.appendChild(createErrorState({
      description: err.message,
      onRetry: () => renderLibrariesView(main, ctx, forcedTab),
    }));
  }
}

async function renderWorksCatalog(container, ctx, libraryId, state, navigateWithState) {
  const loading = createLoadingState("Carregando obras...");
  container.appendChild(loading);

  const buildWorksUrl = (offset) => {
    const sp = new URLSearchParams({ limit: "36", offset: String(offset), sort: state.sort || "title" });
    if (state.unclassifiedOnly) {
      sp.set("unclassified_only", "true");
    } else {
      if (state.categoryId) sp.set("category_id", state.categoryId);
      if (state.subcategoryId) sp.set("subcategory_id", state.subcategoryId);
    }
    if (state.format) sp.set("format", state.format);
    if (state.language) sp.set("language", state.language);
    if (state.readingStatus) sp.set("reading_status", state.readingStatus);
    return libraryId
      ? `/api/v2/libraries/${encodeURIComponent(libraryId)}/works?${sp.toString()}`
      : `/api/v2/works?${sp.toString()}`;
  };

  const filterSp = new URLSearchParams();
  if (libraryId) filterSp.set("library_id", libraryId);
  if (state.categoryId && !state.unclassifiedOnly) filterSp.set("category_id", state.categoryId);

  const [worksData, filtersData] = await Promise.all([
    apiFetch(buildWorksUrl(0), { signal: ctx.signal }),
    apiFetch(`/api/v2/filters?${filterSp.toString()}`, { signal: ctx.signal }),
  ]);
  if (ctx.signal.aborted) return;
  loading.remove();

  let loadedItems = (worksData && worksData.items) || [];
  const totalWorks = (worksData && worksData.total) || 0;
  let hasMore = Boolean(worksData && worksData.has_more);
  let viewMode = getViewMode();

  // Toolbar: filtros compactos desktop + botão drawer mobile + ordenação + grade/lista
  const toolbar = document.createElement("div");
  toolbar.className = "v2-toolbar";

  const leftGroup = document.createElement("div");
  leftGroup.className = "v2-toolbar-group";
  const builtFilters = buildFilterControls(filtersData || {}, state, navigateWithState);
  leftGroup.appendChild(builtFilters.desktopWrap);

  const activeCount = countActiveFilters(state);
  const mobileFilterBtn = createButton({
    label: activeCount > 0 ? `Filtros (${activeCount})` : "Filtros",
    variant: activeCount > 0 ? "primary" : "secondary",
    onClick: () => openMobileFilterDrawer({
      filters: filtersData || {},
      state,
      onApply: navigateWithState,
      anchorEl: mobileFilterBtn,
    }),
  });
  mobileFilterBtn.classList.add("v2-mobile-filter-trigger");
  leftGroup.appendChild(mobileFilterBtn);

  const rightGroup = document.createElement("div");
  rightGroup.className = "v2-toolbar-group";

  const sortSelect = document.createElement("select");
  sortSelect.className = "v2-select";
  sortSelect.setAttribute("aria-label", "Ordenar obras");
  for (const opt of [
    { value: "title", label: "Título (A–Z)" },
    { value: "author", label: "Autor (A–Z)" },
    { value: "recent", label: "Adicionados recentemente" },
  ]) {
    const o = document.createElement("option");
    o.value = opt.value;
    o.textContent = opt.label;
    if (opt.value === state.sort) o.selected = true;
    sortSelect.appendChild(o);
  }
  sortSelect.addEventListener("change", () => navigateWithState({ ...state, sort: sortSelect.value }));
  rightGroup.appendChild(sortSelect);

  const gridBtn = createButton({
    label: "Grade",
    variant: viewMode === "grid" ? "primary" : "secondary",
    onClick: () => {
      if (viewMode === "grid") return;
      viewMode = "grid";
      setViewMode("grid");
      rerenderCatalog();
    },
  });
  const listBtn = createButton({
    label: "Lista",
    variant: viewMode === "list" ? "primary" : "secondary",
    onClick: () => {
      if (viewMode === "list") return;
      viewMode = "list";
      setViewMode("list");
      rerenderCatalog();
    },
  });
  rightGroup.append(gridBtn, listBtn);
  toolbar.append(leftGroup, rightGroup);
  container.appendChild(toolbar);

  // Chips de filtros ativos + botão limpar
  if (activeCount > 0) {
    const chipsRow = document.createElement("div");
    chipsRow.className = "v2-active-chips";
    if (state.unclassifiedOnly) {
      chipsRow.appendChild(createFilterChip({
        label: "Sem classificação",
        onRemove: () => navigateWithState({ ...state, unclassifiedOnly: false }),
      }));
    }
    if (state.categoryId) {
      const cat = (filtersData.categories || []).find((c) => String(c.id) === String(state.categoryId));
      chipsRow.appendChild(createFilterChip({
        label: `Categoria: ${cat ? cat.name : state.categoryId}`,
        onRemove: () => navigateWithState({ ...state, categoryId: null, subcategoryId: null }),
      }));
    }
    if (state.subcategoryId) {
      const sub = (filtersData.subcategories || []).find((s) => String(s.id) === String(state.subcategoryId));
      chipsRow.appendChild(createFilterChip({
        label: `Subcategoria: ${sub ? sub.name : state.subcategoryId}`,
        onRemove: () => navigateWithState({ ...state, subcategoryId: null }),
      }));
    }
    if (state.format) {
      chipsRow.appendChild(createFilterChip({
        label: `Formato: ${state.format.toUpperCase()}`,
        onRemove: () => navigateWithState({ ...state, format: null }),
      }));
    }
    if (state.language) {
      chipsRow.appendChild(createFilterChip({
        label: `Idioma: ${state.language.toUpperCase()}`,
        onRemove: () => navigateWithState({ ...state, language: null }),
      }));
    }
    if (state.readingStatus) {
      const labels = { reading: "Em andamento", unstarted: "Não iniciadas", completed: "Concluídas" };
      chipsRow.appendChild(createFilterChip({
        label: `Leitura: ${labels[state.readingStatus] || state.readingStatus}`,
        onRemove: () => navigateWithState({ ...state, readingStatus: null }),
      }));
    }
    chipsRow.appendChild(createButton({
      label: "Limpar filtros",
      variant: "ghost",
      onClick: () => navigateWithState({ categoryId: null, subcategoryId: null, format: null, language: null, readingStatus: null, unclassifiedOnly: false, sort: state.sort }),
    }));
    container.appendChild(chipsRow);
  }

  const countLine = document.createElement("p");
  countLine.className = "v2-page-subtitle";
  countLine.style.marginBottom = "1rem";
  countLine.textContent = plural(totalWorks, "obra encontrada", "obras encontradas");
  container.appendChild(countLine);

  const listHost = document.createElement("div");
  container.appendChild(listHost);

  const pagerHost = document.createElement("div");
  pagerHost.style.marginTop = "1.5rem";
  pagerHost.style.display = "flex";
  pagerHost.style.justifyContent = "center";
  container.appendChild(pagerHost);

  const rerenderCatalog = () => {
    gridBtn.className = `v2-btn ${viewMode === "grid" ? "v2-btn-primary" : "v2-btn-secondary"}`;
    listBtn.className = `v2-btn ${viewMode === "list" ? "v2-btn-primary" : "v2-btn-secondary"}`;
    listHost.innerHTML = "";
    pagerHost.innerHTML = "";
    if (loadedItems.length === 0) {
      listHost.appendChild(createEmptyState({
        title: "Nenhuma obra encontrada",
        description: activeCount > 0
          ? "Tente remover alguns filtros para ver mais resultados."
          : "Adicione documentos na administração para começar.",
        action: activeCount > 0 ? createButton({
          label: "Limpar filtros",
          variant: "secondary",
          onClick: () => navigateWithState({ categoryId: null, subcategoryId: null, format: null, language: null, readingStatus: null, unclassifiedOnly: false, sort: "title" }),
        }) : null,
      }));
      return;
    }

    renderBookCollection(listHost, loadedItems, viewMode, ctx.navigate);

    if (hasMore) {
      const moreBtn = createButton({
        label: `Carregar mais (${loadedItems.length} de ${totalWorks})`,
        variant: "secondary",
        onClick: async () => {
          moreBtn.disabled = true;
          moreBtn.textContent = "Carregando...";
          try {
            const next = await apiFetch(buildWorksUrl(loadedItems.length), { signal: ctx.signal });
            if (ctx.signal.aborted) return;
            loadedItems = loadedItems.concat(next.items || []);
            hasMore = Boolean(next.has_more);
            rerenderCatalog();
          } catch (err) {
            moreBtn.disabled = false;
            showToast(err.message || "Falha ao carregar mais obras");
          }
        },
      });
      pagerHost.appendChild(moreBtn);
    }
  };

  rerenderCatalog();
}

async function renderAuthorsDirectory(container, ctx) {
  const loading = createLoadingState("Carregando autores...");
  container.appendChild(loading);
  const data = await apiFetch("/api/v2/authors?limit=100&offset=0", { signal: ctx.signal });
  if (ctx.signal.aborted) return;
  loading.remove();

  let items = (data && data.items) || [];
  const total = (data && data.total) || 0;
  let hasMore = Boolean(data && data.has_more);

  const filterInput = document.createElement("input");
  filterInput.type = "search";
  filterInput.className = "v2-search-input";
  filterInput.placeholder = "Filtrar autores pelo nome...";
  filterInput.setAttribute("aria-label", "Filtrar autores");
  filterInput.style.maxWidth = "380px";
  filterInput.style.marginBottom = "1rem";
  container.appendChild(filterInput);

  const gridHost = document.createElement("div");
  container.appendChild(gridHost);
  const pagerHost = document.createElement("div");
  pagerHost.style.marginTop = "1.25rem";
  container.appendChild(pagerHost);

  const draw = () => {
    const needle = filterInput.value.trim().toLowerCase();
    const visible = needle ? items.filter((a) => (a.name || "").toLowerCase().includes(needle)) : items;
    gridHost.innerHTML = "";
    pagerHost.innerHTML = "";
    if (visible.length === 0) {
      gridHost.appendChild(createEmptyState({ title: "Nenhum autor encontrado" }));
      return;
    }
    const grid = document.createElement("div");
    grid.className = "v2-entity-grid";
    for (const a of visible) {
      const card = document.createElement("a");
      card.className = "v2-entity-card";
      card.href = `/author/${encodeURIComponent(a.id)}`;
      const t = document.createElement("span");
      t.className = "v2-entity-card-title";
      t.textContent = a.name;
      const m = document.createElement("span");
      m.className = "v2-entity-card-meta";
      m.textContent = plural(a.work_count, "obra", "obras");
      card.append(t, m);
      grid.appendChild(card);
    }
    gridHost.appendChild(grid);

    if (hasMore && !needle) {
      const btn = createButton({
        label: `Carregar mais autores (${items.length} de ${total})`,
        variant: "secondary",
        onClick: async () => {
          const next = await apiFetch(`/api/v2/authors?limit=100&offset=${items.length}`, { signal: ctx.signal });
          if (ctx.signal.aborted) return;
          items = items.concat(next.items || []);
          hasMore = Boolean(next.has_more);
          draw();
        },
      });
      pagerHost.appendChild(btn);
    }
  };

  filterInput.addEventListener("input", draw);
  draw();
}

async function renderSeriesDirectory(container, ctx) {
  const loading = createLoadingState("Carregando séries...");
  container.appendChild(loading);
  const data = await apiFetch("/api/v2/series?limit=100&offset=0", { signal: ctx.signal });
  if (ctx.signal.aborted) return;
  loading.remove();

  const items = (data && data.items) || [];
  if (items.length === 0) {
    container.appendChild(createEmptyState({
      title: "Nenhuma série identificada",
      description: "Séries aparecem aqui quando há dois ou mais volumes agrupados.",
    }));
    return;
  }
  const grid = document.createElement("div");
  grid.className = "v2-entity-grid";
  for (const s of items) {
    const card = document.createElement("a");
    card.className = "v2-entity-card";
    card.href = `/series/${encodeURIComponent(s.id)}`;
    const t = document.createElement("span");
    t.className = "v2-entity-card-title";
    t.textContent = s.name;
    const m = document.createElement("span");
    m.className = "v2-entity-card-meta";
    m.textContent = plural(s.volume_count, "volume", "volumes");
    card.append(t, m);
    grid.appendChild(card);
  }
  container.appendChild(grid);
}

async function renderCategoriesDirectory(container, ctx, libraryId) {
  const loading = createLoadingState("Carregando categorias...");
  container.appendChild(loading);
  const qs = libraryId ? `?library_id=${encodeURIComponent(libraryId)}` : "";
  const filters = await apiFetch(`/api/v2/filters${qs}`, { signal: ctx.signal });
  if (ctx.signal.aborted) return;
  loading.remove();

  const cats = (filters && filters.categories) || [];
  const subs = (filters && filters.subcategories) || [];
  const basePath = libraryId ? `/library/${encodeURIComponent(libraryId)}` : "/libraries";

  const grid = document.createElement("div");
  grid.className = "v2-entity-grid";
  for (const cat of cats) {
    const card = document.createElement("div");
    card.className = "v2-entity-card";
    const link = document.createElement("a");
    link.className = "v2-entity-card-title";
    link.href = `${basePath}?category_id=${encodeURIComponent(cat.id)}`;
    link.textContent = cat.name;
    const count = document.createElement("span");
    count.className = "v2-entity-card-meta";
    count.textContent = plural(cat.work_count, "obra", "obras");
    card.append(link, count);

    const catSubs = subs.filter((s) => Number(s.category_id) === Number(cat.id));
    if (catSubs.length > 0) {
      const subRow = document.createElement("div");
      subRow.className = "v2-row";
      subRow.style.flexWrap = "wrap";
      subRow.style.gap = "0.35rem";
      subRow.style.marginTop = "0.5rem";
      for (const sc of catSubs) {
        const a = document.createElement("a");
        a.className = "v2-chip";
        a.href = `${basePath}?category_id=${encodeURIComponent(cat.id)}&subcategory_id=${encodeURIComponent(sc.id)}`;
        a.textContent = `${sc.name} (${sc.work_count})`;
        subRow.appendChild(a);
      }
      card.appendChild(subRow);
    }
    grid.appendChild(card);
  }

  if ((filters.unclassified_count || 0) > 0) {
    const unc = document.createElement("a");
    unc.className = "v2-entity-card";
    unc.href = `${basePath}?unclassified=1`;
    const t = document.createElement("span");
    t.className = "v2-entity-card-title";
    t.textContent = "Sem classificação";
    const m = document.createElement("span");
    m.className = "v2-entity-card-meta";
    m.textContent = plural(filters.unclassified_count, "obra", "obras");
    unc.append(t, m);
    grid.appendChild(unc);
  }

  if (grid.childElementCount === 0) {
    container.appendChild(createEmptyState({ title: "Nenhuma categoria cadastrada" }));
  } else {
    container.appendChild(grid);
  }
}

/* ============================================================================
 * 4. DETALHE DE AUTOR / SÉRIE / OBRA (TRANSIÇÃO ATÉ FASE 13.6)
 * ========================================================================== */
async function renderAuthorOrSeriesView(main, ctx, mode) {
  const entityId = ctx.params.id;
  main.innerHTML = "";
  const loading = createLoadingState(mode === "author" ? "Carregando obras do autor..." : "Carregando volumes da série...");
  main.appendChild(loading);
  try {
    const qs = mode === "author"
      ? `author_id=${encodeURIComponent(entityId)}&limit=50`
      : `series_id=${encodeURIComponent(entityId)}&sort=series&limit=50`;
    const data = await apiFetch(`/api/v2/works?${qs}`, { signal: ctx.signal });
    if (ctx.signal.aborted) return;
    loading.remove();

    const works = (data && data.items) || [];
    let heading = mode === "author" ? "Autor" : "Série";
    if (works.length > 0) {
      if (mode === "series" && works[0].series_name) {
        heading = works[0].series_name;
      } else if (mode === "author") {
        const match = (works[0].authors || []).find((a) => a.id === entityId);
        if (match) heading = match.name;
      }
    }

    main.appendChild(createPageHeader({
      title: heading,
      subtitle: mode === "series"
        ? plural(data.total || works.length, "volume", "volumes")
        : plural(data.total || works.length, "obra", "obras"),
      actions: [createButton({
        label: mode === "author" ? "Todos os autores" : "Todas as séries",
        variant: "secondary",
        onClick: () => ctx.navigate(mode === "author" ? "/authors" : "/series"),
      })],
    }));

    if (works.length === 0) {
      main.appendChild(createEmptyState({ title: "Nenhuma obra encontrada" }));
      return;
    }

    renderBookCollection(main, works, "grid", ctx.navigate);
  } catch (err) {
    if (ctx.signal.aborted) return;
    loading.remove();
    main.appendChild(createErrorState({ description: err.message }));
  }
}

async function renderBookDetailView(main, ctx) {
  const idParam = ctx.params.id;
  main.innerHTML = "";
  const loading = createLoadingState("Carregando obra...");
  main.appendChild(loading);
  try {
    let work = null;
    try {
      const assoc = await apiFetch(`/api/v2/books/${encodeURIComponent(idParam)}/association`, { signal: ctx.signal });
      work = assoc && assoc.work;
    } catch {
      work = await apiFetch(`/api/v2/works/${encodeURIComponent(idParam)}`, { signal: ctx.signal });
    }
    if (ctx.signal.aborted) return;
    loading.remove();
    if (!work) {
      main.appendChild(createErrorState({ title: "Obra não encontrada", description: "Este documento não está disponível." }));
      return;
    }

    const primaryBookId = work.primary_book_id || idParam;
    const authorsLine = (work.authors || [])
      .map((a) => (a.role && a.role !== "author" ? `${a.name} (${a.role})` : a.name))
      .join(" · ");

    main.appendChild(createPageHeader({
      title: work.title || "Obra",
      subtitle: [authorsLine, work.series_name ? `${work.series_name}${work.series_index ? ` #${work.series_index}` : ""}` : ""].filter(Boolean).join(" — "),
      actions: [
        createButton({
          label: "Ler agora",
          variant: "primary",
          onClick: () => window.location.assign(`/reader/${encodeURIComponent(primaryBookId)}`),
        }),
        createButton({
          label: "Voltar",
          variant: "secondary",
          onClick: () => (window.history.length > 1 ? window.history.back() : ctx.navigate("/libraries")),
        }),
      ],
    }));

    const panel = document.createElement("div");
    panel.className = "v2-panel v2-stack";
    if (work.synopsis) {
      const p = document.createElement("p");
      p.className = "v2-editorial-copy";
      p.textContent = work.synopsis;
      panel.appendChild(p);
    }

    const metaRow = document.createElement("div");
    metaRow.className = "v2-row";
    metaRow.style.flexWrap = "wrap";
    metaRow.style.gap = "0.5rem";
    for (const a of (work.authors || [])) {
      metaRow.appendChild(createButton({
        label: a.name,
        variant: "secondary",
        onClick: () => ctx.navigate(`/author/${encodeURIComponent(a.id)}`),
      }));
    }
    if (work.series_id && work.series_name) {
      metaRow.appendChild(createButton({
        label: `Série: ${work.series_name}`,
        variant: "secondary",
        onClick: () => ctx.navigate(`/series/${encodeURIComponent(work.series_id)}`),
      }));
    }
    if (metaRow.childElementCount > 0) panel.appendChild(metaRow);

    const edSection = document.createElement("section");
    edSection.className = "v2-stack";
    edSection.appendChild(createSectionHeader({
      title: `Edições e arquivos (${plural(work.edition_count || 0, "edição", "edições")} · ${plural(work.file_count || 0, "arquivo", "arquivos")})`,
    }));

    for (const ed of (work.editions || [])) {
      const edCard = document.createElement("div");
      edCard.className = "v2-panel v2-stack";
      const edTitle = document.createElement("strong");
      edTitle.textContent = [
        ed.title || work.title,
        ed.edition_label || "",
        ed.publish_year ? `(${ed.publish_year})` : "",
        ed.language ? `[${ed.language.toUpperCase()}]` : "",
      ].filter(Boolean).join(" ");
      edCard.appendChild(edTitle);

      const edMeta = document.createElement("p");
      edMeta.className = "v2-page-subtitle";
      edMeta.textContent = [
        ed.publisher_name ? `Editora: ${ed.publisher_name}` : "",
        ed.isbn13 ? `ISBN-13: ${ed.isbn13}` : "",
        ed.translator_names ? `Tradução: ${ed.translator_names}` : "",
      ].filter(Boolean).join(" · ") || "Edição local";
      edCard.appendChild(edMeta);

      for (const f of (ed.files || [])) {
        const fRow = document.createElement("div");
        fRow.className = "v2-row";
        fRow.style.justifyContent = "space-between";
        fRow.style.flexWrap = "wrap";
        fRow.style.gap = "0.5rem";

        const label = document.createElement("span");
        const sizeMb = f.filesize ? `${(f.filesize / (1024 * 1024)).toFixed(2)} MB` : "";
        label.textContent = `${(f.format || "").toUpperCase()} · ${f.filename || f.id}${sizeMb ? ` · ${sizeMb}` : ""}`;
        fRow.appendChild(label);

        const acts = document.createElement("div");
        acts.className = "v2-row";
        acts.style.gap = "0.4rem";
        acts.appendChild(createButton({
          label: "Ler",
          variant: "primary",
          onClick: () => window.location.assign(`/reader/${encodeURIComponent(f.id)}`),
        }));
        acts.appendChild(createButton({
          label: "Baixar",
          variant: "secondary",
          onClick: () => window.location.assign(`/api/books/${encodeURIComponent(f.id)}/download`),
        }));
        fRow.appendChild(acts);
        edCard.appendChild(fRow);
      }
      edSection.appendChild(edCard);
    }

    panel.appendChild(edSection);
    main.appendChild(panel);
  } catch (err) {
    if (ctx.signal.aborted) return;
    loading.remove();
    main.appendChild(createErrorState({ title: "Obra não encontrada", description: err.message }));
  }
}

/* ============================================================================
 * 5. BUSCA INTEGRADA (/search)
 * ========================================================================== */
async function renderSearchView(main, ctx) {
  main.innerHTML = "";
  const initialQ = ctx.query.get("q") || "";
  const initialFormat = ctx.query.get("format") || "";
  const initialSort = ctx.query.get("sort") || "relevance";

  main.appendChild(createPageHeader({
    title: "Busca",
    subtitle: "Pesquise por título, autor, série ou ISBN em todo o seu acervo.",
  }));

  const form = document.createElement("form");
  form.className = "v2-search-bar";
  form.setAttribute("role", "search");

  const input = document.createElement("input");
  input.id = "v2-search-input";
  input.type = "search";
  input.className = "v2-search-input";
  input.value = initialQ;
  input.placeholder = "Digite título, autor, série ou ISBN...";
  input.setAttribute("aria-label", "Buscar no acervo");

  const fmtSelect = document.createElement("select");
  fmtSelect.className = "v2-select";
  fmtSelect.setAttribute("aria-label", "Filtrar formato na busca");
  for (const opt of [
    { value: "", label: "Todos os formatos" },
    { value: "pdf", label: "PDF" },
    { value: "epub", label: "EPUB" },
  ]) {
    const o = document.createElement("option");
    o.value = opt.value;
    o.textContent = opt.label;
    if (opt.value === initialFormat) o.selected = true;
    fmtSelect.appendChild(o);
  }

  const submitBtn = createButton({ label: "Buscar", variant: "primary", type: "submit" });
  form.append(input, fmtSelect, submitBtn);
  main.appendChild(form);

  const resultsBox = document.createElement("div");
  main.appendChild(resultsBox);

  const abort = new AbortController();
  let debounceTimer = null;
  let activeReqController = null;

  const updateUrlAndRun = (qVal, fmtVal, sortVal, push = true) => {
    const sp = new URLSearchParams();
    if (qVal) sp.set("q", qVal);
    if (fmtVal) sp.set("format", fmtVal);
    if (sortVal && sortVal !== "relevance") sp.set("sort", sortVal);
    const target = sp.toString() ? `/search?${sp.toString()}` : "/search";
    if (push) {
      window.history.pushState({}, "", target);
    } else {
      window.history.replaceState({}, "", target);
    }
    runSearch(qVal, fmtVal, sortVal);
  };

  const runSearch = async (qVal, fmtVal, sortVal) => {
    if (activeReqController) activeReqController.abort();
    const term = (qVal || "").trim();
    resultsBox.innerHTML = "";
    if (!term) {
      resultsBox.appendChild(createEmptyState({
        title: "O que você procura?",
        description: "Experimente buscar pelo sobrenome de um autor, título da obra ou número ISBN.",
        action: createButton({ label: "Explorar bibliotecas", variant: "secondary", onClick: () => ctx.navigate("/libraries") }),
      }));
      return;
    }

    activeReqController = new AbortController();
    const sig = activeReqController.signal;
    const loading = createLoadingState("Buscando no acervo...");
    resultsBox.appendChild(loading);

    try {
      const sp = new URLSearchParams({ q: term, limit: "36", sort: sortVal || "relevance" });
      if (fmtVal) sp.set("format", fmtVal);
      const data = await apiFetch(`/api/v2/search?${sp.toString()}`, { signal: sig });
      if (sig.aborted || ctx.signal.aborted) return;
      loading.remove();

      const authors = (data && data.authors) || [];
      const series = (data && data.series) || [];
      const worksObj = (data && data.works) || { items: [], total: 0 };
      const works = worksObj.items || [];

      if (authors.length === 0 && series.length === 0 && works.length === 0) {
        resultsBox.appendChild(createEmptyState({
          title: `Nenhum resultado para "${term}"`,
          description: "Verifique a ortografia, tente um termo mais curto ou remova o filtro de formato.",
          action: createButton({ label: "Ver todas as obras", variant: "secondary", onClick: () => ctx.navigate("/libraries") }),
        }));
        return;
      }

      if (authors.length > 0) {
        const aSec = document.createElement("section");
        aSec.className = "v2-section";
        aSec.appendChild(createSectionHeader({ title: `Autores (${authors.length})` }));
        const grid = document.createElement("div");
        grid.className = "v2-entity-grid";
        for (const a of authors) {
          const card = document.createElement("a");
          card.className = "v2-entity-card";
          card.href = `/author/${encodeURIComponent(a.id)}`;
          const t = document.createElement("span");
          t.className = "v2-entity-card-title";
          t.textContent = a.name;
          const m = document.createElement("span");
          m.className = "v2-entity-card-meta";
          m.textContent = plural(a.work_count, "obra", "obras");
          card.append(t, m);
          grid.appendChild(card);
        }
        aSec.appendChild(grid);
        resultsBox.appendChild(aSec);
      }

      if (series.length > 0) {
        const sSec = document.createElement("section");
        sSec.className = "v2-section";
        sSec.appendChild(createSectionHeader({ title: `Séries (${series.length})` }));
        const grid = document.createElement("div");
        grid.className = "v2-entity-grid";
        for (const s of series) {
          const card = document.createElement("a");
          card.className = "v2-entity-card";
          card.href = `/series/${encodeURIComponent(s.id)}`;
          const t = document.createElement("span");
          t.className = "v2-entity-card-title";
          t.textContent = s.name;
          const m = document.createElement("span");
          m.className = "v2-entity-card-meta";
          m.textContent = plural(s.volume_count, "volume", "volumes");
          card.append(t, m);
          grid.appendChild(card);
        }
        sSec.appendChild(grid);
        resultsBox.appendChild(sSec);
      }

      if (works.length > 0) {
        const wSec = document.createElement("section");
        wSec.className = "v2-section";
        wSec.appendChild(createSectionHeader({ title: `Obras (${worksObj.total || works.length})` }));
        renderBookCollection(wSec, works, "grid", ctx.navigate);
        resultsBox.appendChild(wSec);
      }
    } catch (err) {
      if (!sig.aborted && !ctx.signal.aborted) {
        resultsBox.innerHTML = "";
        resultsBox.appendChild(createErrorState({ description: err.message }));
      }
    }
  };

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    clearTimeout(debounceTimer);
    updateUrlAndRun(input.value.trim(), fmtSelect.value, initialSort, true);
  }, { signal: abort.signal });

  input.addEventListener("input", () => {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => {
      updateUrlAndRun(input.value.trim(), fmtSelect.value, initialSort, false);
    }, 280);
  }, { signal: abort.signal });

  fmtSelect.addEventListener("change", () => {
    updateUrlAndRun(input.value.trim(), fmtSelect.value, initialSort, true);
  }, { signal: abort.signal });

  runSearch(initialQ, initialFormat, initialSort);
  return () => {
    clearTimeout(debounceTimer);
    if (activeReqController) activeReqController.abort();
    abort.abort();
  };
}

function renderTransitionBridgeView(main, { title, description, legacyKey }) {
  main.innerHTML = "";
  main.appendChild(createPageHeader({ title, subtitle: description }));
  main.appendChild(createEmptyState({
    title,
    description: "Esta seção ainda utiliza a visualização clássica enquanto sua migração dedicada é concluída.",
    action: createButton({
      label: `Abrir ${title}`,
      variant: "primary",
      onClick: () => {
        showToast(`Abrindo ${title}...`);
        openLegacySurface(legacyKey);
      },
    }),
  }));
}

/* ============================================================================
 * 6. LOGIN EDITORIAL NATIVO NA ROTA /
 * ========================================================================== */
function renderLoginScreen(root, authStatus) {
  root.innerHTML = "";
  const shell = document.createElement("div");
  shell.className = "v2-auth-shell";

  const card = document.createElement("form");
  card.id = "v2-login-form";
  card.className = "v2-auth-card";

  const title = document.createElement("h1");
  title.className = "v2-page-title";
  title.textContent = "Lectoria";

  const sub = document.createElement("p");
  sub.className = "v2-page-subtitle";
  sub.textContent = "Entre para acessar sua biblioteca pessoal.";

  const errBox = document.createElement("p");
  errBox.className = "v2-page-subtitle";
  errBox.style.color = "var(--v2-status-danger)";
  errBox.hidden = true;

  const mkInput = (id, label, type, autocomplete) => {
    const wrap = document.createElement("div");
    wrap.className = "v2-stack";
    wrap.style.gap = "0.35rem";
    const lbl = document.createElement("label");
    lbl.className = "v2-label";
    lbl.htmlFor = id;
    lbl.textContent = label;
    const inp = document.createElement("input");
    inp.id = id;
    inp.type = type;
    inp.required = true;
    inp.autocomplete = autocomplete;
    inp.className = "v2-search-input";
    wrap.append(lbl, inp);
    return { wrap, inp };
  };

  const userField = mkInput("v2-login-username", "Usuário", "text", "username");
  const passField = mkInput("v2-login-password", "Senha", "password", "current-password");
  const submitBtn = createButton({ label: "Entrar", variant: "primary", type: "submit" });

  card.append(title, sub, errBox, userField.wrap, passField.wrap, submitBtn);

  if (authStatus && authStatus.needs_setup) {
    const setupLink = document.createElement("a");
    setupLink.href = "/classic";
    setupLink.className = "v2-section-action";
    setupLink.textContent = "Configurar primeiro administrador";
    card.appendChild(setupLink);
  }

  card.addEventListener("submit", async (e) => {
    e.preventDefault();
    errBox.hidden = true;
    submitBtn.disabled = true;
    submitBtn.textContent = "Entrando...";
    try {
      await apiFetch("/api/auth/login", {
        method: "POST",
        body: { username: userField.inp.value.trim(), password: passField.inp.value },
      });
      window.location.reload();
    } catch (err) {
      errBox.textContent = err.message || "Credenciais inválidas.";
      errBox.hidden = false;
      submitBtn.disabled = false;
      submitBtn.textContent = "Entrar";
    }
  });

  shell.appendChild(card);
  root.appendChild(shell);
  userField.inp.focus();
}

/* ============================================================================
 * 7. BOOT DO SHELL
 * ========================================================================== */
async function boot() {
  const root = document.getElementById("v2-app");
  if (!root) return;

  const auth = await fetchAuthStatus();
  if (!auth.authenticated) {
    renderLoginScreen(root, auth);
    return;
  }

  let router = null;
  const layout = mountShell({
    root,
    mode: "library",
    user: auth.user,
    onNavigate: (url) => router && router.navigate(url),
  });

  router = createRouter({
    routes: [
      { path: "/", handler: (ctx) => renderHomeView(layout.main, ctx, auth.user) },
      { path: "/libraries", handler: (ctx) => renderLibrariesView(layout.main, ctx) },
      { path: "/library/:id", handler: (ctx) => renderLibrariesView(layout.main, ctx) },
      { path: "/authors", handler: (ctx) => renderLibrariesView(layout.main, ctx, "authors") },
      { path: "/series", handler: (ctx) => renderLibrariesView(layout.main, ctx, "series") },
      { path: "/categories", handler: (ctx) => renderLibrariesView(layout.main, ctx, "categories") },
      { path: "/book/:id", handler: (ctx) => renderWorkDetailView(layout.main, ctx) },
      { path: "/author/:id", handler: (ctx) => renderAuthorOrSeriesView(layout.main, ctx, "author") },
      { path: "/series/:id", handler: (ctx) => renderAuthorOrSeriesView(layout.main, ctx, "series") },
      { path: "/search", handler: (ctx) => renderSearchView(layout.main, ctx) },
      { path: "/me", handler: (ctx) => renderMySpaceOverview(layout.main, ctx, auth.user) },
      { path: "/me/favorites", handler: (ctx) => renderPersonalListView(layout.main, ctx, "favorites") },
      { path: "/me/want-to-read", handler: (ctx) => renderPersonalListView(layout.main, ctx, "want-to-read") },
      { path: "/me/collections", handler: (ctx) => renderCollectionsView(layout.main, ctx) },
      { path: "/me/notebook", handler: (ctx) => renderNotebookView(layout.main, ctx) },
      { path: "/me/community", handler: (ctx) => renderCommunityView(layout.main, ctx) },
      { path: "/me/atlas", handler: (ctx) => renderAtlasView(layout.main, ctx) },
      { path: "/me/clubs", handler: (ctx) => renderClubsListView(layout.main, ctx) },
      { path: "/me/clubs/:id", handler: (ctx) => renderClubDetailView(layout.main, ctx) },
      { path: "/me/clubs/:id/readings/:rid", handler: (ctx) => renderCollectiveReadView(layout.main, ctx) },
      { path: "/settings", handler: (ctx) => renderSettingsView(layout.main, ctx) },
    ],
    notFoundHandler: () => {
      layout.main.innerHTML = "";
      layout.main.appendChild(createEmptyState({
        title: "Página não encontrada",
        description: "O endereço solicitado não corresponde a uma rota conhecida da biblioteca.",
        action: createButton({ label: "Voltar ao início", variant: "primary", onClick: () => router.navigate("/") }),
      }));
    },
    onRouteChange: (ctx) => layout.setActivePath(ctx.pathname),
  });

  router.start();
}

boot();
