/**
 * Entrypoint ES Module da Fundação do Shell da Biblioteca 2.0 (`static/library-v2.html`).
 * Adaptado na Fase 13.4 para consumir o modelo bibliográfico v14:
 * bibliotecas estruturais, obras, edições/arquivos, autores, séries e filtros hierárquicos.
 */
import { fetchAuthStatus } from "./core/auth.js";
import { apiFetch } from "./core/http.js";
import { createRouter } from "./core/router.js";
import { mountShell } from "./layouts/shell.js";
import { openLegacySurface } from "./adapters/legacy-bridge.js";
import {
  createBookCard,
  createButton,
  createEmptyState,
  createErrorState,
  createFormField,
  createLibraryCard,
  createLoadingState,
  createPageHeader,
  createSectionHeader,
  showToast,
} from "./components/ui.js";

function workToCardBook(work) {
  const authorNames = Array.isArray(work.authors)
    ? work.authors.map((a) => a.name).filter(Boolean).join(", ")
    : "";
  const extraParts = [];
  if (work.edition_count > 1) extraParts.push(`${work.edition_count} edições`);
  else if (work.file_count > 1) extraParts.push(`${work.file_count} arquivos`);
  if (work.volume_label) extraParts.push(work.volume_label);
  const subtitle = [authorNames, extraParts.join(" · ")].filter(Boolean).join(" — ");
  return {
    id: work.primary_book_id || work.id,
    work_id: work.id,
    title: work.title || "Sem título",
    author: subtitle || "Autor desconhecido",
    format: Array.isArray(work.formats) ? work.formats.join("/").toUpperCase() : "",
    progress_percent: work.progress_percent || 0,
  };
}

function handleBookAction(action, book, navigate) {
  if (action === "details") {
    navigate(`/book/${encodeURIComponent(book.id)}`);
  } else if (action === "read") {
    window.location.assign(`/reader/${encodeURIComponent(book.id)}`);
  } else if (action === "download") {
    window.location.assign(`/api/books/${encodeURIComponent(book.id)}/download`);
  }
}

function buildFilterBar(filters, state, onChange) {
  const bar = document.createElement("div");
  bar.className = "v2-row";
  bar.style.flexWrap = "wrap";
  bar.style.gap = "0.5rem";
  bar.style.marginBottom = "1rem";

  const mkPill = (label, active, onClick) => {
    const btn = createButton({
      label,
      variant: active ? "primary" : "secondary",
      onClick,
    });
    btn.style.padding = "0.35rem 0.75rem";
    btn.style.fontSize = "0.85rem";
    return btn;
  };

  bar.appendChild(mkPill("Todas", !state.categoryId && !state.unclassifiedOnly, () => {
    onChange({ categoryId: null, subcategoryId: null, unclassifiedOnly: false });
  }));

  for (const cat of (filters.categories || [])) {
    bar.appendChild(mkPill(`${cat.name} (${cat.work_count})`, String(state.categoryId) === String(cat.id) && !state.unclassifiedOnly, () => {
      onChange({ categoryId: cat.id, subcategoryId: null, unclassifiedOnly: false });
    }));
  }

  if ((filters.unclassified_count || 0) > 0) {
    bar.appendChild(mkPill(`Sem classificação (${filters.unclassified_count})`, Boolean(state.unclassifiedOnly), () => {
      onChange({ categoryId: null, subcategoryId: null, unclassifiedOnly: true });
    }));
  }

  // Subcategorias estritamente compatíveis com a categoria selecionada
  if (state.categoryId && Array.isArray(filters.subcategories) && filters.subcategories.length > 0) {
    const subWrap = document.createElement("div");
    subWrap.className = "v2-row";
    subWrap.style.flexWrap = "wrap";
    subWrap.style.gap = "0.4rem";
    subWrap.style.width = "100%";
    subWrap.style.marginTop = "0.25rem";

    for (const sub of filters.subcategories) {
      subWrap.appendChild(mkPill(`${sub.name} (${sub.work_count})`, String(state.subcategoryId) === String(sub.id), () => {
        onChange({
          categoryId: state.categoryId,
          subcategoryId: String(state.subcategoryId) === String(sub.id) ? null : sub.id,
          unclassifiedOnly: false,
        });
      }));
    }
    bar.appendChild(subWrap);
  }

  return bar;
}

async function renderLibrariesView(main, ctx) {
  const libraryId = ctx.params.id || null;
  const categoryId = ctx.query.get("category_id") || null;
  const subcategoryId = ctx.query.get("subcategory_id") || null;
  const unclassifiedOnly = ctx.query.get("unclassified") === "1";

  main.innerHTML = "";
  const loading = createLoadingState("Carregando bibliotecas e obras...");
  main.appendChild(loading);

  try {
    const worksParams = new URLSearchParams({ limit: "36" });
    if (categoryId) worksParams.set("category_id", categoryId);
    if (subcategoryId) worksParams.set("subcategory_id", subcategoryId);
    if (unclassifiedOnly) worksParams.set("unclassified_only", "true");

    const filterParams = new URLSearchParams();
    if (libraryId) filterParams.set("library_id", libraryId);
    if (categoryId) filterParams.set("category_id", categoryId);

    const worksEndpoint = libraryId
      ? `/api/v2/libraries/${encodeURIComponent(libraryId)}/works?${worksParams.toString()}`
      : `/api/v2/works?${worksParams.toString()}`;

    const [libsData, worksData, filtersData, authorsData, seriesData] = await Promise.all([
      apiFetch("/api/v2/libraries", { signal: ctx.signal }),
      apiFetch(worksEndpoint, { signal: ctx.signal }),
      apiFetch(`/api/v2/filters?${filterParams.toString()}`, { signal: ctx.signal }),
      !libraryId ? apiFetch("/api/v2/authors?limit=8", { signal: ctx.signal }).catch(() => ({ items: [] })) : Promise.resolve({ items: [] }),
      !libraryId ? apiFetch("/api/v2/series?limit=6", { signal: ctx.signal }).catch(() => ({ items: [] })) : Promise.resolve({ items: [] }),
    ]);
    if (ctx.signal.aborted) return;
    loading.remove();

    const libraries = (libsData && libsData.libraries) || [];
    const activeLib = libraryId ? libraries.find((l) => l.id === libraryId) : null;
    const works = (worksData && worksData.items) || [];
    const totalWorks = (worksData && worksData.total) || 0;

    main.appendChild(createPageHeader({
      title: activeLib ? activeLib.name : "Bibliotecas",
      subtitle: activeLib
        ? `${activeLib.work_count} obras · ${activeLib.file_count} arquivos (${activeLib.kind === "virtual" ? "Biblioteca virtual" : "Biblioteca física"})`
        : `${libraries.length} biblioteca(s) estruturais · ${totalWorks} obras no recorte atual.`,
      actions: [
        ...(libraryId ? [createButton({ label: "Todas as bibliotecas", variant: "secondary", onClick: () => ctx.navigate("/libraries") })] : []),
        createButton({
          label: "Abrir visão clássica",
          variant: "secondary",
          onClick: () => openLegacySurface("home"),
        }),
      ],
    }));

    // 1. Bibliotecas estruturais (apenas na visão geral /libraries)
    if (!libraryId && libraries.length > 0) {
      const libSection = document.createElement("section");
      libSection.className = "v2-section";
      libSection.appendChild(createSectionHeader({ title: "Minhas bibliotecas" }));
      const libGrid = document.createElement("div");
      libGrid.className = "v2-library-grid";
      for (const lib of libraries) {
        const firstBookId = Array.isArray(lib.sample_book_ids) && lib.sample_book_ids[0];
        libGrid.appendChild(createLibraryCard({
          title: lib.name,
          subtitle: `${lib.work_count} obras · ${lib.file_count} arquivos`,
          href: `/library/${encodeURIComponent(lib.id)}`,
          coverUrl: firstBookId ? `/api/books/${encodeURIComponent(firstBookId)}/cover?variant=card` : "",
        }));
      }
      libSection.appendChild(libGrid);
      main.appendChild(libSection);
    }

    // 2. Filtros hierárquicos (Categorias -> Subcategorias compatíveis + Sem classificação)
    const navToFilter = (next) => {
      const base = libraryId ? `/library/${encodeURIComponent(libraryId)}` : "/libraries";
      const sp = new URLSearchParams();
      if (next.unclassifiedOnly) {
        sp.set("unclassified", "1");
      } else {
        if (next.categoryId) sp.set("category_id", String(next.categoryId));
        if (next.subcategoryId) sp.set("subcategory_id", String(next.subcategoryId));
      }
      const qs = sp.toString();
      ctx.navigate(qs ? `${base}?${qs}` : base);
    };

    const filterSection = document.createElement("section");
    filterSection.className = "v2-section";
    filterSection.appendChild(createSectionHeader({
      title: unclassifiedOnly ? `Documentos sem classificação (${totalWorks})` : `Obras (${totalWorks})`,
      actionLabel: "Buscar",
      actionHref: "/search",
    }));
    filterSection.appendChild(buildFilterBar(filtersData || {}, { categoryId, subcategoryId, unclassifiedOnly }, navToFilter));

    if (works.length === 0) {
      filterSection.appendChild(createEmptyState({
        title: unclassifiedOnly ? "Nenhum documento sem classificação" : "Nenhuma obra encontrada",
        description: unclassifiedOnly
          ? "Todas as obras deste recorte já possuem classificação temática."
          : "Ajuste os filtros ou adicione fontes na administração.",
      }));
    } else {
      const grid = document.createElement("div");
      grid.className = "v2-book-grid";
      for (const work of works) {
        grid.appendChild(createBookCard({
          book: workToCardBook(work),
          onMenuAction: (act, b) => handleBookAction(act, b, ctx.navigate),
        }));
      }
      filterSection.appendChild(grid);
    }
    main.appendChild(filterSection);

    // 3. Navegação rápida por Autores e Séries (na visão geral)
    const authors = (authorsData && authorsData.items) || [];
    if (!libraryId && authors.length > 0) {
      const aSec = document.createElement("section");
      aSec.className = "v2-section";
      aSec.appendChild(createSectionHeader({ title: "Autores" }));
      const row = document.createElement("div");
      row.className = "v2-row";
      row.style.flexWrap = "wrap";
      row.style.gap = "0.5rem";
      for (const a of authors) {
        row.appendChild(createButton({
          label: `${a.name} (${a.work_count})`,
          variant: "secondary",
          onClick: () => ctx.navigate(`/author/${encodeURIComponent(a.id)}`),
        }));
      }
      aSec.appendChild(row);
      main.appendChild(aSec);
    }

    const seriesList = (seriesData && seriesData.items) || [];
    if (!libraryId && seriesList.length > 0) {
      const sSec = document.createElement("section");
      sSec.className = "v2-section";
      sSec.appendChild(createSectionHeader({ title: "Séries e volumes" }));
      const row = document.createElement("div");
      row.className = "v2-row";
      row.style.flexWrap = "wrap";
      row.style.gap = "0.5rem";
      for (const s of seriesList) {
        row.appendChild(createButton({
          label: `${s.name} (${s.volume_count} vol.)`,
          variant: "secondary",
          onClick: () => ctx.navigate(`/series/${encodeURIComponent(s.id)}`),
        }));
      }
      sSec.appendChild(row);
      main.appendChild(sSec);
    }
  } catch (err) {
    if (ctx.signal.aborted) return;
    loading.remove();
    main.appendChild(createErrorState({
      description: err.message,
      onRetry: () => renderLibrariesView(main, ctx),
    }));
  }
}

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
      subtitle: `${data.total || works.length} obra(s) encontradas.`,
      actions: [createButton({ label: "Voltar às bibliotecas", variant: "secondary", onClick: () => ctx.navigate("/libraries") })],
    }));

    if (works.length === 0) {
      main.appendChild(createEmptyState({ title: "Nenhuma obra encontrada" }));
      return;
    }

    const grid = document.createElement("div");
    grid.className = "v2-book-grid";
    for (const work of works) {
      grid.appendChild(createBookCard({
        book: workToCardBook(work),
        onMenuAction: (act, b) => handleBookAction(act, b, ctx.navigate),
      }));
    }
    main.appendChild(grid);
  } catch (err) {
    if (ctx.signal.aborted) return;
    loading.remove();
    main.appendChild(createErrorState({ description: err.message }));
  }
}

async function renderBookDetailView(main, ctx) {
  const idParam = ctx.params.id;
  main.innerHTML = "";
  const loading = createLoadingState("Carregando obra e edições...");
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
      main.appendChild(createErrorState({ title: "Obra não encontrada", description: "Registro bibliográfico indisponível." }));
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
          label: "Voltar às bibliotecas",
          variant: "secondary",
          onClick: () => ctx.navigate("/libraries"),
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

    // Edições e arquivos físicos
    const edSection = document.createElement("section");
    edSection.className = "v2-stack";
    edSection.appendChild(createSectionHeader({
      title: `Edições e arquivos (${work.edition_count || 0} ed. · ${work.file_count || 0} arq.)`,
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
        ed.translator_names ? `Trad.: ${ed.translator_names}` : "",
      ].filter(Boolean).join(" · ") || "Edição local sem ISBN";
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
    main.appendChild(createErrorState({
      title: "Obra não encontrada",
      description: err.message,
    }));
  }
}

async function renderSearchView(main, ctx) {
  main.innerHTML = "";
  const initialQ = ctx.query.get("q") || "";
  main.appendChild(createPageHeader({ title: "Busca", subtitle: "Pesquisa por título, autor ou ISBN no catálogo bibliográfico." }));
  const field = createFormField({
    id: "v2-search-input",
    label: "Termo de busca",
    value: initialQ,
    placeholder: "Título, autor ou ISBN",
  });
  const form = document.createElement("form");
  form.className = "v2-row";
  form.style.marginBottom = "1.5rem";
  form.append(field.root, createButton({ label: "Buscar", variant: "primary", type: "submit" }));
  main.appendChild(form);

  const resultsBox = document.createElement("div");
  main.appendChild(resultsBox);

  const abort = new AbortController();
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = field.input.value.trim();
    ctx.navigate(q ? `/search?q=${encodeURIComponent(q)}` : "/search");
  }, { signal: abort.signal });

  if (initialQ) {
    resultsBox.appendChild(createLoadingState("Buscando..."));
    try {
      const data = await apiFetch(`/api/v2/works?limit=36&q=${encodeURIComponent(initialQ)}`, { signal: ctx.signal });
      if (ctx.signal.aborted) return () => abort.abort();
      resultsBox.innerHTML = "";
      const works = (data && data.items) || [];
      if (works.length === 0) {
        resultsBox.appendChild(createEmptyState({ title: "Nenhum resultado encontrado" }));
      } else {
        const grid = document.createElement("div");
        grid.className = "v2-book-grid";
        for (const work of works) {
          grid.appendChild(createBookCard({
            book: workToCardBook(work),
            onMenuAction: (act, b) => handleBookAction(act, b, ctx.navigate),
          }));
        }
        resultsBox.appendChild(grid);
      }
    } catch (err) {
      if (!ctx.signal.aborted) {
        resultsBox.innerHTML = "";
        resultsBox.appendChild(createErrorState({ description: err.message }));
      }
    }
  }
  return () => abort.abort();
}

function renderTransitionBridgeView(main, { title, description, legacyKey }) {
  main.innerHTML = "";
  main.appendChild(createPageHeader({ title, subtitle: description }));
  main.appendChild(createEmptyState({
    title: `${title} disponível no adaptador de transição`,
    description: "Todas as funcionalidades existentes permanecem acessíveis enquanto a migração dedicada avança nas próximas fases.",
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

async function boot() {
  const root = document.getElementById("v2-app");
  if (!root) return;

  const auth = await fetchAuthStatus();
  if (!auth.authenticated) {
    window.location.assign("/");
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
      { path: "/libraries", handler: (ctx) => renderLibrariesView(layout.main, ctx) },
      { path: "/library/:id", handler: (ctx) => renderLibrariesView(layout.main, ctx) },
      { path: "/book/:id", handler: (ctx) => renderBookDetailView(layout.main, ctx) },
      { path: "/author/:id", handler: (ctx) => renderAuthorOrSeriesView(layout.main, ctx, "author") },
      { path: "/series/:id", handler: (ctx) => renderAuthorOrSeriesView(layout.main, ctx, "series") },
      { path: "/search", handler: (ctx) => renderSearchView(layout.main, ctx) },
      { path: "/me", handler: () => renderTransitionBridgeView(layout.main, { title: "Meu espaço", description: "Favoritos, coleções, caderno, Atlas e clubes.", legacyKey: "home" }) },
      { path: "/me/favorites", handler: () => renderTransitionBridgeView(layout.main, { title: "Favoritos", description: "Suas obras marcadas como favoritas.", legacyKey: "home" }) },
      { path: "/me/want-to-read", handler: () => renderTransitionBridgeView(layout.main, { title: "Quero ler", description: "Sua lista de próximas leituras.", legacyKey: "home" }) },
      { path: "/me/collections", handler: () => renderTransitionBridgeView(layout.main, { title: "Coleções", description: "Suas coleções pessoais.", legacyKey: "home" }) },
      { path: "/me/atlas", handler: () => renderTransitionBridgeView(layout.main, { title: "Atlas", description: "Conhecimento conectado, conceitos e reflexões.", legacyKey: "atlas" }) },
      { path: "/me/clubs", handler: () => renderTransitionBridgeView(layout.main, { title: "Clubes", description: "Clubes de leitura e leituras coletivas.", legacyKey: "clubs" }) },
      { path: "/settings", handler: () => renderTransitionBridgeView(layout.main, { title: "Configurações", description: "Perfil, privacidade e preferências pessoais.", legacyKey: "home" }) },
    ],
    notFoundHandler: () => {
      layout.main.innerHTML = "";
      layout.main.appendChild(createEmptyState({
        title: "Página não encontrada",
        description: "O endereço solicitado não corresponde a uma rota conhecida da biblioteca.",
        action: createButton({ label: "Voltar ao início", variant: "primary", onClick: () => window.location.assign("/") }),
      }));
    },
    onRouteChange: (ctx) => layout.setActivePath(ctx.pathname),
  });

  router.start();
}

boot();
