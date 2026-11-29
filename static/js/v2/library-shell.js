/**
 * Entrypoint ES Module da Fundação do Shell da Biblioteca 2.0 (`static/library-v2.html`).
 * Consome exclusivamente dados reais da API existente, com roteamento History API,
 * cancelamento via AbortController e adaptadores temporários para o legado funcional.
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

function handleBookAction(action, book, navigate) {
  if (action === "details") {
    navigate(`/book/${encodeURIComponent(book.id)}`);
  } else if (action === "read") {
    window.location.assign(`/reader/${encodeURIComponent(book.id)}`);
  } else if (action === "download") {
    window.location.assign(`/api/books/${encodeURIComponent(book.id)}/download`);
  }
}

async function renderLibrariesView(main, ctx) {
  main.innerHTML = "";
  main.appendChild(createPageHeader({
    title: "Bibliotecas",
    subtitle: "Fontes cadastradas e acervo disponível na fundação da Biblioteca 2.0.",
    actions: [
      createButton({
        label: "Abrir visão clássica",
        variant: "secondary",
        onClick: () => openLegacySurface("home"),
      }),
    ],
  }));
  const loading = createLoadingState("Carregando acervo...");
  main.appendChild(loading);

  try {
    const [booksData, shelvesData] = await Promise.all([
      apiFetch("/api/books?compact=1&limit=24", { signal: ctx.signal }),
      apiFetch("/api/discovery/shelves?compact=1", { signal: ctx.signal }).catch(() => ({ shelves: [] })),
    ]);
    if (ctx.signal.aborted) return;
    loading.remove();

    const books = (booksData && booksData.books) || [];
    const shelves = (shelvesData && shelvesData.shelves) || [];

    if (shelves.length > 0) {
      const libSection = document.createElement("section");
      libSection.className = "v2-section";
      libSection.appendChild(createSectionHeader({ title: "Recortes disponíveis" }));
      const libGrid = document.createElement("div");
      libGrid.className = "v2-library-grid";
      for (const sh of shelves.slice(0, 4)) {
        const firstBook = Array.isArray(sh.books) && sh.books[0];
        libGrid.appendChild(createLibraryCard({
          title: sh.title || "Acervo",
          subtitle: `${sh.total_count || (sh.books ? sh.books.length : 0)} obras`,
          href: `/library/${encodeURIComponent(sh.id || "all")}`,
          coverUrl: firstBook ? `/api/books/${encodeURIComponent(firstBook.id)}/cover?variant=card` : "",
        }));
      }
      libSection.appendChild(libGrid);
      main.appendChild(libSection);
    }

    const booksSection = document.createElement("section");
    booksSection.className = "v2-section";
    booksSection.appendChild(createSectionHeader({ title: "Acervo recente", actionLabel: "Buscar", actionHref: "/search" }));

    if (books.length === 0) {
      booksSection.appendChild(createEmptyState({
        title: "Nenhum livro encontrado",
        description: "Adicione fontes ou execute o scanner na administração.",
      }));
    } else {
      const grid = document.createElement("div");
      grid.className = "v2-book-grid";
      for (const book of books) {
        grid.appendChild(createBookCard({
          book,
          onMenuAction: (act, b) => handleBookAction(act, b, ctx.navigate),
        }));
      }
      booksSection.appendChild(grid);
    }
    main.appendChild(booksSection);
  } catch (err) {
    if (ctx.signal.aborted) return;
    loading.remove();
    main.appendChild(createErrorState({
      description: err.message,
      onRetry: () => renderLibrariesView(main, ctx),
    }));
  }
}

async function renderBookTransitionView(main, ctx) {
  const bookId = ctx.params.id;
  main.innerHTML = "";
  const loading = createLoadingState("Carregando obra...");
  main.appendChild(loading);
  try {
    const book = await apiFetch(`/api/books/${encodeURIComponent(bookId)}`, { signal: ctx.signal });
    if (ctx.signal.aborted) return;
    loading.remove();
    main.appendChild(createPageHeader({
      title: book.title || "Obra",
      subtitle: book.author || "",
      actions: [
        createButton({
          label: "Ler agora",
          variant: "primary",
          onClick: () => window.location.assign(`/reader/${encodeURIComponent(book.id)}`),
        }),
        createButton({
          label: "Baixar original",
          variant: "secondary",
          onClick: () => window.location.assign(`/api/books/${encodeURIComponent(book.id)}/download`),
        }),
      ],
    }));
    const panel = document.createElement("div");
    panel.className = "v2-panel v2-stack";
    if (book.description) {
      const p = document.createElement("p");
      p.className = "v2-editorial-copy";
      p.textContent = book.description;
      panel.appendChild(p);
    }
    const note = document.createElement("p");
    note.className = "v2-page-subtitle";
    note.textContent = "Rota bibliográfica preparada na fundação (Fase 13.2). Edições, anotações e metadados completos serão consolidados na Fase 13.6.";
    panel.appendChild(note);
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
  main.appendChild(createPageHeader({ title: "Busca", subtitle: "Pesquisa rápida no acervo." }));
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
      const data = await apiFetch(`/api/books?compact=1&search=${encodeURIComponent(initialQ)}`, { signal: ctx.signal });
      if (ctx.signal.aborted) return () => abort.abort();
      resultsBox.innerHTML = "";
      const books = (data && data.books) || [];
      if (books.length === 0) {
        resultsBox.appendChild(createEmptyState({ title: "Nenhum resultado encontrado" }));
      } else {
        const grid = document.createElement("div");
        grid.className = "v2-book-grid";
        for (const book of books) {
          grid.appendChild(createBookCard({ book, onMenuAction: (act, b) => handleBookAction(act, b, ctx.navigate) }));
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
      { path: "/book/:id", handler: (ctx) => renderBookTransitionView(layout.main, ctx) },
      { path: "/author/:id", handler: (ctx) => renderLibrariesView(layout.main, ctx) },
      { path: "/series/:id", handler: (ctx) => renderLibrariesView(layout.main, ctx) },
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
