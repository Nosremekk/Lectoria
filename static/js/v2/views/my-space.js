/**
 * Views de Meu Espaço (`/me`, `/me/favorites`, `/me/want-to-read`,
 * `/me/collections`, `/me/notebook`, `/me/community`, `/settings`) — Fase 13.7.
 * Consolida leitura pessoal, coleções, caderno, avaliações, comunidade
 * (antiga "Nossa Biblioteca") e preferências no Design System da Biblioteca 2.0.
 */
import { apiFetch } from "../core/http.js";
import {
  createBookCard,
  createButton,
  createEmptyState,
  createErrorState,
  createLoadingState,
  createProgressBar,
  createSectionHeader,
  showToast,
} from "../components/ui.js";

const SUBNAV_ITEMS = [
  { path: "/me", label: "Visão geral" },
  { path: "/me/favorites", label: "Favoritos" },
  { path: "/me/want-to-read", label: "Quero ler" },
  { path: "/me/collections", label: "Coleções" },
  { path: "/me/notebook", label: "Caderno" },
  { path: "/me/community", label: "Comunidade" },
  { path: "/me/atlas", label: "Atlas" },
  { path: "/me/clubs", label: "Clubes" },
];

export function createMeSubnav(activePath, navigate) {
  const nav = document.createElement("nav");
  nav.className = "v2-me-subnav";
  nav.setAttribute("aria-label", "Seções de Meu Espaço");
  for (const item of SUBNAV_ITEMS) {
    const isActive =
      activePath === item.path ||
      (item.path !== "/me" && activePath.startsWith(item.path + "/"));
    const btn = createButton({
      label: item.label,
      variant: isActive ? "primary" : "secondary",
      size: "sm",
      onClick: () => navigate(item.path),
    });
    if (isActive) btn.setAttribute("aria-current", "page");
    nav.appendChild(btn);
  }
  return nav;
}

function toCardBook(item) {
  return {
    id: item.book_id,
    title: item.title,
    author: item.author || "",
    format: item.format || "pdf",
    progress_percent: item.progress_percent || 0,
    is_completed: Boolean(item.is_completed),
    cover_url: item.cover_url || `/api/books/${encodeURIComponent(item.book_id)}/cover?variant=card`,
  };
}

function formatDateBr(raw) {
  if (!raw) return "";
  try {
    const d = new Date(raw);
    if (Number.isNaN(d.getTime())) return String(raw).slice(0, 10);
    return d.toLocaleDateString("pt-BR", { day: "2-digit", month: "short", year: "numeric" });
  } catch {
    return String(raw).slice(0, 10);
  }
}

function renderBookGrid(items, ctx, emptyCfg) {
  if (!items || items.length === 0) {
    return createEmptyState(emptyCfg);
  }
  const grid = document.createElement("div");
  grid.className = "v2-book-grid";
  for (const item of items) {
    const card = createBookCard({
      book: toCardBook(item),
      onOpen: (b) => ctx.navigate(`/book/${encodeURIComponent(b.id)}`),
      onRead: (b) => window.location.assign(`/reader/${encodeURIComponent(b.id)}`),
    });
    grid.appendChild(card);
  }
  return grid;
}

// =========================================================================
// 1. Visão Geral de Meu Espaço (`/me`)
// =========================================================================
export async function renderMySpaceOverview(main, ctx, user) {
  main.innerHTML = "";
  main.appendChild(createMeSubnav("/me", ctx.navigate));
  main.appendChild(createLoadingState("Carregando seu espaço de leitura..."));

  let data;
  try {
    data = await apiFetch("/api/v2/me/overview");
  } catch (err) {
    main.innerHTML = "";
    main.appendChild(createMeSubnav("/me", ctx.navigate));
    main.appendChild(
      createErrorState({
        title: "Não foi possível carregar Meu espaço",
        description: err.message || "Erro ao consultar dados pessoais.",
        onRetry: () => renderMySpaceOverview(main, ctx, user),
      })
    );
    return;
  }

  main.innerHTML = "";
  main.appendChild(createMeSubnav("/me", ctx.navigate));

  const header = createSectionHeader({
    title: `Meu espaço${user && user.display_name ? ` — ${user.display_name}` : ""}`,
    subtitle: "Estatísticas pessoais, leituras em andamento, histórico, avaliações e acesso ao Caderno, Atlas e Clubes.",
  });
  main.appendChild(header);

  const st = data.stats || {};
  const statsGrid = document.createElement("section");
  statsGrid.className = "v2-me-stats-grid";
  statsGrid.setAttribute("aria-label", "Estatísticas pessoais de leitura");

  const statDefs = [
    { value: st.books_in_progress ?? 0, label: "Em andamento", to: null },
    { value: st.books_completed ?? 0, label: "Concluídos", to: null },
    { value: st.total_pages_read ?? 0, label: "Páginas registradas", to: null },
    { value: st.favorites_count ?? 0, label: "Favoritos", to: "/me/favorites" },
    { value: st.want_to_read_count ?? 0, label: "Quero ler", to: "/me/want-to-read" },
    { value: st.collections_count ?? 0, label: "Coleções", to: "/me/collections" },
    { value: (st.highlights_count ?? 0) + (st.notes_count ?? 0), label: "Destaques e notas", to: "/me/notebook" },
    { value: (st.atlas_concepts_count ?? 0) + (st.atlas_reflections_count ?? 0), label: "Itens no Atlas", to: "/me/atlas" },
    { value: st.clubs_count ?? 0, label: "Clubes ativos", to: "/me/clubs" },
  ];

  for (const s of statDefs) {
    const card = document.createElement(s.to ? "button" : "div");
    if (s.to) card.type = "button";
    card.className = `v2-stat-card${s.to ? " is-clickable" : ""}`;
    const val = document.createElement("span");
    val.className = "v2-stat-value";
    val.textContent = String(s.value);
    const lbl = document.createElement("span");
    lbl.className = "v2-stat-label";
    lbl.textContent = s.label;
    card.append(val, lbl);
    if (s.to) card.addEventListener("click", () => ctx.navigate(s.to));
    statsGrid.appendChild(card);
  }
  main.appendChild(statsGrid);

  // Em andamento (compacto, focado no progresso real do leitor)
  const progSec = document.createElement("section");
  progSec.className = "v2-section";
  progSec.appendChild(
    createSectionHeader({
      title: "Leituras em andamento",
      subtitle: `${(data.in_progress || []).length} ${(data.in_progress || []).length === 1 ? "obra" : "obras"} com progresso registrado`,
    })
  );
  if ((data.in_progress || []).length === 0) {
    progSec.appendChild(
      createEmptyState({
        title: "Nenhuma leitura em andamento",
        description: "Abra qualquer livro do acervo para começar a acompanhar seu progresso aqui.",
        action: createButton({ label: "Explorar bibliotecas", variant: "primary", onClick: () => ctx.navigate("/libraries") }),
      })
    );
  } else {
    const list = document.createElement("div");
    list.className = "v2-editorial-grid";
    for (const item of data.in_progress.slice(0, 6)) {
      const card = document.createElement("article");
      card.className = "v2-editorial-card";
      const head = document.createElement("div");
      head.className = "v2-editorial-card-head";
      const title = document.createElement("h3");
      title.className = "v2-editorial-card-title";
      title.textContent = item.title;
      head.appendChild(title);
      card.appendChild(head);

      const meta = document.createElement("div");
      meta.className = "v2-editorial-card-meta";
      const parts = [];
      if (item.author) parts.push(item.author);
      if (item.current_page > 0 && item.page_count > 0) {
        parts.push(`Página ${item.current_page} de ${item.page_count} (${Math.round(item.progress_percent)}%)`);
      } else {
        parts.push(`${Math.round(item.progress_percent)}%`);
      }
      meta.textContent = parts.join(" · ");
      card.appendChild(meta);
      card.appendChild(createProgressBar(item.progress_percent));

      const acts = document.createElement("div");
      acts.className = "v2-form-row";
      acts.appendChild(
        createButton({
          label: "Continuar",
          variant: "primary",
          size: "sm",
          onClick: () => window.location.assign(`/reader/${encodeURIComponent(item.book_id)}`),
        })
      );
      acts.appendChild(
        createButton({
          label: "Ficha da obra",
          variant: "secondary",
          size: "sm",
          onClick: () => ctx.navigate(`/book/${encodeURIComponent(item.book_id)}`),
        })
      );
      card.appendChild(acts);
      list.appendChild(card);
    }
    progSec.appendChild(list);
  }
  main.appendChild(progSec);

  // Avaliações pessoais + Histórico recente
  const revSec = document.createElement("section");
  revSec.className = "v2-section";
  revSec.appendChild(
    createSectionHeader({
      title: "Minhas avaliações e resenhas",
      subtitle: `${(data.reviews || []).length} ${(data.reviews || []).length === 1 ? "registro" : "registros"}`,
    })
  );
  if ((data.reviews || []).length === 0) {
    revSec.appendChild(
      createEmptyState({
        title: "Sem avaliações registradas",
        description: "Avalie ou resenhe obras para manter seu histórico crítico pessoal.",
      })
    );
  } else {
    const rgrid = document.createElement("div");
    rgrid.className = "v2-editorial-grid";
    for (const r of data.reviews.slice(0, 6)) {
      const card = document.createElement("article");
      card.className = "v2-editorial-card";
      const title = document.createElement("h3");
      title.className = "v2-editorial-card-title";
      title.textContent = r.title;
      const meta = document.createElement("div");
      meta.className = "v2-editorial-card-meta";
      meta.textContent = [
        r.rating ? `Nota: ${r.rating}/5` : null,
        r.updated_at ? formatDateBr(r.updated_at) : null,
      ].filter(Boolean).join(" · ");
      card.append(title, meta);
      if (r.review_text) {
        const p = document.createElement("p");
        p.className = "v2-editorial-copy";
        p.style.margin = "0";
        p.textContent = r.review_text;
        card.appendChild(p);
      }
      card.appendChild(
        createButton({
          label: "Abrir obra",
          variant: "secondary",
          size: "sm",
          onClick: () => ctx.navigate(`/book/${encodeURIComponent(r.book_id)}`),
        })
      );
      rgrid.appendChild(card);
    }
    revSec.appendChild(rgrid);
  }
  main.appendChild(revSec);

  // Histórico recente de leitura
  const histSec = document.createElement("section");
  histSec.className = "v2-section";
  histSec.appendChild(
    createSectionHeader({
      title: "Histórico recente de leitura",
      subtitle: `${(data.history || []).length} ${(data.history || []).length === 1 ? "obra acessada" : "obras acessadas"}`,
    })
  );
  if ((data.history || []).length === 0) {
    histSec.appendChild(
      createEmptyState({
        title: "Histórico vazio",
        description: "Obras lidas ou concluídas aparecerão aqui em ordem cronológica.",
      })
    );
  } else {
    const ul = document.createElement("div");
    ul.className = "v2-work-sections";
    for (const h of data.history.slice(0, 12)) {
      const row = document.createElement("div");
      row.className = "v2-file-row";
      const left = document.createElement("div");
      const strong = document.createElement("strong");
      strong.textContent = h.title;
      const sub = document.createElement("div");
      sub.className = "v2-editorial-card-meta";
      sub.textContent = [
        h.author || null,
        h.is_completed ? "Concluído" : `${Math.round(h.progress_percent)}%`,
        h.last_read_at ? formatDateBr(h.last_read_at) : null,
      ].filter(Boolean).join(" · ");
      left.append(strong, sub);

      const right = document.createElement("div");
      right.className = "v2-form-row";
      right.appendChild(
        createButton({
          label: "Obra",
          variant: "secondary",
          size: "sm",
          onClick: () => ctx.navigate(`/book/${encodeURIComponent(h.book_id)}`),
        })
      );
      right.appendChild(
        createButton({
          label: "Ler",
          variant: "primary",
          size: "sm",
          onClick: () => window.location.assign(`/reader/${encodeURIComponent(h.book_id)}`),
        })
      );
      row.append(left, right);
      ul.appendChild(row);
    }
    histSec.appendChild(ul);
  }
  main.appendChild(histSec);
}

// =========================================================================
// 2. Favoritos (`/me/favorites`) e Quero Ler (`/me/want-to-read`)
// =========================================================================
export async function renderPersonalListView(main, ctx, listKind) {
  const isFav = listKind === "favorites";
  const path = isFav ? "/me/favorites" : "/me/want-to-read";
  const title = isFav ? "Favoritos" : "Quero ler";
  const subtitle = isFav
    ? "Obras marcadas por você como favoritas."
    : "Sua fila pessoal de próximas leituras.";

  main.innerHTML = "";
  main.appendChild(createMeSubnav(path, ctx.navigate));
  main.appendChild(createLoadingState(`Carregando ${title.toLowerCase()}...`));

  let data;
  try {
    data = await apiFetch("/api/v2/me/overview");
  } catch (err) {
    main.innerHTML = "";
    main.appendChild(createMeSubnav(path, ctx.navigate));
    main.appendChild(
      createErrorState({
        title: `Erro ao carregar ${title}`,
        description: err.message,
        onRetry: () => renderPersonalListView(main, ctx, listKind),
      })
    );
    return;
  }

  const items = isFav ? (data.favorites || []) : (data.want_to_read || []);
  main.innerHTML = "";
  main.appendChild(createMeSubnav(path, ctx.navigate));
  main.appendChild(createSectionHeader({ title, subtitle: `${items.length} ${items.length === 1 ? "obra" : "obras"}` }));
  main.appendChild(
    renderBookGrid(items, ctx, {
      title: isFav ? "Nenhum favorito ainda" : "Lista Quero ler vazia",
      description: isFav
        ? "Marque obras como favoritas na página da obra para encontrá-las rapidamente aqui."
        : "Adicione obras à fila Quero ler na página da obra.",
      action: createButton({ label: "Explorar acervo", variant: "primary", onClick: () => ctx.navigate("/libraries") }),
    })
  );
}

// =========================================================================
// 3. Coleções Pessoais (`/me/collections`)
// =========================================================================
export async function renderCollectionsView(main, ctx) {
  let selectedColId = null;

  async function paint() {
    main.innerHTML = "";
    main.appendChild(createMeSubnav("/me/collections", ctx.navigate));
    main.appendChild(createLoadingState("Carregando coleções pessoais..."));

    let colsRes;
    try {
      colsRes = await apiFetch("/api/collections");
    } catch (err) {
      main.innerHTML = "";
      main.appendChild(createMeSubnav("/me/collections", ctx.navigate));
      main.appendChild(createErrorState({ title: "Erro ao carregar coleções", description: err.message, onRetry: paint }));
      return;
    }

    const collections = colsRes.collections || [];
    main.innerHTML = "";
    main.appendChild(createMeSubnav("/me/collections", ctx.navigate));
    main.appendChild(
      createSectionHeader({
        title: "Coleções pessoais",
        subtitle: "Agrupe obras por tema, curso ou projeto de pesquisa sem alterar os arquivos originais.",
      })
    );

    // Formulário de criação
    const form = document.createElement("form");
    form.className = "v2-form-card";
    const row = document.createElement("div");
    row.className = "v2-form-row";

    const fName = document.createElement("div");
    fName.className = "v2-field";
    const lName = document.createElement("label");
    lName.htmlFor = "v2-col-name";
    lName.textContent = "Nova coleção";
    const iName = document.createElement("input");
    iName.id = "v2-col-name";
    iName.className = "v2-input";
    iName.placeholder = "Ex.: Filosofia Antiga, Dissertação...";
    iName.required = true;
    fName.append(lName, iName);

    const fDesc = document.createElement("div");
    fDesc.className = "v2-field";
    const lDesc = document.createElement("label");
    lDesc.htmlFor = "v2-col-desc";
    lDesc.textContent = "Descrição (opcional)";
    const iDesc = document.createElement("input");
    iDesc.id = "v2-col-desc";
    iDesc.className = "v2-input";
    iDesc.placeholder = "Breve contexto da coleção";
    fDesc.append(lDesc, iDesc);

    const submitBtn = createButton({ label: "Criar coleção", variant: "primary", type: "submit" });
    row.append(fName, fDesc, submitBtn);
    form.appendChild(row);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const name = iName.value.trim();
      if (!name) return;
      try {
        await apiFetch("/api/collections", {
          method: "POST",
          body: { name, description: iDesc.value.trim() },
        });
        showToast(`Coleção "${name}" criada`);
        paint();
      } catch (err) {
        showToast(err.message || "Falha ao criar coleção");
      }
    });
    main.appendChild(form);

    if (collections.length === 0) {
      main.appendChild(
        createEmptyState({
          title: "Nenhuma coleção criada",
          description: "Crie sua primeira coleção acima ou adicione livros diretamente pela página da obra.",
        })
      );
      return;
    }

    const grid = document.createElement("div");
    grid.className = "v2-editorial-grid";
    for (const col of collections) {
      const card = document.createElement("article");
      card.className = "v2-editorial-card";
      const head = document.createElement("div");
      head.className = "v2-editorial-card-head";
      const t = document.createElement("h3");
      t.className = "v2-editorial-card-title";
      t.textContent = col.name;
      const badge = document.createElement("span");
      badge.className = "v2-badge-soft";
      badge.textContent = `${col.book_count ?? 0} ${(col.book_count ?? 0) === 1 ? "livro" : "livros"}`;
      head.append(t, badge);
      card.appendChild(head);

      if (col.description) {
        const desc = document.createElement("p");
        desc.className = "v2-editorial-copy";
        desc.style.margin = "0";
        desc.textContent = col.description;
        card.appendChild(desc);
      }

      const acts = document.createElement("div");
      acts.className = "v2-form-row";
      acts.appendChild(
        createButton({
          label: selectedColId === col.id ? "Ocultar livros" : "Ver livros",
          variant: selectedColId === col.id ? "primary" : "secondary",
          size: "sm",
          onClick: () => {
            selectedColId = selectedColId === col.id ? null : col.id;
            paint();
          },
        })
      );
      acts.appendChild(
        createButton({
          label: "Excluir",
          variant: "secondary",
          size: "sm",
          onClick: async () => {
            try {
              await apiFetch(`/api/collections/${encodeURIComponent(col.id)}`, { method: "DELETE" });
              if (selectedColId === col.id) selectedColId = null;
              showToast(`Coleção "${col.name}" excluída`);
              paint();
            } catch (err) {
              showToast(err.message || "Falha ao excluir coleção");
            }
          },
        })
      );
      card.appendChild(acts);
      grid.appendChild(card);
    }
    main.appendChild(grid);

    if (selectedColId !== null) {
      const detailWrap = document.createElement("section");
      detailWrap.className = "v2-section";
      detailWrap.appendChild(createLoadingState("Carregando livros da coleção..."));
      main.appendChild(detailWrap);
      try {
        const det = await apiFetch(`/api/collections/${encodeURIComponent(selectedColId)}`);
        const books = det.books || [];
        detailWrap.innerHTML = "";
        detailWrap.appendChild(
          createSectionHeader({
            title: `Livros em "${det.name || "Coleção"}"`,
            subtitle: `${books.length} ${books.length === 1 ? "obra" : "obras"}`,
          })
        );
        if (books.length === 0) {
          detailWrap.appendChild(
            createEmptyState({
              title: "Coleção vazia",
              description: "Abra a página de qualquer obra e clique em Coleções para vinculá-la aqui.",
            })
          );
        } else {
          const list = document.createElement("div");
          list.className = "v2-work-sections";
          for (const b of books) {
            const row = document.createElement("div");
            row.className = "v2-file-row";
            const info = document.createElement("div");
            const st = document.createElement("strong");
            st.textContent = b.title;
            const meta = document.createElement("div");
            meta.className = "v2-editorial-card-meta";
            meta.textContent = [b.author || null, (b.format || "pdf").toUpperCase()].filter(Boolean).join(" · ");
            info.append(st, meta);

            const btns = document.createElement("div");
            btns.className = "v2-form-row";
            btns.appendChild(
              createButton({
                label: "Abrir obra",
                variant: "secondary",
                size: "sm",
                onClick: () => ctx.navigate(`/book/${encodeURIComponent(b.id)}`),
              })
            );
            btns.appendChild(
              createButton({
                label: "Remover",
                variant: "secondary",
                size: "sm",
                onClick: async () => {
                  try {
                    await apiFetch(`/api/collections/${encodeURIComponent(selectedColId)}/books/${encodeURIComponent(b.id)}`, {
                      method: "DELETE",
                    });
                    showToast("Livro removido da coleção");
                    paint();
                  } catch (err) {
                    showToast(err.message || "Falha ao remover livro");
                  }
                },
              })
            );
            row.append(info, btns);
            list.appendChild(row);
          }
          detailWrap.appendChild(list);
        }
      } catch (err) {
        detailWrap.innerHTML = "";
        detailWrap.appendChild(createErrorState({ title: "Erro ao abrir coleção", description: err.message }));
      }
    }
  }

  await paint();
}

// =========================================================================
// 4. Caderno Pessoal de Destaques e Notas (`/me/notebook`)
// =========================================================================
export async function renderNotebookView(main, ctx) {
  main.innerHTML = "";
  main.appendChild(createMeSubnav("/me/notebook", ctx.navigate));
  main.appendChild(createLoadingState("Carregando seu caderno de estudos..."));

  let data;
  try {
    data = await apiFetch("/api/v2/me/overview");
  } catch (err) {
    main.innerHTML = "";
    main.appendChild(createMeSubnav("/me/notebook", ctx.navigate));
    main.appendChild(createErrorState({ title: "Erro ao carregar Caderno", description: err.message, onRetry: () => renderNotebookView(main, ctx) }));
    return;
  }

  const allItems = data.notebook || [];
  let kindFilter = "all";
  let query = "";

  function draw() {
    main.innerHTML = "";
    main.appendChild(createMeSubnav("/me/notebook", ctx.navigate));
    main.appendChild(
      createSectionHeader({
        title: "Caderno de estudos",
        subtitle: "Seus destaques e notas privadas em todas as obras (estritamente pessoais).",
      })
    );

    const bar = document.createElement("div");
    bar.className = "v2-form-row";
    bar.style.marginBottom = "1rem";

    for (const opt of [
      { k: "all", lbl: `Tudo (${allItems.length})` },
      { k: "highlight", lbl: `Destaques (${allItems.filter((x) => x.kind === "highlight").length})` },
      { k: "note", lbl: `Notas (${allItems.filter((x) => x.kind === "note").length})` },
    ]) {
      bar.appendChild(
        createButton({
          label: opt.lbl,
          variant: kindFilter === opt.k ? "primary" : "secondary",
          size: "sm",
          onClick: () => {
            kindFilter = opt.k;
            draw();
          },
        })
      );
    }

    const search = document.createElement("input");
    search.className = "v2-input";
    search.style.maxWidth = "280px";
    search.placeholder = "Filtrar por texto ou obra...";
    search.value = query;
    search.addEventListener("input", () => {
      query = search.value;
      drawList();
    });
    bar.appendChild(search);
    main.appendChild(bar);

    const listHost = document.createElement("div");
    main.appendChild(listHost);

    function drawList() {
      listHost.innerHTML = "";
      const q = query.trim().toLowerCase();
      const filtered = allItems.filter((it) => {
        if (kindFilter !== "all" && it.kind !== kindFilter) return false;
        if (!q) return true;
        return (
          String(it.text || "").toLowerCase().includes(q) ||
          String(it.book_title || "").toLowerCase().includes(q)
        );
      });

      if (filtered.length === 0) {
        listHost.appendChild(
          createEmptyState({
            title: "Nenhuma anotação encontrada",
            description: allItems.length === 0
              ? "Faça destaques ou notas durante a leitura para vê-los reunidos aqui."
              : "Nenhum item corresponde ao filtro atual.",
          })
        );
        return;
      }

      const grid = document.createElement("div");
      grid.className = "v2-editorial-grid";
      for (const it of filtered) {
        const card = document.createElement("article");
        card.className = "v2-editorial-card";

        const head = document.createElement("div");
        head.className = "v2-editorial-card-head";
        const title = document.createElement("h3");
        title.className = "v2-editorial-card-title";
        title.textContent = it.book_title || "Obra";
        const badge = document.createElement("span");
        badge.className = "v2-badge-soft";
        badge.textContent = it.kind === "highlight" ? "Destaque" : "Nota";
        head.append(title, badge);

        const meta = document.createElement("div");
        meta.className = "v2-editorial-card-meta";
        meta.textContent = [
          it.page ? `Página ${it.page}` : null,
          it.visibility === "public" ? "Compartilhado" : "Privado",
          formatDateBr(it.created_at),
        ].filter(Boolean).join(" · ");

        const fullText = String(it.text || "");
        const quote = document.createElement("blockquote");
        quote.className = "v2-notebook-quote";
        quote.textContent = fullText;

        let expandBtn = null;
        if (fullText.length > 260) {
          quote.classList.add("is-clamped");
          expandBtn = createButton({
            label: "Expandir nota",
            variant: "ghost",
            size: "sm",
            onClick: () => {
              const expanded = !quote.classList.contains("is-clamped");
              quote.classList.toggle("is-clamped", expanded);
              expandBtn.textContent = expanded ? "Expandir nota" : "Recolher nota";
            },
          });
        }

        const acts = document.createElement("div");
        acts.className = "v2-form-row";
        if (expandBtn) acts.appendChild(expandBtn);
        acts.appendChild(
          createButton({
            label: "Abrir na página",
            variant: "primary",
            size: "sm",
            onClick: () => {
              const hash = it.page ? `#page=${encodeURIComponent(it.page)}` : "";
              window.location.assign(`/reader/${encodeURIComponent(it.book_id)}${hash}`);
            },
          })
        );
        acts.appendChild(
          createButton({
            label: "Ficha da obra",
            variant: "secondary",
            size: "sm",
            onClick: () => ctx.navigate(`/book/${encodeURIComponent(it.book_id)}`),
          })
        );

        card.append(head, meta, quote, acts);
        grid.appendChild(card);
      }
      listHost.appendChild(grid);
    }

    drawList();
  }

  draw();
}

// =========================================================================
// 5. Comunidade — Consolidação da antiga "Nossa Biblioteca" (`/me/community`)
// =========================================================================
export async function renderCommunityView(main, ctx) {
  let tab = "feed";

  async function paint() {
    main.innerHTML = "";
    main.appendChild(createMeSubnav("/me/community", ctx.navigate));
    main.appendChild(createLoadingState("Carregando comunidade..."));

    let feedRes, recRes, sharedRes, booksRes;
    try {
      [feedRes, recRes, sharedRes, booksRes] = await Promise.all([
        apiFetch("/api/social/feed?limit=30"),
        apiFetch("/api/social/recommendations?limit=30"),
        apiFetch("/api/social/annotations?limit=30"),
        apiFetch("/api/books?compact=1"),
      ]);
    } catch (err) {
      main.innerHTML = "";
      main.appendChild(createMeSubnav("/me/community", ctx.navigate));
      main.appendChild(createErrorState({ title: "Erro ao carregar Comunidade", description: err.message, onRetry: paint }));
      return;
    }

    const feedReviews = feedRes.recent_reviews || [];
    const feedReading = feedRes.currently_reading || [];
    const feedCompleted = feedRes.recently_completed || [];
    const feed = [
      ...feedReviews.map((r) => ({ ...r, event_type: "Avaliação" })),
      ...feedCompleted.map((c) => ({ ...c, event_type: "Leitura concluída" })),
      ...feedReading.map((c) => ({ ...c, event_type: "Lendo agora" })),
    ];
    const recs = [
      ...(feedRes.recommendations || []),
      ...(recRes.received || []),
      ...(recRes.sent || []),
    ].filter((r, idx, arr) => arr.findIndex((x) => x.id === r.id) === idx);
    const shared = sharedRes.annotations || sharedRes.items || feedRes.shared_annotations || [];
    const books = (booksRes && booksRes.books) || [];

    main.innerHTML = "";
    main.appendChild(createMeSubnav("/me/community", ctx.navigate));
    main.appendChild(
      createSectionHeader({
        title: "Comunidade",
        subtitle: "Avaliações, recomendações e citações compartilhadas da biblioteca (antiga Nossa Biblioteca).",
      })
    );

    const tabs = document.createElement("div");
    tabs.className = "v2-form-row";
    tabs.style.marginBottom = "1.25rem";
    for (const t of [
      { id: "feed", label: `Atividade (${feed.length})` },
      { id: "recommendations", label: `Recomendações (${recs.length})` },
      { id: "shared", label: `Citações compartilhadas (${shared.length})` },
    ]) {
      tabs.appendChild(
        createButton({
          label: t.label,
          variant: tab === t.id ? "primary" : "secondary",
          size: "sm",
          onClick: () => {
            tab = t.id;
            paint();
          },
        })
      );
    }
    main.appendChild(tabs);

    if (tab === "feed") {
      if (feed.length === 0) {
        main.appendChild(
          createEmptyState({
            title: "Nenhuma atividade comunitária recente",
            description: "Avaliações públicas, recomendações e anotações compartilhadas aparecerão aqui.",
          })
        );
        return;
      }
      const grid = document.createElement("div");
      grid.className = "v2-editorial-grid";
      for (const ev of feed) {
        const card = document.createElement("article");
        card.className = "v2-editorial-card";
        const title = document.createElement("h3");
        title.className = "v2-editorial-card-title";
        title.textContent = ev.book_title || ev.title || "Atividade";
        const meta = document.createElement("div");
        meta.className = "v2-editorial-card-meta";
        meta.textContent = [
          ev.user_display_name || ev.username || "Leitor",
          ev.event_type || ev.type || null,
          ev.rating ? `Nota ${ev.rating}/5` : null,
          formatDateBr(ev.created_at || ev.updated_at),
        ].filter(Boolean).join(" · ");
        card.append(title, meta);
        const bodyTxt = ev.content || ev.review_text || ev.message || ev.quote_text || "";
        if (bodyTxt) {
          const p = document.createElement("p");
          p.className = "v2-editorial-copy";
          p.style.margin = "0";
          p.textContent = bodyTxt;
          card.appendChild(p);
        }
        if (ev.book_id) {
          card.appendChild(
            createButton({
              label: "Abrir obra",
              variant: "secondary",
              size: "sm",
              onClick: () => ctx.navigate(`/book/${encodeURIComponent(ev.book_id)}`),
            })
          );
        }
        grid.appendChild(card);
      }
      main.appendChild(grid);
    } else if (tab === "recommendations") {
      // Formulário para nova recomendação
      if (books.length > 0) {
        const form = document.createElement("form");
        form.className = "v2-form-card";
        const row = document.createElement("div");
        row.className = "v2-form-row";

        const fBook = document.createElement("div");
        fBook.className = "v2-field";
        const lBook = document.createElement("label");
        lBook.htmlFor = "v2-rec-book";
        lBook.textContent = "Recomendar obra";
        const sBook = document.createElement("select");
        sBook.id = "v2-rec-book";
        sBook.className = "v2-select";
        for (const b of books.slice(0, 200)) {
          const o = document.createElement("option");
          o.value = b.id;
          o.textContent = b.title;
          sBook.appendChild(o);
        }
        fBook.append(lBook, sBook);

        const fMsg = document.createElement("div");
        fMsg.className = "v2-field";
        const lMsg = document.createElement("label");
        lMsg.htmlFor = "v2-rec-msg";
        lMsg.textContent = "Por que recomenda esta leitura?";
        const iMsg = document.createElement("input");
        iMsg.id = "v2-rec-msg";
        iMsg.className = "v2-input";
        iMsg.placeholder = "Comentário breve para os outros leitores";
        iMsg.required = true;
        fMsg.append(lMsg, iMsg);

        row.append(fBook, fMsg, createButton({ label: "Recomendar", variant: "primary", type: "submit" }));
        form.appendChild(row);
        form.addEventListener("submit", async (e) => {
          e.preventDefault();
          try {
            await apiFetch("/api/social/recommendations", {
              method: "POST",
              body: { book_id: sBook.value, message: iMsg.value.trim() },
            });
            showToast("Recomendação publicada");
            paint();
          } catch (err) {
            showToast(err.message || "Falha ao recomendar");
          }
        });
        main.appendChild(form);
      }

      if (recs.length === 0) {
        main.appendChild(
          createEmptyState({
            title: "Nenhuma recomendação ainda",
            description: "Compartilhe uma indicação de leitura acima.",
          })
        );
      } else {
        const grid = document.createElement("div");
        grid.className = "v2-editorial-grid";
        for (const rec of recs) {
          const card = document.createElement("article");
          card.className = "v2-editorial-card";
          const t = document.createElement("h3");
          t.className = "v2-editorial-card-title";
          t.textContent = rec.book_title || "Obra recomendada";
          const m = document.createElement("div");
          m.className = "v2-editorial-card-meta";
          m.textContent = [
            `Por ${rec.sender_display_name || rec.from_display_name || rec.username || "Leitor"}`,
            formatDateBr(rec.created_at),
          ].filter(Boolean).join(" · ");
          const p = document.createElement("p");
          p.className = "v2-editorial-copy";
          p.style.margin = "0";
          p.textContent = rec.message || "";
          card.append(t, m, p);
          if (rec.book_id) {
            card.appendChild(
              createButton({
                label: "Abrir obra",
                variant: "secondary",
                size: "sm",
                onClick: () => ctx.navigate(`/book/${encodeURIComponent(rec.book_id)}`),
              })
            );
          }
          grid.appendChild(card);
        }
        main.appendChild(grid);
      }
    } else {
      if (shared.length === 0) {
        main.appendChild(
          createEmptyState({
            title: "Nenhuma citação compartilhada",
            description: "Citações e notas compartilhadas voluntariamente pelos leitores aparecerão aqui.",
          })
        );
      } else {
        const grid = document.createElement("div");
        grid.className = "v2-editorial-grid";
        for (const sh of shared) {
          const card = document.createElement("article");
          card.className = "v2-editorial-card";
          const t = document.createElement("h3");
          t.className = "v2-editorial-card-title";
          t.textContent = sh.book_title || "Citação";
          const m = document.createElement("div");
          m.className = "v2-editorial-card-meta";
          m.textContent = [
            sh.user_display_name || sh.username || "Leitor",
            sh.page ? `Pág. ${sh.page}` : null,
            formatDateBr(sh.created_at),
          ].filter(Boolean).join(" · ");
          const q = document.createElement("blockquote");
          q.className = "v2-notebook-quote";
          q.textContent = sh.quote_text || sh.selected_text || sh.note_text || sh.content || "";
          card.append(t, m, q);
          if (sh.note_text && sh.quote_text) {
            const p = document.createElement("p");
            p.className = "v2-editorial-copy";
            p.style.margin = "0";
            p.textContent = sh.note_text;
            card.appendChild(p);
          }
          if (sh.book_id) {
            card.appendChild(
              createButton({
                label: "Abrir obra",
                variant: "secondary",
                size: "sm",
                onClick: () => ctx.navigate(`/book/${encodeURIComponent(sh.book_id)}`),
              })
            );
          }
          grid.appendChild(card);
        }
        main.appendChild(grid);
      }
    }
  }

  await paint();
}

// =========================================================================
// 6. Configurações Pessoais e Privacidade (`/settings`)
// =========================================================================
export async function renderSettingsView(main, ctx) {
  main.innerHTML = "";
  main.appendChild(createLoadingState("Carregando configurações pessoais..."));

  let profile, privacy;
  try {
    [profile, privacy] = await Promise.all([
      apiFetch("/api/profile/me"),
      apiFetch("/api/profile/me/privacy"),
    ]);
  } catch (err) {
    main.innerHTML = "";
    main.appendChild(createErrorState({ title: "Erro ao carregar Configurações", description: err.message, onRetry: () => renderSettingsView(main, ctx) }));
    return;
  }

  main.innerHTML = "";
  main.appendChild(
    createSectionHeader({
      title: "Configurações",
      subtitle: "Perfil pessoal e controles de privacidade. Seu progresso e notas privadas nunca são expostos compulsoriamente.",
    })
  );

  // Perfil
  const pForm = document.createElement("form");
  pForm.className = "v2-form-card";
  const pTitle = document.createElement("h3");
  pTitle.className = "v2-editorial-card-title";
  pTitle.textContent = "Perfil";
  const fDisp = document.createElement("div");
  fDisp.className = "v2-field";
  const lDisp = document.createElement("label");
  lDisp.htmlFor = "v2-prof-name";
  lDisp.textContent = "Nome de exibição";
  const iDisp = document.createElement("input");
  iDisp.id = "v2-prof-name";
  iDisp.className = "v2-input";
  iDisp.value = profile.display_name || "";
  fDisp.append(lDisp, iDisp);

  const fBio = document.createElement("div");
  fBio.className = "v2-field";
  const lBio = document.createElement("label");
  lBio.htmlFor = "v2-prof-bio";
  lBio.textContent = "Sobre você (opcional)";
  const iBio = document.createElement("textarea");
  iBio.id = "v2-prof-bio";
  iBio.className = "v2-textarea";
  iBio.value = profile.bio || "";
  fBio.append(lBio, iBio);

  pForm.append(pTitle, fDisp, fBio, createButton({ label: "Salvar perfil", variant: "primary", type: "submit" }));
  pForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/profile/me", {
        method: "PUT",
        body: { display_name: iDisp.value.trim(), bio: iBio.value.trim() },
      });
      showToast("Perfil atualizado");
    } catch (err) {
      showToast(err.message || "Falha ao atualizar perfil");
    }
  });
  main.appendChild(pForm);

  // Privacidade
  const privForm = document.createElement("form");
  privForm.className = "v2-form-card";
  const prTitle = document.createElement("h3");
  prTitle.className = "v2-editorial-card-title";
  prTitle.textContent = "Privacidade";
  privForm.appendChild(prTitle);

  const checks = [
    { key: "show_reviews", label: "Permitir que minhas avaliações apareçam na Comunidade" },
    { key: "show_favorites", label: "Permitir que meus favoritos sejam visíveis na Comunidade" },
    { key: "allow_recommendations", label: "Receber recomendações de leitura de outros usuários" },
  ];
  const boxes = {};
  for (const ch of checks) {
    const lbl = document.createElement("label");
    lbl.className = "v2-collection-check";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = Boolean(privacy[ch.key]);
    boxes[ch.key] = cb;
    lbl.append(cb, document.createTextNode(ch.label));
    privForm.appendChild(lbl);
  }
  privForm.appendChild(createButton({ label: "Salvar privacidade", variant: "primary", type: "submit" }));
  privForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/profile/me/privacy", {
        method: "PUT",
        body: {
          show_reviews: boxes.show_reviews.checked,
          show_favorites: boxes.show_favorites.checked,
          allow_recommendations: boxes.allow_recommendations.checked,
        },
      });
      showToast("Preferências de privacidade salvas");
    } catch (err) {
      showToast(err.message || "Falha ao salvar privacidade");
    }
  });
  main.appendChild(privForm);

  // Sessão / Sair
  const sessCard = document.createElement("div");
  sessCard.className = "v2-form-card";
  const sTitle = document.createElement("h3");
  sTitle.className = "v2-editorial-card-title";
  sTitle.textContent = "Sessão";
  const sRow = document.createElement("div");
  sRow.className = "v2-form-row";
  sRow.appendChild(
    createButton({
      label: "Sair da conta",
      variant: "secondary",
      onClick: async () => {
        try {
          await apiFetch("/api/auth/logout", { method: "POST" });
          window.location.assign("/");
        } catch (err) {
          showToast(err.message || "Falha ao encerrar sessão");
        }
      },
    })
  );
  sessCard.append(sTitle, sRow);
  main.appendChild(sessCard);
}
