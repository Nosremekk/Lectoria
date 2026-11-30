/**
 * View dedicada da Página Bibliográfica da Obra (`/book/:id`) — Fase 13.6.
 * Distingue claramente Obra, Edição e Arquivo físico, preserva progresso e
 * anotações por arquivo e integra ações pessoais (Favorito, Quero ler, Coleções).
 */
import { apiFetch } from "../core/http.js";
import {
  createButton,
  createErrorState,
  createLoadingState,
  createProgressBar,
  createSectionHeader,
  showToast,
} from "../components/ui.js";

const ROLE_LABELS = Object.freeze({
  author: "",
  coauthor: "coautor",
  translator: "trad.",
  editor: "ed.",
  organizer: "org.",
  illustrator: "ilus.",
  contributor: "colab.",
});

const DOC_KIND_LABELS = Object.freeze({
  book: "Livro",
  academic_paper: "Artigo acadêmico",
  handout: "Apostila / Material de estudo",
  technical_doc: "Documentação técnica",
  scanned: "Documento digitalizado",
  anthology: "Antologia / Coletânea",
  other: "Documento",
});

function parseSynopsisParagraphs(raw) {
  if (!raw || !String(raw).trim()) return [];
  let text = String(raw);
  if (/<\/?[a-z][\s\S]*?>/i.test(text)) {
    text = text
      .replace(/<\s*(?:script|style)[^>]*>[\s\S]*?<\s*\/\s*(?:script|style)\s*>/gi, "")
      .replace(/<\s*br\s*\/?>/gi, "\n")
      .replace(/<\s*\/?\s*(?:p|div|li|hr|h[1-6]|blockquote)[^>]*>/gi, "\n\n")
      .replace(/<[^>]+>/g, " ");
  }
  const entities = { "&nbsp;": " ", "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'", "&apos;": "'" };
  text = text.replace(/&(nbsp|amp|lt|gt|quot|#39|apos);/gi, (m) => entities[m.toLowerCase()] || m);
  return text
    .split(/\n{2,}/)
    .map((part) => part.replace(/\s+/g, " ").trim())
    .filter(Boolean);
}

const LANG_LABELS = Object.freeze({
  pt: "Português",
  por: "Português",
  en: "Inglês",
  eng: "Inglês",
  es: "Espanhol",
  spa: "Espanhol",
  fr: "Francês",
  fre: "Francês",
  de: "Alemão",
  ger: "Alemão",
  it: "Italiano",
  la: "Latim",
});

function plural(n, singular, pluralForm) {
  const num = Number(n || 0);
  return `${num} ${num === 1 ? singular : pluralForm}`;
}

function formatSize(bytes) {
  const b = Number(bytes || 0);
  if (b <= 0) return "";
  if (b < 1024 * 1024) return `${Math.max(1, Math.round(b / 1024))} KB`;
  return `${(b / (1024 * 1024)).toFixed(2)} MB`;
}

function formatLanguage(code) {
  if (!code) return "";
  const norm = String(code).trim().toLowerCase();
  return LANG_LABELS[norm] || LANG_LABELS[norm.slice(0, 2)] || norm.toUpperCase();
}

export async function renderWorkDetailView(main, ctx) {
  const idParam = ctx.params.id;
  main.innerHTML = "";
  const loading = createLoadingState("Carregando página da obra...");
  main.appendChild(loading);

  let work = null;
  let requestedBookId = null;
  try {
    try {
      const assoc = await apiFetch(`/api/v2/books/${encodeURIComponent(idParam)}/association`, { signal: ctx.signal });
      work = assoc && assoc.work;
      requestedBookId = assoc && assoc.book_id;
    } catch {
      work = await apiFetch(`/api/v2/works/${encodeURIComponent(idParam)}`, { signal: ctx.signal });
    }
  } catch (err) {
    if (ctx.signal.aborted) return;
    loading.remove();
    main.appendChild(createErrorState({
      title: "Obra não encontrada",
      description: err.message || "Este documento não está disponível para sua conta.",
      onRetry: () => renderWorkDetailView(main, ctx),
    }));
    return;
  }

  if (ctx.signal.aborted) return;
  loading.remove();
  if (!work) {
    main.appendChild(createErrorState({
      title: "Obra não encontrada",
      description: "Nenhum arquivo autorizado foi encontrado para esta obra.",
    }));
    return;
  }

  const editions = Array.isArray(work.editions) ? work.editions : [];
  const personal = work.personal || {};
  let isFavorite = Boolean(personal.is_favorite);
  let wantToRead = Boolean(personal.want_to_read);
  const collections = Array.isArray(personal.collections) ? personal.collections.map((c) => ({ ...c })) : [];

  // Seleciona edição e arquivo inicial: prioriza o book_id da URL, depois o arquivo com leitura ativa
  const preferredBookId = requestedBookId || personal.active_book_id || work.primary_book_id;
  let selectedEditionIdx = 0;
  let selectedBookId = preferredBookId;
  for (let i = 0; i < editions.length; i++) {
    if ((editions[i].files || []).some((f) => f.id === preferredBookId)) {
      selectedEditionIdx = i;
      break;
    }
  }
  if (!selectedBookId && editions[0] && editions[0].files && editions[0].files[0]) {
    selectedBookId = editions[0].files[0].id;
  }

  let collectionsOpen = false;

  const findSelectedFile = () => {
    for (const ed of editions) {
      const match = (ed.files || []).find((f) => f.id === selectedBookId);
      if (match) return { edition: ed, file: match };
    }
    const ed0 = editions[selectedEditionIdx] || editions[0] || null;
    const f0 = ed0 && ed0.files && ed0.files[0] ? ed0.files[0] : null;
    return { edition: ed0, file: f0 };
  };

  const render = () => {
    main.innerHTML = "";
    const { edition: activeEdition, file: activeFile } = findSelectedFile();
    const targetBookId = (activeFile && activeFile.id) || work.primary_book_id || idParam;

    // 1. Breadcrumb sóbrio de retorno
    const navBar = document.createElement("div");
    navBar.className = "v2-work-breadcrumb";
    const backBtn = createButton({
      label: "← Voltar ao catálogo",
      variant: "ghost",
      onClick: () => (window.history.length > 1 ? window.history.back() : ctx.navigate("/libraries")),
    });
    backBtn.style.paddingLeft = "0";
    navBar.appendChild(backBtn);
    main.appendChild(navBar);

    // 2. Hero bibliográfico (capa 2:3 à esquerda + dados da obra e ações à direita)
    const hero = document.createElement("section");
    hero.className = "v2-work-hero";
    hero.setAttribute("aria-label", "Informações principais da obra");

    const coverFrame = document.createElement("div");
    coverFrame.className = "v2-work-cover-frame";
    const coverImg = document.createElement("img");
    coverImg.src = `/api/books/${encodeURIComponent(targetBookId)}/cover?variant=detail`;
    coverImg.alt = `Capa de ${work.title || "obra"}`;
    coverImg.decoding = "async";
    coverFrame.appendChild(coverImg);

    const heroBody = document.createElement("div");
    heroBody.className = "v2-work-hero-body";

    // Série e volume (se pertencente a uma série)
    if (work.series_id && work.series_name) {
      const seriesLink = document.createElement("a");
      seriesLink.href = `/series/${encodeURIComponent(work.series_id)}`;
      seriesLink.className = "v2-work-tag-link";
      seriesLink.style.alignSelf = "flex-start";
      const volText = work.volume_label || (work.series_index != null ? `Vol. ${work.series_index}` : "");
      seriesLink.textContent = volText ? `${work.series_name} · ${volText}` : work.series_name;
      heroBody.appendChild(seriesLink);
    }

    const titleEl = document.createElement("h1");
    titleEl.className = "v2-work-title";
    titleEl.textContent = work.title || "Sem título";
    heroBody.appendChild(titleEl);

    const subtitleText = (activeEdition && activeEdition.subtitle) || work.subtitle;
    if (subtitleText) {
      const subEl = document.createElement("p");
      subEl.className = "v2-work-subtitle";
      subEl.textContent = subtitleText;
      heroBody.appendChild(subEl);
    }

    // Autores navegáveis com papéis
    const authorsWrap = document.createElement("div");
    authorsWrap.className = "v2-work-authors";
    const authors = Array.isArray(work.authors) ? work.authors : [];
    if (authors.length > 0) {
      authors.forEach((a, idx) => {
        const span = document.createElement("span");
        const link = document.createElement("a");
        link.className = "v2-work-author-link";
        link.href = `/author/${encodeURIComponent(a.id)}`;
        link.textContent = a.name;
        span.appendChild(link);
        const roleLabel = ROLE_LABELS[a.role];
        if (roleLabel) {
          const r = document.createElement("span");
          r.className = "v2-work-author-role";
          r.textContent = `(${roleLabel})`;
          span.appendChild(r);
        }
        if (idx < authors.length - 1) {
          span.appendChild(document.createTextNode(","));
        }
        authorsWrap.appendChild(span);
      });
    } else {
      const noAuthor = document.createElement("span");
      noAuthor.className = "v2-page-subtitle";
      noAuthor.textContent = "Autoria não informada nos metadados";
      authorsWrap.appendChild(noAuthor);
    }
    heroBody.appendChild(authorsWrap);

    // Categorias e subcategorias clicáveis
    const categories = Array.isArray(work.categories) ? work.categories : [];
    if (categories.length > 0) {
      const catRow = document.createElement("div");
      catRow.className = "v2-work-categories";
      for (const c of categories) {
        const catLink = document.createElement("a");
        catLink.className = "v2-work-tag-link";
        catLink.href = `/libraries?category_id=${encodeURIComponent(c.category_id)}`;
        catLink.textContent = c.category_name;
        catRow.appendChild(catLink);

        if (c.subcategory_id && c.subcategory_name) {
          const subLink = document.createElement("a");
          subLink.className = "v2-work-tag-link";
          subLink.href = `/libraries?category_id=${encodeURIComponent(c.category_id)}&subcategory_id=${encodeURIComponent(c.subcategory_id)}`;
          subLink.textContent = `${c.category_name} › ${c.subcategory_name}`;
          catRow.appendChild(subLink);
        }
      }
      heroBody.appendChild(catRow);
    }

    // Progresso individual real (oculto se nunca iniciado e sem anotações)
    const filePct = Number((activeFile && activeFile.progress_percent) || personal.progress_percent || 0);
    const fileCurPage = Number((activeFile && activeFile.current_page) || personal.current_page || 0);
    const filePages = Number((activeFile && activeFile.page_count) || personal.page_count || 0);
    const fileCompleted = Boolean((activeFile && activeFile.is_completed) || personal.is_completed);
    const hasProgress = filePct > 0 || fileCurPage > 0 || fileCompleted;
    const totalMarks = (personal.highlights_total || 0) + (personal.notes_total || 0) + (personal.bookmarks_total || 0);

    if (hasProgress || totalMarks > 0) {
      const progCard = document.createElement("div");
      progCard.className = "v2-work-progress-card";
      if (hasProgress) {
        progCard.appendChild(createProgressBar(filePct));
      }
      const meta = document.createElement("div");
      meta.className = "v2-work-progress-meta";
      const leftTxt = document.createElement("span");
      if (fileCompleted) {
        leftTxt.textContent = "Leitura concluída";
      } else if (hasProgress) {
        leftTxt.textContent = fileCurPage > 0 && filePages > 0
          ? `Página ${fileCurPage} de ${filePages} (${Math.round(filePct)}%)`
          : `${Math.round(filePct)}% concluído`;
      } else {
        leftTxt.textContent = "Anotações pessoais vinculadas a este arquivo";
      }
      meta.appendChild(leftTxt);

      if (totalMarks > 0) {
        const rightTxt = document.createElement("span");
        const parts = [];
        if (personal.highlights_total) parts.push(plural(personal.highlights_total, "destaque", "destaques"));
        if (personal.notes_total) parts.push(plural(personal.notes_total, "nota", "notas"));
        if (personal.bookmarks_total) parts.push(plural(personal.bookmarks_total, "marcador", "marcadores"));
        rightTxt.textContent = parts.join(" · ");
        meta.appendChild(rightTxt);
      }
      progCard.appendChild(meta);
      heroBody.appendChild(progCard);
    }

    // Ações principais e pessoais
    const actionsRow = document.createElement("div");
    actionsRow.className = "v2-work-actions";

    const readLabel = fileCompleted
      ? "Reler obra"
      : (hasProgress ? "Continuar leitura" : "Ler agora");

    actionsRow.appendChild(createButton({
      label: readLabel,
      variant: "primary",
      onClick: () => window.location.assign(`/reader/${encodeURIComponent(targetBookId)}`),
    }));

    actionsRow.appendChild(createButton({
      label: isFavorite ? "Favorito ✓" : "Favoritar",
      variant: isFavorite ? "primary" : "secondary",
      onClick: async () => {
        try {
          await apiFetch(`/api/books/${encodeURIComponent(targetBookId)}/reviews/me`, {
            method: "PUT",
            body: { is_favorite: !isFavorite },
          });
          isFavorite = !isFavorite;
          showToast(isFavorite ? "Adicionado aos favoritos" : "Removido dos favoritos");
          render();
        } catch (err) {
          showToast(err.message || "Não foi possível atualizar favorito");
        }
      },
    }));

    actionsRow.appendChild(createButton({
      label: wantToRead ? "Em Quero ler ✓" : "Quero ler",
      variant: wantToRead ? "primary" : "secondary",
      onClick: async () => {
        try {
          await apiFetch(`/api/books/${encodeURIComponent(targetBookId)}/reviews/me`, {
            method: "PUT",
            body: { want_to_read: !wantToRead },
          });
          wantToRead = !wantToRead;
          showToast(wantToRead ? "Adicionado a Quero ler" : "Removido de Quero ler");
          render();
        } catch (err) {
          showToast(err.message || "Não foi possível atualizar Quero ler");
        }
      },
    }));

    actionsRow.appendChild(createButton({
      label: collectionsOpen ? "Fechar coleções" : "Coleções",
      variant: "secondary",
      onClick: () => {
        collectionsOpen = !collectionsOpen;
        render();
      },
    }));

    actionsRow.appendChild(createButton({
      label: "Baixar original",
      variant: "secondary",
      onClick: () => window.location.assign(`/api/books/${encodeURIComponent(targetBookId)}/download`),
    }));

    heroBody.appendChild(actionsRow);

    // Painel inline de coleções pessoais
    if (collectionsOpen) {
      const colPanel = document.createElement("div");
      colPanel.className = "v2-collections-panel";
      colPanel.setAttribute("role", "region");
      colPanel.setAttribute("aria-label", "Gerenciar coleções pessoais");

      if (collections.length === 0) {
        const emptyCol = document.createElement("p");
        emptyCol.className = "v2-page-subtitle";
        emptyCol.style.margin = "0";
        emptyCol.textContent = "Você ainda não criou coleções pessoais.";
        colPanel.appendChild(emptyCol);
        colPanel.appendChild(createButton({
          label: "Abrir Coleções",
          variant: "secondary",
          onClick: () => ctx.navigate("/me/collections"),
        }));
      } else {
        for (const col of collections) {
          const lbl = document.createElement("label");
          lbl.className = "v2-collection-check";
          const cb = document.createElement("input");
          cb.type = "checkbox";
          cb.checked = Boolean(col.contains_book);
          cb.addEventListener("change", async () => {
            try {
              if (cb.checked) {
                await apiFetch(`/api/collections/${encodeURIComponent(col.id)}/books`, {
                  method: "POST",
                  body: { book_id: targetBookId },
                });
                col.contains_book = true;
                showToast(`Adicionado à coleção "${col.name}"`);
              } else {
                await apiFetch(`/api/collections/${encodeURIComponent(col.id)}/books/${encodeURIComponent(targetBookId)}`, {
                  method: "DELETE",
                });
                col.contains_book = false;
                showToast(`Removido da coleção "${col.name}"`);
              }
            } catch (err) {
              cb.checked = !cb.checked;
              showToast(err.message || "Falha ao atualizar coleção");
            }
          });
          lbl.append(cb, document.createTextNode(col.name));
          colPanel.appendChild(lbl);
        }
      }
      heroBody.appendChild(colPanel);
    }

    hero.append(coverFrame, heroBody);
    main.appendChild(hero);

    // 3. Seções inferiores: Descrição, Ficha Bibliográfica, Edições & Arquivos, Série & Volumes
    const sections = document.createElement("div");
    sections.className = "v2-work-sections";

    // 3.1 Descrição bibliográfica
    const descSec = document.createElement("section");
    descSec.appendChild(createSectionHeader({ title: "Sobre a obra" }));
    const descBox = document.createElement("div");
    descBox.className = "v2-edition-box";
    const synopsisParagraphs = parseSynopsisParagraphs(work.synopsis);
    if (synopsisParagraphs.length > 0) {
      synopsisParagraphs.forEach((paraText, idx) => {
        const p = document.createElement("p");
        p.className = "v2-editorial-copy";
        p.style.margin = idx === 0 ? "0" : "0.75rem 0 0";
        p.textContent = paraText;
        descBox.appendChild(p);
      });
    } else {
      const emptyDesc = document.createElement("p");
      emptyDesc.className = "v2-page-subtitle";
      emptyDesc.style.margin = "0";
      emptyDesc.textContent = "Nenhuma descrição bibliográfica registrada para esta obra.";
      descBox.appendChild(emptyDesc);
    }
    descSec.appendChild(descBox);
    sections.appendChild(descSec);

    // 3.2 Informações bibliográficas disponíveis (somente campos preenchidos)
    const metaFields = [];
    const langDisplay = formatLanguage((activeEdition && activeEdition.language) || work.original_language);
    if (langDisplay) metaFields.push(["Idioma", langDisplay]);
    if (activeEdition && activeEdition.publisher_name) metaFields.push(["Editora", activeEdition.publisher_name]);
    if (activeEdition && activeEdition.publish_year) metaFields.push(["Ano", String(activeEdition.publish_year)]);
    if (activeEdition && activeEdition.edition_label) metaFields.push(["Edição", activeEdition.edition_label]);
    if (activeEdition && activeEdition.isbn13) metaFields.push(["ISBN-13", activeEdition.isbn13]);
    else if (activeEdition && activeEdition.isbn10) metaFields.push(["ISBN-10", activeEdition.isbn10]);
    if (activeEdition && activeEdition.translator_names) metaFields.push(["Tradução", activeEdition.translator_names]);
    if (work.original_title && work.original_title !== work.title) metaFields.push(["Título original", work.original_title]);
    if (work.document_kind && DOC_KIND_LABELS[work.document_kind]) metaFields.push(["Tipo", DOC_KIND_LABELS[work.document_kind]]);

    if (metaFields.length > 0) {
      const metaSec = document.createElement("section");
      metaSec.appendChild(createSectionHeader({ title: "Ficha bibliográfica" }));
      const grid = document.createElement("div");
      grid.className = "v2-work-meta-grid";
      for (const [label, value] of metaFields) {
        const item = document.createElement("div");
        item.className = "v2-work-meta-item";
        const k = document.createElement("span");
        k.className = "v2-label";
        k.textContent = label;
        const v = document.createElement("span");
        v.className = "v2-work-meta-value";
        v.textContent = value;
        item.append(k, v);
        grid.appendChild(item);
      }
      metaSec.appendChild(grid);
      sections.appendChild(metaSec);
    }

    // 3.3 Edições e arquivos físicos (distinção clara Obra -> Edição -> Arquivo)
    const edSec = document.createElement("section");
    edSec.appendChild(createSectionHeader({
      title: `Edições e arquivos (${plural(work.edition_count || editions.length, "edição", "edições")} · ${plural(work.file_count || 0, "arquivo", "arquivos")})`,
    }));

    if (editions.length > 1) {
      const selector = document.createElement("div");
      selector.className = "v2-edition-selector";
      selector.setAttribute("role", "tablist");
      selector.setAttribute("aria-label", "Selecionar edição");
      editions.forEach((ed, idx) => {
        const edLabel = [
          ed.edition_label || `Edição ${idx + 1}`,
          ed.publish_year ? `(${ed.publish_year})` : "",
          ed.language ? `[${ed.language.toUpperCase()}]` : "",
        ].filter(Boolean).join(" ");
        const btn = createButton({
          label: edLabel,
          variant: idx === selectedEditionIdx ? "primary" : "secondary",
          onClick: () => {
            selectedEditionIdx = idx;
            const firstFile = ed.files && ed.files[0];
            if (firstFile) selectedBookId = firstFile.id;
            render();
          },
        });
        btn.setAttribute("role", "tab");
        btn.setAttribute("aria-selected", String(idx === selectedEditionIdx));
        selector.appendChild(btn);
      });
      edSec.appendChild(selector);
    }

    if (activeEdition) {
      const edBox = document.createElement("div");
      edBox.className = "v2-edition-box";

      const edHeading = document.createElement("div");
      edHeading.className = "v2-row";
      edHeading.style.justifyContent = "space-between";
      edHeading.style.flexWrap = "wrap";
      const edTitle = document.createElement("strong");
      edTitle.textContent = [
        activeEdition.title || work.title,
        activeEdition.edition_label || "",
        activeEdition.publish_year ? `(${activeEdition.publish_year})` : "",
      ].filter(Boolean).join(" ");
      edHeading.appendChild(edTitle);
      edBox.appendChild(edHeading);

      const files = Array.isArray(activeEdition.files) ? activeEdition.files : [];
      for (const f of files) {
        const fRow = document.createElement("div");
        fRow.className = `v2-file-row${f.id === targetBookId ? " is-selected" : ""}`;

        const info = document.createElement("div");
        info.className = "v2-file-info";
        const fname = document.createElement("span");
        fname.className = "v2-file-name";
        fname.textContent = `${(f.format || "").toUpperCase()} · ${f.filename || f.id}`;

        const subParts = [];
        const sz = formatSize(f.filesize);
        if (sz) subParts.push(sz);
        if (f.page_count > 0) subParts.push(plural(f.page_count, "página", "páginas"));
        if (f.is_completed) subParts.push("Concluído");
        else if (f.progress_percent > 0) subParts.push(`${Math.round(f.progress_percent)}% lido`);
        const fMarks = (f.highlights_count || 0) + (f.notes_count || 0) + (f.bookmarks_count || 0);
        if (fMarks > 0) subParts.push(plural(fMarks, "marcação", "marcações"));

        const fsub = document.createElement("span");
        fsub.className = "v2-file-sub";
        fsub.textContent = subParts.join(" · ") || "Arquivo físico disponível";
        info.append(fname, fsub);

        const acts = document.createElement("div");
        acts.className = "v2-row";
        acts.style.gap = "0.4rem";
        if (files.length > 1 && f.id !== targetBookId) {
          acts.appendChild(createButton({
            label: "Selecionar",
            variant: "ghost",
            onClick: () => {
              selectedBookId = f.id;
              render();
            },
          }));
        }
        acts.appendChild(createButton({
          label: f.progress_percent > 0 && !f.is_completed ? "Continuar" : "Ler",
          variant: "primary",
          onClick: () => window.location.assign(`/reader/${encodeURIComponent(f.id)}`),
        }));
        acts.appendChild(createButton({
          label: "Baixar",
          variant: "secondary",
          onClick: () => window.location.assign(`/api/books/${encodeURIComponent(f.id)}/download`),
        }));

        fRow.append(info, acts);
        edBox.appendChild(fRow);
      }

      edSec.appendChild(edBox);
    }
    sections.appendChild(edSec);

    // 3.4 Série e navegação entre volumes (quando há >= 2 volumes autorizados)
    const seriesVols = Array.isArray(work.series_volumes) ? work.series_volumes : [];
    if (seriesVols.length >= 2) {
      const sSec = document.createElement("section");
      const curIdx = seriesVols.findIndex((v) => v.is_current);
      const prevVol = curIdx > 0 ? seriesVols[curIdx - 1] : null;
      const nextVol = curIdx >= 0 && curIdx < seriesVols.length - 1 ? seriesVols[curIdx + 1] : null;

      sSec.appendChild(createSectionHeader({
        title: `Série: ${work.series_name || "Volumes"}`,
        actionLabel: "Ver série completa",
        actionHref: `/series/${encodeURIComponent(work.series_id)}`,
      }));

      if (prevVol || nextVol) {
        const navRow = document.createElement("div");
        navRow.className = "v2-row";
        navRow.style.justifyContent = "space-between";
        navRow.style.flexWrap = "wrap";
        navRow.style.gap = "0.5rem";
        navRow.style.marginBottom = "0.75rem";
        if (prevVol) {
          navRow.appendChild(createButton({
            label: `← Anterior: ${prevVol.volume_label || prevVol.title}`,
            variant: "secondary",
            onClick: () => ctx.navigate(`/book/${encodeURIComponent(prevVol.primary_book_id)}`),
          }));
        } else {
          navRow.appendChild(document.createElement("span"));
        }
        if (nextVol) {
          navRow.appendChild(createButton({
            label: `Próximo: ${nextVol.volume_label || nextVol.title} →`,
            variant: "secondary",
            onClick: () => ctx.navigate(`/book/${encodeURIComponent(nextVol.primary_book_id)}`),
          }));
        }
        sSec.appendChild(navRow);
      }

      const vGrid = document.createElement("div");
      vGrid.className = "v2-series-volumes-grid";
      for (const v of seriesVols) {
        const a = document.createElement("a");
        a.className = `v2-series-vol-card${v.is_current ? " is-current" : ""}`;
        a.href = `/book/${encodeURIComponent(v.primary_book_id)}`;
        if (v.is_current) a.setAttribute("aria-current", "page");
        const k = document.createElement("span");
        k.className = "v2-label";
        k.textContent = v.volume_label || (v.series_index != null ? `Volume ${v.series_index}` : "Volume");
        const t = document.createElement("span");
        t.className = "v2-entity-card-title";
        t.textContent = v.title;
        a.append(k, t);
        vGrid.appendChild(a);
      }
      sSec.appendChild(vGrid);
      sections.appendChild(sSec);
    }

    main.appendChild(sections);
  };

  render();
}
