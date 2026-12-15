/**
 * View dedicada do Atlas (`/me/atlas`) — Fase 13.7.
 * Integra todas as capacidades maduras do Atlas ao Design System da Biblioteca 2.0:
 * Visão Geral, Conceitos (CRUD + detalhe + backlinks), Reflexões (CRUD + leitura segura),
 * Conexões semânticas, Pesquisa FTS5, Mapa SVG local interativo e Exportação portável.
 */
import { apiFetch } from "../core/http.js";
import {
  createButton,
  createEmptyState,
  createErrorState,
  createLoadingState,
  createSectionHeader,
  showToast,
} from "../components/ui.js";
import { createMeSubnav } from "./my-space.js";

const RELATION_LABELS = {
  relates_to: "Relaciona-se com",
  supports: "Apoia / fundamenta",
  contrasts_with: "Contrasta com",
  develops: "Desenvolve / aprofunda",
  cites: "Cita / referencia",
  applies_to: "Aplica-se a",
  explores: "Explora",
};

const TYPE_LABELS = {
  concept: "Conceito",
  reflection: "Reflexão",
  book: "Obra",
  highlight: "Destaque",
  note: "Nota",
  bookmark: "Marcador",
  club_quote: "Citação de clube",
  club_topic: "Tópico de clube",
};

function renderSafeMarkdownParagraphs(container, text) {
  const lines = String(text || "").split(/\n{2,}/).map((s) => s.trim()).filter(Boolean);
  if (lines.length === 0) {
    const p = document.createElement("p");
    p.className = "v2-editorial-card-meta";
    p.textContent = "Sem conteúdo textual registrado.";
    container.appendChild(p);
    return;
  }
  for (const block of lines) {
    const p = document.createElement("p");
    p.className = "v2-editorial-copy";
    p.style.margin = "0 0 0.65rem";
    p.textContent = block;
    container.appendChild(p);
  }
}

export async function renderAtlasView(main, ctx) {
  let activeTab = "overview";
  let selectedConceptId = null;
  let selectedReflectionId = null;
  let graphCenter = null; // { type, id }
  let searchQuery = "";

  async function paint() {
    main.innerHTML = "";
    const subnav = createMeSubnav("/me/atlas", ctx.navigate);
    subnav.classList.add("v2-atlas-subnav-desktop-only");
    main.appendChild(subnav);
    main.appendChild(
      createSectionHeader({
        title: "Atlas",
        subtitle: "Seu mapa pessoal de conceitos, reflexões, conexões semânticas e referências bibliográficas.",
      })
    );

    const tabs = document.createElement("div");
    tabs.className = "v2-tab-strip v2-atlas-tabs";
    tabs.setAttribute("role", "tablist");
    tabs.setAttribute("aria-label", "Seções do Atlas");
    const tabDefs = [
      { id: "overview", label: "Visão geral" },
      { id: "concepts", label: "Conceitos" },
      { id: "reflections", label: "Reflexões" },
      { id: "links", label: "Conexões" },
      { id: "search", label: "Pesquisa" },
      { id: "graph", label: "Mapa" },
      { id: "export", label: "Exportar" },
    ];
    for (const t of tabDefs) {
      tabs.appendChild(
        createButton({
          label: t.label,
          variant: activeTab === t.id ? "primary" : "secondary",
          size: "sm",
          onClick: () => {
            activeTab = t.id;
            paint();
          },
        })
      );
    }
    main.appendChild(tabs);

    const body = document.createElement("div");
    main.appendChild(body);

    if (activeTab === "overview") {
      await paintOverview(body);
    } else if (activeTab === "concepts") {
      await paintConcepts(body);
    } else if (activeTab === "reflections") {
      await paintReflections(body);
    } else if (activeTab === "links") {
      await paintLinks(body);
    } else if (activeTab === "search") {
      await paintSearch(body);
    } else if (activeTab === "graph") {
      await paintGraph(body);
    } else if (activeTab === "export") {
      paintExport(body);
    }
  }

  async function paintOverview(host) {
    host.appendChild(createLoadingState("Carregando resumo do Atlas..."));
    let summary;
    try {
      summary = await apiFetch("/api/knowledge/summary");
    } catch (err) {
      host.innerHTML = "";
      host.appendChild(createErrorState({ title: "Erro ao carregar Atlas", description: err.message, onRetry: paint }));
      return;
    }

    host.innerHTML = "";
    const counts = summary.counts || summary || {};
    const stats = document.createElement("div");
    stats.className = "v2-me-stats-grid";
    for (const s of [
      { v: counts.concepts_count ?? counts.concepts ?? 0, l: "Conceitos", tab: "concepts" },
      { v: counts.reflections_count ?? counts.reflections ?? 0, l: "Reflexões", tab: "reflections" },
      { v: counts.links_count ?? counts.links ?? 0, l: "Conexões", tab: "links" },
    ]) {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "v2-stat-card is-clickable";
      const val = document.createElement("span");
      val.className = "v2-stat-value";
      val.textContent = String(s.v);
      const lbl = document.createElement("span");
      lbl.className = "v2-stat-label";
      lbl.textContent = s.l;
      card.append(val, lbl);
      card.addEventListener("click", () => {
        activeTab = s.tab;
        paint();
      });
      stats.appendChild(card);
    }
    host.appendChild(stats);

    const recentConcepts = summary.recent_concepts || [];
    const recentReflections = summary.recent_reflections || [];

    if (recentConcepts.length === 0 && recentReflections.length === 0) {
      host.appendChild(
        createEmptyState({
          title: "Seu Atlas ainda está em branco",
          description: "Crie seu primeiro conceito ou reflexão para começar a conectar ideias entre suas leituras.",
          action: createButton({
            label: "Criar primeiro conceito",
            variant: "primary",
            onClick: () => {
              activeTab = "concepts";
              paint();
            },
          }),
        })
      );
      return;
    }

    if (recentConcepts.length > 0) {
      host.appendChild(createSectionHeader({ title: "Conceitos recentes" }));
      const grid = document.createElement("div");
      grid.className = "v2-editorial-grid";
      for (const c of recentConcepts.slice(0, 6)) {
        const card = document.createElement("article");
        card.className = "v2-editorial-card";
        const head = document.createElement("div");
        head.className = "v2-editorial-card-head";
        const t = document.createElement("h3");
        t.className = "v2-editorial-card-title";
        t.textContent = c.name;
        const dot = document.createElement("span");
        dot.className = "v2-chip-dot";
        dot.style.background = c.color || "#d4a853";
        head.append(t, dot);
        card.appendChild(head);
        if (c.description) {
          const p = document.createElement("p");
          p.className = "v2-editorial-copy";
          p.style.margin = "0";
          p.textContent = c.description.slice(0, 180);
          card.appendChild(p);
        }
        card.appendChild(
          createButton({
            label: "Explorar conceito",
            variant: "secondary",
            size: "sm",
            onClick: () => {
              selectedConceptId = c.id;
              activeTab = "concepts";
              paint();
            },
          })
        );
        grid.appendChild(card);
      }
      host.appendChild(grid);
    }

    if (recentReflections.length > 0) {
      const wrap = document.createElement("section");
      wrap.className = "v2-section";
      wrap.appendChild(createSectionHeader({ title: "Reflexões recentes" }));
      const grid = document.createElement("div");
      grid.className = "v2-editorial-grid";
      for (const r of recentReflections.slice(0, 6)) {
        const card = document.createElement("article");
        card.className = "v2-editorial-card";
        const t = document.createElement("h3");
        t.className = "v2-editorial-card-title";
        t.textContent = r.title;
        card.appendChild(t);
        if (r.body_markdown) {
          const p = document.createElement("p");
          p.className = "v2-editorial-copy";
          p.style.margin = "0";
          p.textContent = r.body_markdown.slice(0, 180);
          card.appendChild(p);
        }
        card.appendChild(
          createButton({
            label: "Ler reflexão",
            variant: "secondary",
            size: "sm",
            onClick: () => {
              selectedReflectionId = r.id;
              activeTab = "reflections";
              paint();
            },
          })
        );
        grid.appendChild(card);
      }
      wrap.appendChild(grid);
      host.appendChild(wrap);
    }
  }

  async function paintConcepts(host) {
    host.appendChild(createLoadingState("Carregando conceitos..."));
    let res;
    try {
      res = await apiFetch("/api/knowledge/concepts?limit=100");
    } catch (err) {
      host.innerHTML = "";
      host.appendChild(createErrorState({ title: "Erro ao carregar conceitos", description: err.message, onRetry: paint }));
      return;
    }

    const items = res.items || [];
    host.innerHTML = "";

    // Formulário de novo conceito
    const form = document.createElement("form");
    form.className = "v2-form-card";
    const row = document.createElement("div");
    row.className = "v2-form-row";

    const fName = document.createElement("div");
    fName.className = "v2-field";
    const lName = document.createElement("label");
    lName.htmlFor = "v2-atlas-cname";
    lName.textContent = "Novo conceito";
    const iName = document.createElement("input");
    iName.id = "v2-atlas-cname";
    iName.className = "v2-input";
    iName.placeholder = "Ex.: Eudaimonia, Entropia, Dialética...";
    iName.required = true;
    fName.append(lName, iName);

    const fDesc = document.createElement("div");
    fDesc.className = "v2-field";
    const lDesc = document.createElement("label");
    lDesc.htmlFor = "v2-atlas-cdesc";
    lDesc.textContent = "Definição autoral";
    const iDesc = document.createElement("input");
    iDesc.id = "v2-atlas-cdesc";
    iDesc.className = "v2-input";
    iDesc.placeholder = "Descrição breve do conceito";
    fDesc.append(lDesc, iDesc);

    const fTags = document.createElement("div");
    fTags.className = "v2-field";
    const lTags = document.createElement("label");
    lTags.htmlFor = "v2-atlas-ctags";
    lTags.textContent = "Tags (separadas por vírgula)";
    const iTags = document.createElement("input");
    iTags.id = "v2-atlas-ctags";
    iTags.className = "v2-input";
    iTags.placeholder = "filosofia, ética";
    fTags.append(lTags, iTags);

    row.append(fName, fDesc, fTags, createButton({ label: "Criar conceito", variant: "primary", type: "submit" }));
    form.appendChild(row);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const name = iName.value.trim();
      if (!name) return;
      const tags = iTags.value.split(",").map((s) => s.trim()).filter(Boolean);
      try {
        const created = await apiFetch("/api/knowledge/concepts", {
          method: "POST",
          body: { name, description: iDesc.value.trim(), tags },
        });
        selectedConceptId = (created.concept && created.concept.id) || created.id || null;
        showToast(`Conceito "${name}" criado`);
        paint();
      } catch (err) {
        showToast(err.message || "Falha ao criar conceito");
      }
    });
    host.appendChild(form);

    // Detalhe do conceito selecionado (com backlinks e edição)
    if (selectedConceptId) {
      const detHost = document.createElement("section");
      detHost.className = "v2-form-card";
      detHost.appendChild(createLoadingState("Carregando detalhe e conexões do conceito..."));
      host.appendChild(detHost);
      try {
        const [det, bl] = await Promise.all([
          apiFetch(`/api/knowledge/concepts/${encodeURIComponent(selectedConceptId)}`),
          apiFetch(`/api/knowledge/entities/concept/${encodeURIComponent(selectedConceptId)}/backlinks`),
        ]);
        const c = det.concept || det;
        const incoming = (bl && bl.incoming) || [];
        const outgoing = (bl && bl.outgoing) || [];

        detHost.innerHTML = "";
        const head = document.createElement("div");
        head.className = "v2-editorial-card-head";
        const h3 = document.createElement("h3");
        h3.className = "v2-editorial-card-title";
        h3.textContent = c.name;
        const btns = document.createElement("div");
        btns.className = "v2-form-row";
        btns.appendChild(
          createButton({
            label: "Ver no Mapa",
            variant: "secondary",
            size: "sm",
            onClick: () => {
              graphCenter = { type: "concept", id: c.id };
              activeTab = "graph";
              paint();
            },
          })
        );
        btns.appendChild(
          createButton({
            label: "Excluir",
            variant: "secondary",
            size: "sm",
            onClick: async () => {
              try {
                await apiFetch(`/api/knowledge/concepts/${encodeURIComponent(c.id)}`, { method: "DELETE" });
                selectedConceptId = null;
                showToast("Conceito excluído");
                paint();
              } catch (err) {
                showToast(err.message || "Falha ao excluir conceito");
              }
            },
          })
        );
        btns.appendChild(
          createButton({
            label: "Fechar",
            variant: "secondary",
            size: "sm",
            onClick: () => {
              selectedConceptId = null;
              paint();
            },
          })
        );
        head.append(h3, btns);
        detHost.appendChild(head);

        if (c.description) {
          renderSafeMarkdownParagraphs(detHost, c.description);
        }

        const allLinks = [...outgoing, ...incoming];
        const blTitle = document.createElement("strong");
        blTitle.textContent = `Conexões e referências (${allLinks.length})`;
        detHost.appendChild(blTitle);
        if (allLinks.length === 0) {
          const empty = document.createElement("p");
          empty.className = "v2-editorial-card-meta";
          empty.textContent = "Nenhuma conexão registrada para este conceito ainda.";
          detHost.appendChild(empty);
        } else {
          for (const lk of allLinks) {
            const rowLk = document.createElement("div");
            rowLk.className = "v2-file-row";
            const info = document.createElement("div");
            const rel = RELATION_LABELS[lk.relation_type] || lk.relation_type;
            const otherType = lk.source_id === c.id ? lk.target_type : lk.source_type;
            const otherId = lk.source_id === c.id ? lk.target_id : lk.source_id;
            const otherLabel = lk.other_label || lk.target_label || lk.source_label || `${TYPE_LABELS[otherType] || otherType} (${otherId.slice(0, 8)})`;
            info.textContent = `${rel} → ${otherLabel}`;
            rowLk.appendChild(info);
            if (otherType === "book") {
              rowLk.appendChild(
                createButton({
                  label: "Abrir obra",
                  variant: "secondary",
                  size: "sm",
                  onClick: () => ctx.navigate(`/book/${encodeURIComponent(otherId)}`),
                })
              );
            } else if (otherType === "concept") {
              rowLk.appendChild(
                createButton({
                  label: "Abrir conceito",
                  variant: "secondary",
                  size: "sm",
                  onClick: () => {
                    selectedConceptId = otherId;
                    paint();
                  },
                })
              );
            }
            detHost.appendChild(rowLk);
          }
        }
      } catch (err) {
        detHost.innerHTML = "";
        detHost.appendChild(createErrorState({ title: "Erro ao abrir conceito", description: err.message }));
      }
    }

    if (items.length === 0) {
      host.appendChild(
        createEmptyState({
          title: "Nenhum conceito cadastrado",
          description: "Use o formulário acima para registrar os conceitos-chave das suas leituras.",
        })
      );
      return;
    }

    const grid = document.createElement("div");
    grid.className = "v2-editorial-grid";
    for (const c of items) {
      const card = document.createElement("article");
      card.className = "v2-editorial-card";
      const head = document.createElement("div");
      head.className = "v2-editorial-card-head";
      const t = document.createElement("h3");
      t.className = "v2-editorial-card-title";
      t.textContent = c.name;
      const dot = document.createElement("span");
      dot.className = "v2-chip-dot";
      dot.style.background = c.color || "#d4a853";
      head.append(t, dot);
      card.appendChild(head);

      if (c.description) {
        const p = document.createElement("p");
        p.className = "v2-editorial-copy";
        p.style.margin = "0";
        p.textContent = c.description.slice(0, 160);
        card.appendChild(p);
      }

      if (Array.isArray(c.tags) && c.tags.length > 0) {
        const tg = document.createElement("div");
        tg.className = "v2-editorial-card-meta";
        for (const tag of c.tags) {
          const b = document.createElement("span");
          b.className = "v2-badge-soft";
          b.textContent = `#${tag}`;
          tg.appendChild(b);
        }
        card.appendChild(tg);
      }

      card.appendChild(
        createButton({
          label: selectedConceptId === c.id ? "Aberto" : "Abrir detalhes",
          variant: selectedConceptId === c.id ? "primary" : "secondary",
          size: "sm",
          onClick: () => {
            selectedConceptId = c.id;
            paint();
          },
        })
      );
      grid.appendChild(card);
    }
    host.appendChild(grid);
  }

  async function paintReflections(host) {
    host.appendChild(createLoadingState("Carregando reflexões..."));
    let res, booksRes;
    try {
      [res, booksRes] = await Promise.all([
        apiFetch("/api/knowledge/reflections?limit=100"),
        apiFetch("/api/books?compact=1"),
      ]);
    } catch (err) {
      host.innerHTML = "";
      host.appendChild(createErrorState({ title: "Erro ao carregar reflexões", description: err.message, onRetry: paint }));
      return;
    }

    const items = res.items || [];
    const books = (booksRes && booksRes.books) || [];
    host.innerHTML = "";

    const form = document.createElement("form");
    form.className = "v2-form-card";
    const row = document.createElement("div");
    row.className = "v2-form-row";

    const fTitle = document.createElement("div");
    fTitle.className = "v2-field";
    const lTitle = document.createElement("label");
    lTitle.htmlFor = "v2-atlas-rtitle";
    lTitle.textContent = "Nova reflexão";
    const iTitle = document.createElement("input");
    iTitle.id = "v2-atlas-rtitle";
    iTitle.className = "v2-input";
    iTitle.placeholder = "Título da reflexão ou síntese";
    iTitle.required = true;
    fTitle.append(lTitle, iTitle);

    const fBook = document.createElement("div");
    fBook.className = "v2-field";
    const lBook = document.createElement("label");
    lBook.htmlFor = "v2-atlas-rbook";
    lBook.textContent = "Obra principal (opcional)";
    const sBook = document.createElement("select");
    sBook.id = "v2-atlas-rbook";
    sBook.className = "v2-select";
    const noneOpt = document.createElement("option");
    noneOpt.value = "";
    noneOpt.textContent = "— Sem obra vinculada —";
    sBook.appendChild(noneOpt);
    for (const b of books.slice(0, 200)) {
      const o = document.createElement("option");
      o.value = b.id;
      o.textContent = b.title;
      sBook.appendChild(o);
    }
    fBook.append(lBook, sBook);
    row.append(fTitle, fBook);

    const fBody = document.createElement("div");
    fBody.className = "v2-field";
    const lBody = document.createElement("label");
    lBody.htmlFor = "v2-atlas-rbody";
    lBody.textContent = "Texto da reflexão (Markdown seguro)";
    const iBody = document.createElement("textarea");
    iBody.id = "v2-atlas-rbody";
    iBody.className = "v2-textarea";
    iBody.placeholder = "Escreva suas ideias, sínteses ou contrapontos...";
    fBody.append(lBody, iBody);

    form.append(row, fBody, createButton({ label: "Salvar reflexão", variant: "primary", type: "submit" }));
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const title = iTitle.value.trim();
      if (!title) return;
      try {
        const created = await apiFetch("/api/knowledge/reflections", {
          method: "POST",
          body: {
            title,
            body_markdown: iBody.value.trim(),
            primary_book_id: sBook.value || null,
          },
        });
        selectedReflectionId = (created.reflection && created.reflection.id) || created.id || null;
        showToast("Reflexão salva");
        paint();
      } catch (err) {
        showToast(err.message || "Falha ao salvar reflexão");
      }
    });
    host.appendChild(form);

    if (items.length === 0) {
      host.appendChild(
        createEmptyState({
          title: "Nenhuma reflexão registrada",
          description: "Escreva sínteses pessoais acima para relacionar suas leituras.",
        })
      );
      return;
    }

    const grid = document.createElement("div");
    grid.className = "v2-editorial-grid";
    for (const r of items) {
      const card = document.createElement("article");
      card.className = "v2-editorial-card";
      const head = document.createElement("div");
      head.className = "v2-editorial-card-head";
      const t = document.createElement("h3");
      t.className = "v2-editorial-card-title";
      t.textContent = r.title;
      head.appendChild(t);
      if (r.is_pinned) {
        const pin = document.createElement("span");
        pin.className = "v2-badge-soft is-accent";
        pin.textContent = "Fixada";
        head.appendChild(pin);
      }
      card.appendChild(head);

      renderSafeMarkdownParagraphs(card, r.body_markdown);

      const acts = document.createElement("div");
      acts.className = "v2-form-row";
      if (r.primary_book_id) {
        acts.appendChild(
          createButton({
            label: "Abrir obra",
            variant: "secondary",
            size: "sm",
            onClick: () => ctx.navigate(`/book/${encodeURIComponent(r.primary_book_id)}`),
          })
        );
      }
      acts.appendChild(
        createButton({
          label: "Ver no Mapa",
          variant: "secondary",
          size: "sm",
          onClick: () => {
            graphCenter = { type: "reflection", id: r.id };
            activeTab = "graph";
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
              await apiFetch(`/api/knowledge/reflections/${encodeURIComponent(r.id)}`, { method: "DELETE" });
              if (selectedReflectionId === r.id) selectedReflectionId = null;
              showToast("Reflexão excluída");
              paint();
            } catch (err) {
              showToast(err.message || "Falha ao excluir reflexão");
            }
          },
        })
      );
      card.appendChild(acts);
      grid.appendChild(card);
    }
    host.appendChild(grid);
  }

  async function paintLinks(host) {
    host.appendChild(createLoadingState("Carregando conexões semânticas..."));
    let linksRes, conceptsRes, reflRes, booksRes;
    try {
      [linksRes, conceptsRes, reflRes, booksRes] = await Promise.all([
        apiFetch("/api/knowledge/links?limit=100"),
        apiFetch("/api/knowledge/concepts?limit=100"),
        apiFetch("/api/knowledge/reflections?limit=100"),
        apiFetch("/api/books?compact=1"),
      ]);
    } catch (err) {
      host.innerHTML = "";
      host.appendChild(createErrorState({ title: "Erro ao carregar conexões", description: err.message, onRetry: paint }));
      return;
    }

    const links = linksRes.items || [];
    const concepts = conceptsRes.items || [];
    const reflections = reflRes.items || [];
    const books = (booksRes && booksRes.books) || [];

    const entities = [
      ...concepts.map((c) => ({ type: "concept", id: c.id, label: `[Conceito] ${c.name}` })),
      ...reflections.map((r) => ({ type: "reflection", id: r.id, label: `[Reflexão] ${r.title}` })),
      ...books.slice(0, 150).map((b) => ({ type: "book", id: b.id, label: `[Obra] ${b.title}` })),
    ];
    const labelByKey = new Map(entities.map((e) => [`${e.type}:${e.id}`, e.label]));

    host.innerHTML = "";
    if (entities.length >= 2) {
      const form = document.createElement("form");
      form.className = "v2-form-card";
      const row = document.createElement("div");
      row.className = "v2-form-row";

      const makeSelect = (id, lblTxt) => {
        const f = document.createElement("div");
        f.className = "v2-field";
        const l = document.createElement("label");
        l.htmlFor = id;
        l.textContent = lblTxt;
        const s = document.createElement("select");
        s.id = id;
        s.className = "v2-select";
        for (const e of entities) {
          const o = document.createElement("option");
          o.value = `${e.type}::${e.id}`;
          o.textContent = e.label;
          s.appendChild(o);
        }
        f.append(l, s);
        return { f, s };
      };

      const src = makeSelect("v2-lk-src", "Origem");
      const dst = makeSelect("v2-lk-dst", "Destino");
      if (entities.length > 1) dst.s.selectedIndex = 1;

      const fRel = document.createElement("div");
      fRel.className = "v2-field";
      const lRel = document.createElement("label");
      lRel.htmlFor = "v2-lk-rel";
      lRel.textContent = "Relação";
      const sRel = document.createElement("select");
      sRel.id = "v2-lk-rel";
      sRel.className = "v2-select";
      for (const [k, v] of Object.entries(RELATION_LABELS)) {
        const o = document.createElement("option");
        o.value = k;
        o.textContent = v;
        sRel.appendChild(o);
      }
      fRel.append(lRel, sRel);

      row.append(src.f, fRel, dst.f, createButton({ label: "Conectar", variant: "primary", type: "submit" }));
      form.appendChild(row);
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const [st, sid] = src.s.value.split("::");
        const [tt, tid] = dst.s.value.split("::");
        if (st === tt && sid === tid) {
          showToast("Selecione duas entidades diferentes");
          return;
        }
        try {
          await apiFetch("/api/knowledge/links", {
            method: "POST",
            body: { source_type: st, source_id: sid, target_type: tt, target_id: tid, relation_type: sRel.value },
          });
          showToast("Conexão criada");
          paint();
        } catch (err) {
          showToast(err.message || "Falha ao criar conexão");
        }
      });
      host.appendChild(form);
    }

    if (links.length === 0) {
      host.appendChild(
        createEmptyState({
          title: "Nenhuma conexão semântica ainda",
          description: "Relacione conceitos, reflexões e obras acima para construir sua rede de conhecimento.",
        })
      );
      return;
    }

    const list = document.createElement("div");
    list.className = "v2-work-sections";
    for (const lk of links) {
      const row = document.createElement("div");
      row.className = "v2-file-row";
      const txt = document.createElement("div");
      const sLbl = labelByKey.get(`${lk.source_type}:${lk.source_id}`) || `${lk.source_type}:${lk.source_id.slice(0, 8)}`;
      const tLbl = labelByKey.get(`${lk.target_type}:${lk.target_id}`) || `${lk.target_type}:${lk.target_id.slice(0, 8)}`;
      const rel = RELATION_LABELS[lk.relation_type] || lk.relation_type;
      txt.textContent = `${sLbl} — (${rel}) → ${tLbl}`;
      row.appendChild(txt);
      row.appendChild(
        createButton({
          label: "Remover",
          variant: "secondary",
          size: "sm",
          onClick: async () => {
            try {
              await apiFetch(`/api/knowledge/links/${encodeURIComponent(lk.id)}`, { method: "DELETE" });
              showToast("Conexão removida");
              paint();
            } catch (err) {
              showToast(err.message || "Falha ao remover conexão");
            }
          },
        })
      );
      list.appendChild(row);
    }
    host.appendChild(list);
  }

  async function paintSearch(host) {
    const form = document.createElement("form");
    form.className = "v2-form-card";
    const row = document.createElement("div");
    row.className = "v2-form-row";
    const f = document.createElement("div");
    f.className = "v2-field";
    const l = document.createElement("label");
    l.htmlFor = "v2-atlas-q";
    l.textContent = "Pesquisar no Atlas (FTS5)";
    const inp = document.createElement("input");
    inp.id = "v2-atlas-q";
    inp.className = "v2-input";
    inp.placeholder = "Digite um termo para buscar em conceitos e reflexões...";
    inp.value = searchQuery;
    f.append(l, inp);
    row.append(f, createButton({ label: "Buscar", variant: "primary", type: "submit" }));
    form.appendChild(row);
    host.appendChild(form);

    const out = document.createElement("div");
    host.appendChild(out);

    async function runSearch() {
      const q = inp.value.trim();
      searchQuery = q;
      if (!q) {
        out.innerHTML = "";
        out.appendChild(createEmptyState({ title: "Pesquisa no Atlas", description: "Informe um termo para pesquisar em seus conceitos e reflexões." }));
        return;
      }
      out.innerHTML = "";
      out.appendChild(createLoadingState("Pesquisando no Atlas..."));
      try {
        const res = await apiFetch(`/api/knowledge/search?q=${encodeURIComponent(q)}`);
        const hits = res.results || res.items || [];
        out.innerHTML = "";
        if (hits.length === 0) {
          out.appendChild(createEmptyState({ title: "Nenhum resultado", description: `Nada encontrado para "${q}".` }));
          return;
        }
        const grid = document.createElement("div");
        grid.className = "v2-editorial-grid";
        for (const h of hits) {
          const card = document.createElement("article");
          card.className = "v2-editorial-card";
          const t = document.createElement("h3");
          t.className = "v2-editorial-card-title";
          t.textContent = h.title || h.name || "Resultado";
          const m = document.createElement("div");
          m.className = "v2-editorial-card-meta";
          m.textContent = TYPE_LABELS[h.entity_type || h.type] || h.entity_type || "";
          card.append(t, m);
          if (h.snippet || h.description) {
            const p = document.createElement("p");
            p.className = "v2-editorial-copy";
            p.style.margin = "0";
            p.textContent = h.snippet || h.description;
            card.appendChild(p);
          }
          grid.appendChild(card);
        }
        out.appendChild(grid);
      } catch (err) {
        out.innerHTML = "";
        out.appendChild(createErrorState({ title: "Erro na pesquisa", description: err.message }));
      }
    }

    form.addEventListener("submit", (e) => {
      e.preventDefault();
      runSearch();
    });
    if (searchQuery) await runSearch();
  }

  async function paintGraph(host) {
    host.appendChild(createLoadingState("Construindo mapa local do Atlas..."));
    try {
      if (!graphCenter) {
        const cRes = await apiFetch("/api/knowledge/concepts?limit=1");
        if (cRes.items && cRes.items.length > 0) {
          graphCenter = { type: "concept", id: cRes.items[0].id };
        }
      }
      if (!graphCenter) {
        host.innerHTML = "";
        host.appendChild(
          createEmptyState({
            title: "Mapa indisponível",
            description: "Crie ao menos um conceito ou reflexão para visualizar o grafo local.",
          })
        );
        return;
      }

      const g = await apiFetch(
        `/api/knowledge/graph?entity_type=${encodeURIComponent(graphCenter.type)}&entity_id=${encodeURIComponent(graphCenter.id)}&depth=1`
      );
      const nodes = g.nodes || [];
      const edges = g.edges || [];

      host.innerHTML = "";
      const wrap = document.createElement("div");
      wrap.className = "v2-atlas-graph-wrap";

      const svgNS = "http://www.w3.org/2000/svg";
      const svg = document.createElementNS(svgNS, "svg");
      svg.setAttribute("viewBox", "0 0 760 380");
      svg.setAttribute("class", "v2-atlas-graph-svg");
      svg.setAttribute("role", "img");
      svg.setAttribute("aria-label", "Mapa local de conexões do Atlas");

      const cx = 380;
      const cy = 190;
      const pos = new Map();
      const others = nodes.filter((n) => !(n.entity_type === graphCenter.type && n.entity_id === graphCenter.id));
      pos.set(`${graphCenter.type}:${graphCenter.id}`, { x: cx, y: cy });
      others.forEach((n, idx) => {
        const angle = (2 * Math.PI * idx) / Math.max(others.length, 1);
        const rad = 135;
        pos.set(`${n.entity_type}:${n.entity_id}`, {
          x: cx + Math.cos(angle) * rad,
          y: cy + Math.sin(angle) * rad,
        });
      });

      for (const e of edges) {
        const p1 = pos.get(`${e.source_type}:${e.source_id}`);
        const p2 = pos.get(`${e.target_type}:${e.target_id}`);
        if (!p1 || !p2) continue;
        const line = document.createElementNS(svgNS, "line");
        line.setAttribute("x1", String(p1.x));
        line.setAttribute("y1", String(p1.y));
        line.setAttribute("x2", String(p2.x));
        line.setAttribute("y2", String(p2.y));
        line.setAttribute("stroke", "rgba(214, 198, 180, 0.35)");
        line.setAttribute("stroke-width", "1.5");
        svg.appendChild(line);
      }

      for (const n of nodes) {
        const key = `${n.entity_type}:${n.entity_id}`;
        const pt = pos.get(key);
        if (!pt) continue;
        const isCenter = n.entity_type === graphCenter.type && n.entity_id === graphCenter.id;
        const grp = document.createElementNS(svgNS, "g");
        grp.style.cursor = "pointer";
        grp.addEventListener("click", () => {
          if (n.entity_type === "book") {
            ctx.navigate(`/book/${encodeURIComponent(n.entity_id)}`);
          } else {
            graphCenter = { type: n.entity_type, id: n.entity_id };
            paint();
          }
        });

        const circle = document.createElementNS(svgNS, "circle");
        circle.setAttribute("cx", String(pt.x));
        circle.setAttribute("cy", String(pt.y));
        circle.setAttribute("r", isCenter ? "16" : "11");
        circle.setAttribute("fill", isCenter ? "#c85a32" : (n.color || "#d4a853"));
        circle.setAttribute("stroke", "#f5efe6");
        circle.setAttribute("stroke-width", isCenter ? "2" : "1");

        const label = document.createElementNS(svgNS, "text");
        label.setAttribute("x", String(pt.x));
        label.setAttribute("y", String(pt.y + (isCenter ? 32 : 25)));
        label.setAttribute("text-anchor", "middle");
        label.setAttribute("fill", "#f2ebe1");
        label.setAttribute("font-size", "12");
        label.textContent = String(n.label || n.entity_id).slice(0, 26);

        grp.append(circle, label);
        svg.appendChild(grp);
      }

      wrap.appendChild(svg);
      host.appendChild(wrap);
    } catch (err) {
      host.innerHTML = "";
      host.appendChild(createErrorState({ title: "Erro ao carregar mapa", description: err.message, onRetry: paint }));
    }
  }

  function paintExport(host) {
    const card = document.createElement("div");
    card.className = "v2-form-card";
    const t = document.createElement("h3");
    t.className = "v2-editorial-card-title";
    t.textContent = "Exportação portável do Atlas";
    const desc = document.createElement("p");
    desc.className = "v2-editorial-copy";
    desc.style.margin = "0";
    desc.textContent = "Exporte exclusivamente os seus conceitos, reflexões e conexões em formatos abertos (compatíveis com Obsidian, Logseq, planilhas e backup).";

    const row = document.createElement("div");
    row.className = "v2-form-row";
    for (const fmt of [
      { id: "markdown", label: "Markdown interligado (.zip)" },
      { id: "json", label: "JSON estruturado (v2.0)" },
      { id: "csv", label: "CSV tabular (.zip)" },
    ]) {
      row.appendChild(
        createButton({
          label: fmt.label,
          variant: fmt.id === "markdown" ? "primary" : "secondary",
          onClick: () => window.location.assign(`/api/knowledge/export?format=${encodeURIComponent(fmt.id)}`),
        })
      );
    }
    card.append(t, desc, row);
    host.appendChild(card);
  }

  await paint();
}
