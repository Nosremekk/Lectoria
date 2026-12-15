/**
 * Views dedicadas de Clubes de Leitura e Leitura Compartilhada (`/me/clubs`,
 * `/me/clubs/:id`, `/me/clubs/:id/readings/:rid`) — Fase 13.7.
 * Preserva permissões, privacidade (404 anti-enumeração), modo somente-leitura
 * (arquivado/concluído/cancelado), mascaramento de spoilers e participação estritamente voluntária.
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

const ROLE_PT = { owner: "Criador", moderator: "Moderador", member: "Membro" };
const STATUS_PT = { planned: "Planejada", active: "Em andamento", completed: "Concluída", cancelled: "Cancelada" };

function renderSpoilerSafeText(container, text, isSpoiler, loadFullFn = null) {
  if (!isSpoiler) {
    const p = document.createElement("p");
    p.className = "v2-editorial-copy";
    p.style.margin = "0";
    p.textContent = text || "";
    container.appendChild(p);
    return;
  }
  const box = document.createElement("div");
  box.className = "v2-spoiler-box";
  const lbl = document.createElement("span");
  lbl.textContent = "Conteúdo marcado como spoiler.";
  const btn = createButton({
    label: "Revelar spoiler",
    variant: "secondary",
    size: "sm",
    onClick: async () => {
      let fullText = text || "";
      if (typeof loadFullFn === "function") {
        try {
          const loaded = await loadFullFn();
          if (loaded) fullText = loaded;
        } catch (err) {
          showToast(err.message || "Falha ao carregar conteúdo");
          return;
        }
      }
      const p = document.createElement("p");
      p.className = "v2-editorial-copy";
      p.style.margin = "0";
      p.textContent = fullText;
      box.replaceWith(p);
    },
  });
  box.append(lbl, btn);
  container.appendChild(box);
}

// =========================================================================
// 1. Lista de Clubes (`/me/clubs`)
// =========================================================================
export async function renderClubsListView(main, ctx) {
  async function paint() {
    main.innerHTML = "";
    main.appendChild(createMeSubnav("/me/clubs", ctx.navigate));
    main.appendChild(createLoadingState("Carregando clubes de leitura..."));

    let clubsRes, invitesRes;
    try {
      [clubsRes, invitesRes] = await Promise.all([
        apiFetch("/api/reading-clubs"),
        apiFetch("/api/reading-clubs/invites/mine"),
      ]);
    } catch (err) {
      main.innerHTML = "";
      main.appendChild(createMeSubnav("/me/clubs", ctx.navigate));
      main.appendChild(createErrorState({ title: "Erro ao carregar Clubes", description: err.message, onRetry: paint }));
      return;
    }

    const clubs = clubsRes.clubs || [];
    const invites = (invitesRes.invites || []).filter((i) => i.status === "pending");

    main.innerHTML = "";
    main.appendChild(createMeSubnav("/me/clubs", ctx.navigate));
    main.appendChild(
      createSectionHeader({
        title: "Clubes de leitura",
        subtitle: "Participe de leituras coletivas, discussões com controle de spoilers, metas voluntárias e citações compartilhadas.",
      })
    );

    // Convites pendentes
    if (invites.length > 0) {
      const invSec = document.createElement("section");
      invSec.className = "v2-form-card";
      const h = document.createElement("h3");
      h.className = "v2-editorial-card-title";
      h.textContent = `Convites pendentes (${invites.length})`;
      invSec.appendChild(h);
      for (const inv of invites) {
        const row = document.createElement("div");
        row.className = "v2-file-row";
        const info = document.createElement("div");
        info.textContent = `${inv.club_name || "Clube privado"} — convidado por ${inv.invited_by_display_name || inv.invited_by_username || "membro"}`;
        const btns = document.createElement("div");
        btns.className = "v2-form-row";
        btns.appendChild(
          createButton({
            label: "Aceitar",
            variant: "primary",
            size: "sm",
            onClick: async () => {
              try {
                await apiFetch(`/api/reading-clubs/invites/${encodeURIComponent(inv.id)}/respond`, {
                  method: "POST",
                  body: { action: "accept" },
                });
                showToast("Convite aceito");
                paint();
              } catch (err) {
                showToast(err.message || "Falha ao aceitar convite");
              }
            },
          })
        );
        btns.appendChild(
          createButton({
            label: "Recusar",
            variant: "secondary",
            size: "sm",
            onClick: async () => {
              try {
                await apiFetch(`/api/reading-clubs/invites/${encodeURIComponent(inv.id)}/respond`, {
                  method: "POST",
                  body: { action: "decline" },
                });
                showToast("Convite recusado");
                paint();
              } catch (err) {
                showToast(err.message || "Falha ao recusar convite");
              }
            },
          })
        );
        row.append(info, btns);
        invSec.appendChild(row);
      }
      main.appendChild(invSec);
    }

    // Criar novo clube
    const form = document.createElement("form");
    form.className = "v2-form-card";
    const row = document.createElement("div");
    row.className = "v2-form-row";

    const fName = document.createElement("div");
    fName.className = "v2-field";
    const lName = document.createElement("label");
    lName.htmlFor = "v2-club-name";
    lName.textContent = "Criar novo clube";
    const iName = document.createElement("input");
    iName.id = "v2-club-name";
    iName.className = "v2-input";
    iName.placeholder = "Nome do clube de leitura";
    iName.required = true;
    fName.append(lName, iName);

    const fDesc = document.createElement("div");
    fDesc.className = "v2-field";
    const lDesc = document.createElement("label");
    lDesc.htmlFor = "v2-club-desc";
    lDesc.textContent = "Descrição";
    const iDesc = document.createElement("input");
    iDesc.id = "v2-club-desc";
    iDesc.className = "v2-input";
    iDesc.placeholder = "Tema ou objetivo do grupo";
    fDesc.append(lDesc, iDesc);

    const fVis = document.createElement("div");
    fVis.className = "v2-field";
    fVis.style.flex = "0 1 170px";
    const lVis = document.createElement("label");
    lVis.htmlFor = "v2-club-vis";
    lVis.textContent = "Visibilidade";
    const sVis = document.createElement("select");
    sVis.id = "v2-club-vis";
    sVis.className = "v2-select";
    for (const [k, v] of [["public", "Público"], ["private", "Privado"]]) {
      const o = document.createElement("option");
      o.value = k;
      o.textContent = v;
      sVis.appendChild(o);
    }
    fVis.append(lVis, sVis);

    row.append(fName, fDesc, fVis, createButton({ label: "Criar clube", variant: "primary", type: "submit" }));
    form.appendChild(row);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const name = iName.value.trim();
      if (!name) return;
      try {
        const res = await apiFetch("/api/reading-clubs", {
          method: "POST",
          body: { name, description: iDesc.value.trim(), visibility: sVis.value },
        });
        showToast(`Clube "${name}" criado`);
        const cid = (res.club && res.club.id) || res.id;
        if (cid) {
          ctx.navigate(`/me/clubs/${encodeURIComponent(cid)}`);
        } else {
          paint();
        }
      } catch (err) {
        showToast(err.message || "Falha ao criar clube");
      }
    });
    main.appendChild(form);

    if (clubs.length === 0) {
      main.appendChild(
        createEmptyState({
          title: "Nenhum clube disponível",
          description: "Crie o primeiro clube de leitura acima para organizar discussões coletivas.",
        })
      );
      return;
    }

    const grid = document.createElement("div");
    grid.className = "v2-editorial-grid";
    for (const c of clubs) {
      const card = document.createElement("article");
      card.className = "v2-editorial-card";
      const head = document.createElement("div");
      head.className = "v2-editorial-card-head";
      const t = document.createElement("h3");
      t.className = "v2-editorial-card-title";
      t.textContent = c.name;
      const badge = document.createElement("span");
      badge.className = `v2-badge-soft${c.visibility === "private" ? " is-accent" : ""}`;
      badge.textContent = c.is_archived ? "Arquivado" : (c.visibility === "private" ? "Privado" : "Público");
      head.append(t, badge);

      const roleKey = c.user_role || c.my_role;
      const meta = document.createElement("div");
      meta.className = "v2-editorial-card-meta";
      meta.textContent = [
        `${c.member_count ?? 0} ${(c.member_count ?? 0) === 1 ? "membro" : "membros"}`,
        roleKey ? `Seu papel: ${ROLE_PT[roleKey] || roleKey}` : "Não membro",
      ].join(" · ");

      card.append(head, meta);
      if (c.description) {
        const p = document.createElement("p");
        p.className = "v2-editorial-copy";
        p.style.margin = "0";
        p.textContent = c.description;
        card.appendChild(p);
      }

      const acts = document.createElement("div");
      acts.className = "v2-form-row";
      if (c.is_member || roleKey) {
        acts.appendChild(
          createButton({
            label: "Abrir clube",
            variant: "primary",
            size: "sm",
            onClick: () => ctx.navigate(`/me/clubs/${encodeURIComponent(c.id)}`),
          })
        );
      } else if (!c.is_archived && c.visibility === "public") {
        acts.appendChild(
          createButton({
            label: "Participar",
            variant: "primary",
            size: "sm",
            onClick: async () => {
              try {
                await apiFetch(`/api/reading-clubs/${encodeURIComponent(c.id)}/join`, { method: "POST" });
                showToast(`Você entrou no clube "${c.name}"`);
                ctx.navigate(`/me/clubs/${encodeURIComponent(c.id)}`);
              } catch (err) {
                showToast(err.message || "Falha ao entrar no clube");
              }
            },
          })
        );
      }
      card.appendChild(acts);
      grid.appendChild(card);
    }
    main.appendChild(grid);
  }

  await paint();
}

// =========================================================================
// 2. Detalhe do Clube (`/me/clubs/:id`)
// =========================================================================
export async function renderClubDetailView(main, ctx) {
  const clubId = ctx.params && ctx.params.id;

  async function paint() {
    main.innerHTML = "";
    main.appendChild(createMeSubnav("/me/clubs", ctx.navigate));
    main.appendChild(createLoadingState("Carregando clube..."));

    let clubRes, readsRes, membersRes, booksRes;
    try {
      [clubRes, readsRes, membersRes, booksRes] = await Promise.all([
        apiFetch(`/api/reading-clubs/${encodeURIComponent(clubId)}`),
        apiFetch(`/api/reading-clubs/${encodeURIComponent(clubId)}/reads`),
        apiFetch(`/api/reading-clubs/${encodeURIComponent(clubId)}/members`),
        apiFetch("/api/books?compact=1"),
      ]);
    } catch (err) {
      main.innerHTML = "";
      main.appendChild(createMeSubnav("/me/clubs", ctx.navigate));
      main.appendChild(
        createErrorState({
          title: "Clube não encontrado",
          description: err.message || "Este clube não existe ou você não tem permissão para acessá-lo.",
          onRetry: () => ctx.navigate("/me/clubs"),
        })
      );
      return;
    }

    const club = clubRes.club || clubRes;
    const reads = readsRes.reads || [];
    const members = membersRes.members || [];
    const books = (booksRes && booksRes.books) || [];
    const clubRole = club.user_role || club.my_role;
    const canManage = clubRole === "owner" || clubRole === "moderator";
    const isReadOnly = Boolean(club.is_archived);

    main.innerHTML = "";
    main.appendChild(createMeSubnav("/me/clubs", ctx.navigate));

    const back = createButton({
      label: "← Voltar para Clubes",
      variant: "secondary",
      size: "sm",
      onClick: () => ctx.navigate("/me/clubs"),
    });
    back.style.marginBottom = "1rem";
    main.appendChild(back);

    main.appendChild(
      createSectionHeader({
        title: club.name,
        subtitle: [
          club.visibility === "private" ? "Clube privado" : "Clube público",
          isReadOnly ? "Arquivado (somente leitura)" : null,
          clubRole ? `Seu papel: ${ROLE_PT[clubRole] || clubRole}` : null,
        ].filter(Boolean).join(" · "),
      })
    );

    if (club.description) {
      const d = document.createElement("p");
      d.className = "v2-editorial-copy";
      d.textContent = club.description;
      main.appendChild(d);
    }

    // Nova leitura coletiva (owner/moderator e clube ativo)
    if (canManage && !isReadOnly && books.length > 0) {
      const form = document.createElement("form");
      form.className = "v2-form-card";
      const row = document.createElement("div");
      row.className = "v2-form-row";

      const fBook = document.createElement("div");
      fBook.className = "v2-field";
      const lBook = document.createElement("label");
      lBook.htmlFor = "v2-cr-book";
      lBook.textContent = "Nova leitura coletiva";
      const sBook = document.createElement("select");
      sBook.id = "v2-cr-book";
      sBook.className = "v2-select";
      for (const b of books.slice(0, 200)) {
        const o = document.createElement("option");
        o.value = b.id;
        o.textContent = b.title;
        sBook.appendChild(o);
      }
      fBook.append(lBook, sBook);

      const fTitle = document.createElement("div");
      fTitle.className = "v2-field";
      const lTitle = document.createElement("label");
      lTitle.htmlFor = "v2-cr-title";
      lTitle.textContent = "Título da leitura (opcional)";
      const iTitle = document.createElement("input");
      iTitle.id = "v2-cr-title";
      iTitle.className = "v2-input";
      iTitle.placeholder = "Ex.: Ciclo de Primavera";
      fTitle.append(lTitle, iTitle);

      row.append(fBook, fTitle, createButton({ label: "Iniciar leitura coletiva", variant: "primary", type: "submit" }));
      form.appendChild(row);
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          await apiFetch(`/api/reading-clubs/${encodeURIComponent(clubId)}/reads`, {
            method: "POST",
            body: { book_id: sBook.value, title: iTitle.value.trim() || null, status: "active" },
          });
          showToast("Leitura coletiva criada");
          paint();
        } catch (err) {
          showToast(err.message || "Falha ao criar leitura coletiva");
        }
      });
      main.appendChild(form);
    }

    // Lista de leituras coletivas
    main.appendChild(createSectionHeader({ title: "Leituras coletivas", subtitle: `${reads.length} leitura(s)` }));
    if (reads.length === 0) {
      main.appendChild(
        createEmptyState({
          title: "Nenhuma leitura coletiva ainda",
          description: canManage
            ? "Escolha um livro acima para iniciar a primeira leitura compartilhada do clube."
            : "Aguarde a organização do clube iniciar uma leitura coletiva.",
        })
      );
    } else {
      const grid = document.createElement("div");
      grid.className = "v2-editorial-grid";
      for (const rd of reads) {
        const card = document.createElement("article");
        card.className = "v2-editorial-card";
        const head = document.createElement("div");
        head.className = "v2-editorial-card-head";
        const t = document.createElement("h3");
        t.className = "v2-editorial-card-title";
        t.textContent = rd.title || rd.book_title || "Leitura coletiva";
        const b = document.createElement("span");
        b.className = "v2-badge-soft";
        b.textContent = STATUS_PT[rd.status] || rd.status;
        head.append(t, b);

        const meta = document.createElement("div");
        meta.className = "v2-editorial-card-meta";
        meta.textContent = [
          rd.book_title || null,
          `${rd.participant_count ?? 0} participante(s)`,
        ].filter(Boolean).join(" · ");

        const acts = document.createElement("div");
        acts.className = "v2-form-row";
        acts.appendChild(
          createButton({
            label: "Abrir leitura",
            variant: "primary",
            size: "sm",
            onClick: () => ctx.navigate(`/me/clubs/${encodeURIComponent(clubId)}/readings/${encodeURIComponent(rd.id)}`),
          })
        );
        if (rd.book_id) {
          acts.appendChild(
            createButton({
              label: "Ficha da obra",
              variant: "secondary",
              size: "sm",
              onClick: () => ctx.navigate(`/book/${encodeURIComponent(rd.book_id)}`),
            })
          );
        }
        card.append(head, meta, acts);
        grid.appendChild(card);
      }
      main.appendChild(grid);
    }

    // Membros
    const mSec = document.createElement("section");
    mSec.className = "v2-section";
    mSec.appendChild(createSectionHeader({ title: "Membros", subtitle: `${members.length} participante(s)` }));
    const mList = document.createElement("div");
    mList.className = "v2-work-sections";
    for (const m of members) {
      const row = document.createElement("div");
      row.className = "v2-file-row";
      const name = document.createElement("strong");
      name.textContent = m.display_name || m.username || `Usuário #${m.user_id}`;
      const role = document.createElement("span");
      role.className = "v2-badge-soft";
      role.textContent = ROLE_PT[m.role] || m.role;
      row.append(name, role);
      mList.appendChild(row);
    }
    mSec.appendChild(mList);
    main.appendChild(mSec);
  }

  await paint();
}

// =========================================================================
// 3. Leitura Coletiva (`/me/clubs/:id/readings/:rid`)
// =========================================================================
export async function renderCollectiveReadView(main, ctx) {
  const clubId = ctx.params && ctx.params.id;
  const readId = ctx.params && ctx.params.rid;
  let activeTab = "topics";
  let openTopicId = null;

  async function paint() {
    main.innerHTML = "";
    main.appendChild(createMeSubnav("/me/clubs", ctx.navigate));
    main.appendChild(createLoadingState("Carregando leitura coletiva..."));

    let overview;
    try {
      overview = await apiFetch(`/api/collective-reads/${encodeURIComponent(readId)}/overview`);
    } catch (err) {
      main.innerHTML = "";
      main.appendChild(createMeSubnav("/me/clubs", ctx.navigate));
      main.appendChild(
        createErrorState({
          title: "Leitura coletiva indisponível",
          description: err.message || "Não encontrada ou sem permissão.",
          onRetry: () => ctx.navigate(`/me/clubs/${encodeURIComponent(clubId)}`),
        })
      );
      return;
    }

    const rd = overview.reading || overview;
    const isReadOnly = Boolean(overview.is_read_only || rd.status === "completed" || rd.status === "cancelled");

    main.innerHTML = "";
    main.appendChild(createMeSubnav("/me/clubs", ctx.navigate));

    const back = createButton({
      label: "← Voltar ao clube",
      variant: "secondary",
      size: "sm",
      onClick: () => ctx.navigate(`/me/clubs/${encodeURIComponent(clubId)}`),
    });
    back.style.marginBottom = "1rem";
    main.appendChild(back);

    main.appendChild(
      createSectionHeader({
        title: rd.title || rd.book_title || "Leitura coletiva",
        subtitle: [
          STATUS_PT[rd.status] || rd.status,
          isReadOnly ? "Somente leitura (histórico preservado)" : "Participação e progresso voluntários",
        ].join(" · "),
      })
    );

    const tabs = document.createElement("div");
    tabs.className = "v2-form-row";
    tabs.style.marginBottom = "1.25rem";
    for (const t of [
      { id: "topics", label: "Discussões" },
      { id: "goals", label: "Metas voluntárias" },
      { id: "quotes", label: "Citações" },
    ]) {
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
    if (rd.book_id) {
      tabs.appendChild(
        createButton({
          label: "Abrir leitor",
          variant: "secondary",
          size: "sm",
          onClick: () => window.location.assign(`/reader/${encodeURIComponent(rd.book_id)}`),
        })
      );
    }
    main.appendChild(tabs);

    const host = document.createElement("div");
    main.appendChild(host);

    if (activeTab === "topics") {
      await paintTopics(host, isReadOnly);
    } else if (activeTab === "goals") {
      await paintGoals(host, isReadOnly);
    } else {
      await paintQuotes(host, isReadOnly);
    }
  }

  async function paintTopics(host, isReadOnly) {
    host.appendChild(createLoadingState("Carregando tópicos..."));
    const res = await apiFetch(`/api/collective-reads/${encodeURIComponent(readId)}/topics`);
    const topics = res.topics || [];
    host.innerHTML = "";

    if (!isReadOnly) {
      const form = document.createElement("form");
      form.className = "v2-form-card";
      const fTitle = document.createElement("div");
      fTitle.className = "v2-field";
      const lTitle = document.createElement("label");
      lTitle.htmlFor = "v2-top-title";
      lTitle.textContent = "Novo tópico de discussão";
      const iTitle = document.createElement("input");
      iTitle.id = "v2-top-title";
      iTitle.className = "v2-input";
      iTitle.placeholder = "Assunto ou capítulo em discussão";
      iTitle.required = true;
      fTitle.append(lTitle, iTitle);

      const fCont = document.createElement("div");
      fCont.className = "v2-field";
      const lCont = document.createElement("label");
      lCont.htmlFor = "v2-top-cont";
      lCont.textContent = "Mensagem";
      const iCont = document.createElement("textarea");
      iCont.id = "v2-top-cont";
      iCont.className = "v2-textarea";
      iCont.required = true;
      fCont.append(lCont, iCont);

      const spLbl = document.createElement("label");
      spLbl.className = "v2-collection-check";
      const spCb = document.createElement("input");
      spCb.type = "checkbox";
      spLbl.append(spCb, document.createTextNode("Contém spoiler"));

      form.append(fTitle, fCont, spLbl, createButton({ label: "Publicar tópico", variant: "primary", type: "submit" }));
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          await apiFetch(`/api/collective-reads/${encodeURIComponent(readId)}/topics`, {
            method: "POST",
            body: { title: iTitle.value.trim(), content: iCont.value.trim(), is_spoiler: spCb.checked },
          });
          showToast("Tópico publicado");
          paint();
        } catch (err) {
          showToast(err.message || "Falha ao publicar tópico");
        }
      });
      host.appendChild(form);
    }

    if (topics.length === 0) {
      host.appendChild(createEmptyState({ title: "Sem discussões ainda", description: "Inicie o primeiro tópico acima." }));
      return;
    }

    for (const tp of topics) {
      const card = document.createElement("article");
      card.className = "v2-editorial-card";
      card.style.marginBottom = "0.85rem";
      const head = document.createElement("div");
      head.className = "v2-editorial-card-head";
      const t = document.createElement("h3");
      t.className = "v2-editorial-card-title";
      t.textContent = tp.title;
      const b = document.createElement("span");
      b.className = "v2-badge-soft";
      b.textContent = `${tp.post_count ?? 0} resposta(s)`;
      head.append(t, b);
      card.appendChild(head);

      renderSpoilerSafeText(
        card,
        tp.content || tp.content_preview || "",
        Boolean(tp.is_spoiler),
        async () => {
          const td = await apiFetch(`/api/collective-reads/${encodeURIComponent(readId)}/topics/${encodeURIComponent(tp.id)}`);
          return (td.topic && td.topic.content) || td.content || "";
        }
      );

      card.appendChild(
        createButton({
          label: openTopicId === tp.id ? "Ocultar respostas" : "Ver respostas",
          variant: "secondary",
          size: "sm",
          onClick: () => {
            openTopicId = openTopicId === tp.id ? null : tp.id;
            paint();
          },
        })
      );

      if (openTopicId === tp.id) {
        const postsWrap = document.createElement("div");
        postsWrap.className = "v2-work-sections";
        try {
          const td = await apiFetch(`/api/collective-reads/${encodeURIComponent(readId)}/topics/${encodeURIComponent(tp.id)}`);
          const posts = td.posts || [];
          for (const po of posts) {
            const pBox = document.createElement("div");
            pBox.className = "v2-edition-box";
            const pm = document.createElement("div");
            pm.className = "v2-editorial-card-meta";
            pm.textContent = po.author_display_name || po.author_username || "Leitor";
            pBox.appendChild(pm);
            renderSpoilerSafeText(pBox, po.content, Boolean(po.is_spoiler));
            postsWrap.appendChild(pBox);
          }
          if (!isReadOnly) {
            const rForm = document.createElement("form");
            rForm.className = "v2-form-row";
            const rInp = document.createElement("input");
            rInp.className = "v2-input";
            rInp.placeholder = "Escreva uma resposta...";
            rInp.required = true;
            rForm.append(rInp, createButton({ label: "Responder", variant: "primary", size: "sm", type: "submit" }));
            rForm.addEventListener("submit", async (e) => {
              e.preventDefault();
              try {
                await apiFetch(`/api/collective-reads/${encodeURIComponent(readId)}/topics/${encodeURIComponent(tp.id)}/posts`, {
                  method: "POST",
                  body: { content: rInp.value.trim(), is_spoiler: false },
                });
                showToast("Resposta enviada");
                paint();
              } catch (err) {
                showToast(err.message || "Falha ao responder");
              }
            });
            postsWrap.appendChild(rForm);
          }
        } catch (err) {
          postsWrap.appendChild(createErrorState({ title: "Erro ao carregar respostas", description: err.message }));
        }
        card.appendChild(postsWrap);
      }

      host.appendChild(card);
    }
  }

  async function paintGoals(host, isReadOnly) {
    host.appendChild(createLoadingState("Carregando metas voluntárias..."));
    const res = await apiFetch(`/api/collective-reads/${encodeURIComponent(readId)}/goals`);
    const goals = res.goals || [];
    host.innerHTML = "";

    if (goals.length === 0) {
      host.appendChild(
        createEmptyState({
          title: "Nenhuma meta cadastrada",
          description: "As metas coletivas são sempre voluntárias e nunca sincronizam seu progresso privado automaticamente.",
        })
      );
      return;
    }

    const grid = document.createElement("div");
    grid.className = "v2-editorial-grid";
    for (const g of goals) {
      const card = document.createElement("article");
      card.className = "v2-editorial-card";
      const t = document.createElement("h3");
      t.className = "v2-editorial-card-title";
      t.textContent = g.title;
      const m = document.createElement("div");
      m.className = "v2-editorial-card-meta";
      m.textContent = [g.chapter_ref || null, g.target_page ? `Até pág. ${g.target_page}` : null, g.target_date || null].filter(Boolean).join(" · ");
      card.append(t, m);
      if (!isReadOnly) {
        const done = g.my_status === "completed";
        card.appendChild(
          createButton({
            label: done ? "Concluída ✓" : "Marcar como concluída (voluntário)",
            variant: done ? "primary" : "secondary",
            size: "sm",
            onClick: async () => {
              try {
                await apiFetch(`/api/collective-reads/${encodeURIComponent(readId)}/goals/${encodeURIComponent(g.id)}/progress`, {
                  method: "PUT",
                  body: { status: done ? "in_progress" : "completed" },
                });
                showToast("Progresso voluntário atualizado");
                paint();
              } catch (err) {
                showToast(err.message || "Falha ao atualizar meta");
              }
            },
          })
        );
      }
      grid.appendChild(card);
    }
    host.appendChild(grid);
  }

  async function paintQuotes(host, isReadOnly) {
    host.appendChild(createLoadingState("Carregando citações compartilhadas..."));
    const res = await apiFetch(`/api/collective-reads/${encodeURIComponent(readId)}/quotes`);
    const quotes = res.quotes || [];
    host.innerHTML = "";

    if (!isReadOnly) {
      const form = document.createElement("form");
      form.className = "v2-form-card";
      const fQ = document.createElement("div");
      fQ.className = "v2-field";
      const lQ = document.createElement("label");
      lQ.htmlFor = "v2-cq-text";
      lQ.textContent = "Compartilhar citação (voluntário)";
      const iQ = document.createElement("textarea");
      iQ.id = "v2-cq-text";
      iQ.className = "v2-textarea";
      iQ.placeholder = "Trecho da obra que deseja compartilhar com o clube...";
      iQ.required = true;
      fQ.append(lQ, iQ);

      form.append(fQ, createButton({ label: "Publicar citação", variant: "primary", type: "submit" }));
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          await apiFetch(`/api/collective-reads/${encodeURIComponent(readId)}/quotes`, {
            method: "POST",
            body: { quote_text: iQ.value.trim(), is_spoiler: false },
          });
          showToast("Citação compartilhada");
          paint();
        } catch (err) {
          showToast(err.message || "Falha ao compartilhar citação");
        }
      });
      host.appendChild(form);
    }

    if (quotes.length === 0) {
      host.appendChild(createEmptyState({ title: "Sem citações ainda", description: "Compartilhe voluntariamente um trecho marcante acima." }));
      return;
    }

    const grid = document.createElement("div");
    grid.className = "v2-editorial-grid";
    for (const q of quotes) {
      const card = document.createElement("article");
      card.className = "v2-editorial-card";
      const m = document.createElement("div");
      m.className = "v2-editorial-card-meta";
      m.textContent = [q.author_display_name || q.author_username || "Leitor", q.page_number ? `Pág. ${q.page_number}` : null].filter(Boolean).join(" · ");
      const bq = document.createElement("blockquote");
      bq.className = "v2-notebook-quote";
      bq.textContent = q.quote_text || "";
      card.append(m, bq);
      if (q.comment_text) {
        const p = document.createElement("p");
        p.className = "v2-editorial-copy";
        p.style.margin = "0";
        p.textContent = q.comment_text;
        card.appendChild(p);
      }
      grid.appendChild(card);
    }
    host.appendChild(grid);
  }

  await paint();
}
