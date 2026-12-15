/**
 * Lectoria Fase 13.9 — Aprimoramentos Editoriais do Leitor Unificado (PDF e EPUB)
 * - Popover Editorial Único (Claro / Sépia / Escuro + Atenuação Noturna da Folha PDF)
 * - Modo Foco (toque central) e compatibilidade com zoom nativo (window.visualViewport)
 * - Rodapé mínimo integrado com trilho terracota e marcadores clicáveis
 * - Sumário real do PDF (pdfDoc.getOutline)
 * - Busca textual no EPUB (epubBook.spine)
 * - Modo Caneta: desfazer traço (#btn-draw-undo), fechar (#btn-draw-close) e auto-ativação por pointerType === 'pen'
 */
(function () {
  "use strict";

  const body = document.body;
  const html = document.documentElement;
  const btnAppearance = document.getElementById("btn-reader-appearance");
  const popover = document.getElementById("reader-appearance-popover");
  const btnMore = document.getElementById("btn-reader-more");
  const morePopover = document.getElementById("reader-more-popover");
  const btnMobileTheme = document.getElementById("btn-reader-theme-mobile");
  const btnMobileSearchTop = document.getElementById("btn-mobile-search-top");
  const btnMobilePenTop = document.getElementById("btn-mobile-pen-top");
  const themeSeg = document.getElementById("r-theme-seg");
  const btnNightDim = document.getElementById("btn-pdf-night-dim");
  const dimLevelSeg = document.getElementById("r-pdf-dim-level");
  const nightDimRow = document.getElementById("r-pdf-night-dim-row");
  const btnFocusToggle = document.getElementById("btn-toggle-focus-mode");
  const btnPdfOutline = document.getElementById("btn-pdf-outline");
  const btnDrawUndo = document.getElementById("btn-draw-undo");
  const btnDrawClose = document.getElementById("btn-draw-close");
  const footerTrack = document.getElementById("reader-footer-track");
  const footerFill = document.getElementById("reader-footer-fill");
  const footerMarkers = document.getElementById("reader-footer-markers");
  const footerPos = document.getElementById("reader-footer-pos");
  const footerStatus = document.getElementById("reader-footer-status");
  const chapterLabel = document.getElementById("reader-chapter-label");
  const viewportEl = document.getElementById("reader-viewport");

  // 1. Temas (Claro / Sépia / Escuro) e Atenuação Noturna da Folha PDF
  function syncThemeButtons(theme) {
    if (!themeSeg) return;
    themeSeg.querySelectorAll("[data-reader-theme-opt]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-reader-theme-opt") === theme);
    });
  }

  function applyReaderTheme(theme) {
    if (!theme || !["light", "sepia", "dark"].includes(theme)) return;
    html.setAttribute("data-theme", theme);
    try { localStorage.setItem("lectoria_theme", theme); } catch (_) {}
    syncThemeButtons(theme);
    const api = window.__lectoriaReader;
    if (api && api.getFormat() === "epub" && api.getEpubRendition && api.getEpubRendition()) {
      try {
        const rend = api.getEpubRendition();
        if (rend.themes && typeof rend.themes.select === "function") {
          rend.themes.select(theme);
        }
      } catch (_) {}
    }
  }

  const initialTheme = html.getAttribute("data-theme") || "dark";
  syncThemeButtons(initialTheme);

  if (themeSeg) {
    themeSeg.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-reader-theme-opt]");
      if (!btn) return;
      applyReaderTheme(btn.getAttribute("data-reader-theme-opt"));
    });
  }

  function setNightDim(enabled) {
    body.classList.toggle("pdf-night-dim", enabled);
    try { localStorage.setItem("lectoria_pdf_night_dim", enabled ? "1" : "0"); } catch (_) {}
    if (btnNightDim) {
      btnNightDim.classList.toggle("active", enabled);
      btnNightDim.setAttribute("aria-pressed", enabled ? "true" : "false");
      btnNightDim.textContent = enabled ? "Ativa" : "Desativada";
    }
  }

  try {
    const savedDim = localStorage.getItem("lectoria_pdf_night_dim");
    setNightDim(savedDim === null ? true : savedDim === "1");
  } catch (_) {
    setNightDim(true);
  }

  if (btnNightDim) {
    btnNightDim.addEventListener("click", () => {
      setNightDim(!body.classList.contains("pdf-night-dim"));
    });
  }

  function applyPdfDimLevel(level) {
    const valid = ["soft", "medium", "high"].includes(level) ? level : "medium";
    body.setAttribute("data-pdf-dim", valid);
    try { localStorage.setItem("lectoria_pdf_dim_level", valid); } catch (_) {}
    if (dimLevelSeg) {
      dimLevelSeg.querySelectorAll("[data-dim-level]").forEach((btn) => {
        btn.classList.toggle("active", btn.getAttribute("data-dim-level") === valid);
      });
    }
  }

  try {
    applyPdfDimLevel(localStorage.getItem("lectoria_pdf_dim_level") || "medium");
  } catch (_) {
    applyPdfDimLevel("medium");
  }

  if (dimLevelSeg) {
    dimLevelSeg.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-dim-level]");
      if (!btn) return;
      if (!body.classList.contains("pdf-night-dim")) setNightDim(true);
      applyPdfDimLevel(btn.getAttribute("data-dim-level"));
    });
  }

  // 2. Popovers Editoriais (Aparência + Mais Opções, mutuamente exclusivos)
  function closeAllPopovers() {
    if (popover) popover.classList.remove("open");
    if (btnAppearance) btnAppearance.setAttribute("aria-expanded", "false");
    if (morePopover) morePopover.classList.remove("open");
    if (btnMore) btnMore.setAttribute("aria-expanded", "false");
  }

  function togglePopover(targetPop, triggerBtn) {
    if (!targetPop) return;
    const willOpen = !targetPop.classList.contains("open");
    closeAllPopovers();
    targetPop.classList.toggle("open", willOpen);
    if (triggerBtn) triggerBtn.setAttribute("aria-expanded", willOpen ? "true" : "false");
  }

  if (btnAppearance && popover) {
    btnAppearance.addEventListener("click", (e) => {
      e.stopPropagation();
      togglePopover(popover, btnAppearance);
    });
  }
  if (btnMore && morePopover) {
    btnMore.addEventListener("click", (e) => {
      e.stopPropagation();
      togglePopover(morePopover, btnMore);
    });
  }
  if (btnMobileTheme && popover) {
    btnMobileTheme.addEventListener("click", (e) => {
      e.stopPropagation();
      e.stopImmediatePropagation();
      togglePopover(popover, btnMobileTheme);
    }, true);
  }
  if (btnMobileSearchTop) {
    btnMobileSearchTop.addEventListener("click", () => {
      const btnSearch = document.getElementById("btn-toggle-pdf-search");
      if (btnSearch) btnSearch.click();
    });
  }
  if (btnMobilePenTop) {
    btnMobilePenTop.addEventListener("click", () => {
      const btnDraw = document.getElementById("btn-tool-draw");
      if (btnDraw) btnDraw.click();
      const api = window.__lectoriaReader;
      btnMobilePenTop.classList.toggle("active", Boolean(api && api.getTool() === "draw"));
    });
  }

  document.addEventListener("click", (e) => {
    if (
      popover && popover.classList.contains("open") &&
      !popover.contains(e.target) &&
      (!btnAppearance || !btnAppearance.contains(e.target)) &&
      (!btnMobileTheme || !btnMobileTheme.contains(e.target))
    ) {
      popover.classList.remove("open");
      if (btnAppearance) btnAppearance.setAttribute("aria-expanded", "false");
    }
    if (
      morePopover && morePopover.classList.contains("open") &&
      !morePopover.contains(e.target) &&
      (!btnMore || !btnMore.contains(e.target))
    ) {
      morePopover.classList.remove("open");
      if (btnMore) btnMore.setAttribute("aria-expanded", "false");
    }
  });

  // Observa estado aberto do painel Caderno (#annotations-drawer) para impedir corte da #drawing-toolbar
  const annotationsDrawerEl = document.getElementById("annotations-drawer");
  if (annotationsDrawerEl) {
    const syncDrawerBodyClass = () => {
      const isOpen = annotationsDrawerEl.classList.contains("active") || annotationsDrawerEl.classList.contains("open");
      body.classList.toggle("is-drawer-open", isOpen);
    };
    syncDrawerBodyClass();
    new MutationObserver(syncDrawerBodyClass).observe(annotationsDrawerEl, {
      attributes: true,
      attributeFilter: ["class"],
    });
  }

  // 3. Modo Foco (toque central + botão) e compatibilidade com zoom nativo (visualViewport)
  function setFocusMode(enabled) {
    body.classList.toggle("is-focus-mode", enabled);
    if (btnFocusToggle) {
      btnFocusToggle.classList.toggle("active", enabled);
      btnFocusToggle.setAttribute("aria-pressed", enabled ? "true" : "false");
      btnFocusToggle.textContent = enabled ? "Ativo" : "Ativar";
    }
  }

  if (btnFocusToggle) {
    btnFocusToggle.addEventListener("click", () => {
      if (popover) popover.classList.remove("open");
      setFocusMode(!body.classList.contains("is-focus-mode"));
    });
  }

  // Toque/clique simples no centro da área de leitura alterna Modo Foco (sem conflitar com seleção ou desenho)
  if (viewportEl) {
    let downX = 0;
    let downY = 0;
    let downAt = 0;
    viewportEl.addEventListener("pointerdown", (e) => {
      // Auto-ativação do modo Caneta ao encostar stylus no PDF
      const api = window.__lectoriaReader;
      if (e.pointerType === "pen" && api && api.getFormat() === "pdf" && api.getTool() !== "draw") {
        api.setTool("draw");
        return;
      }
      downX = e.clientX;
      downY = e.clientY;
      downAt = Date.now();
    });

    viewportEl.addEventListener("pointerup", (e) => {
      if (e.pointerType === "pen") return;
      const api = window.__lectoriaReader;
      if (api && api.getTool() === "draw") return;
      if (e.target.closest("button, a, input, select, textarea, .highlight-box, .page-note-pin, .annotation-popover")) return;
      const sel = window.getSelection ? window.getSelection().toString().trim() : "";
      if (sel.length > 0) return;
      const dt = Date.now() - downAt;
      const dist = Math.hypot(e.clientX - downX, e.clientY - downY);
      if (dt < 260 && dist < 8) {
        const vw = window.innerWidth;
        if (e.clientX > vw * 0.22 && e.clientX < vw * 0.78) {
          setFocusMode(!body.classList.contains("is-focus-mode"));
        }
      }
    });
  }

  // Convivência com pinch-to-zoom nativo do navegador (visualViewport.scale > 1.05)
  if (window.visualViewport) {
    const onViewportChange = () => {
      const scale = window.visualViewport.scale || 1;
      body.classList.toggle("is-viewport-zoomed", scale > 1.05);
    };
    window.visualViewport.addEventListener("resize", onViewportChange);
    window.visualViewport.addEventListener("scroll", onViewportChange);
  }

  // 4. Botões Desfazer e Fechar na barra ancorada de Caneta
  if (btnDrawUndo) {
    btnDrawUndo.addEventListener("click", () => {
      const api = window.__lectoriaReader;
      if (api && typeof api.undoLastStroke === "function") {
        api.undoLastStroke();
      }
    });
  }
  if (btnDrawClose) {
    btnDrawClose.addEventListener("click", () => {
      const api = window.__lectoriaReader;
      if (api && typeof api.setTool === "function") {
        api.setTool("read");
      }
    });
  }
  document.addEventListener("keydown", (e) => {
    const api = window.__lectoriaReader;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && api && api.getTool() === "draw") {
      e.preventDefault();
      api.undoLastStroke();
    }
    if (e.key === "Escape") {
      const anyOpen = (popover && popover.classList.contains("open")) ||
        (morePopover && morePopover.classList.contains("open"));
      if (anyOpen) {
        e.stopImmediatePropagation();
        closeAllPopovers();
      }
    }
  }, true);

  // 5. Rodapé mínimo integrado: sincronização contínua de progresso + marcadores clicáveis
  function syncFooterProgress() {
    const api = window.__lectoriaReader;
    const fillLegacy = document.getElementById("reading-progress-fill");
    const saveLegacy = document.getElementById("save-indicator");
    const pctStr = fillLegacy ? fillLegacy.style.width : "0%";
    const pctVal = Math.max(0, Math.min(100, Math.round(parseFloat(pctStr) || 0)));

    if (footerFill) footerFill.style.width = `${pctVal}%`;
    if (footerTrack) footerTrack.setAttribute("aria-valuenow", String(pctVal));
    if (footerStatus && saveLegacy && saveLegacy.textContent) {
      footerStatus.textContent = saveLegacy.textContent.trim();
    }

    if (api && api.getFormat() === "epub") {
      const rawChap = chapterLabel && chapterLabel.textContent ? chapterLabel.textContent.replace(/^·\s*/, "").trim() : "";
      const chap = rawChap || "EPUB";
      const label = `${chap} · ${pctVal}%`;
      if (footerPos) footerPos.textContent = label;
      const mobileInd = document.getElementById("btn-mobile-page-indicator");
      if (mobileInd) mobileInd.textContent = label;
    } else if (api) {
      const cur = api.getCurrentPage() || 1;
      const tot = api.getTotalPages() || 1;
      if (footerPos) footerPos.textContent = `Pág. ${cur} de ${tot} · ${pctVal}%`;
    }
  }

  async function refreshFooterMarkers() {
    const api = window.__lectoriaReader;
    if (!api || !footerMarkers || api.getFormat() !== "pdf") return;
    const total = api.getTotalPages() || 0;
    if (total <= 1) return;
    try {
      const res = await fetch(`/api/books/${encodeURIComponent(api.getBookId())}/annotations?limit=200`);
      if (!res.ok) return;
      const data = await res.json();
      const pages = new Set();
      (data.highlights || []).forEach((h) => { if (h.page) pages.add(Number(h.page)); });
      (data.notes || []).forEach((n) => { if (n.page) pages.add(Number(n.page)); });
      (data.drawings || []).forEach((d) => { if (d.page) pages.add(Number(d.page)); });
      (data.bookmarks || []).forEach((b) => { if (b.page) pages.add(Number(b.page)); });
      footerMarkers.innerHTML = "";
      Array.from(pages).sort((a, b) => a - b).forEach((p) => {
        if (p < 1 || p > total) return;
        const pct = ((p - 1) / Math.max(1, total - 1)) * 100;
        const mark = document.createElement("button");
        mark.type = "button";
        mark.className = "reader-footer-marker";
        mark.style.left = `${pct.toFixed(2)}%`;
        mark.title = `Ir para página anotada ${p}`;
        mark.setAttribute("aria-label", `Ir para página anotada ${p}`);
        mark.addEventListener("click", (ev) => {
          ev.stopPropagation();
          api.goToPage(p);
        });
        footerMarkers.appendChild(mark);
      });
    } catch (_) {}
  }

  if (footerTrack) {
    footerTrack.addEventListener("click", (e) => {
      const api = window.__lectoriaReader;
      if (!api || api.getFormat() !== "pdf") return;
      const total = api.getTotalPages() || 1;
      if (total <= 1) return;
      const rect = footerTrack.getBoundingClientRect();
      const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / Math.max(1, rect.width)));
      const targetPage = Math.max(1, Math.min(total, Math.round(ratio * (total - 1)) + 1));
      api.goToPage(targetPage);
    });
  }

  // 6. Sumário Real do PDF via pdfDoc.getOutline()
  async function initPdfOutline(pdfDoc, api) {
    if (!pdfDoc || !btnPdfOutline) return;
    try {
      const outline = await pdfDoc.getOutline();
      if (!outline || outline.length === 0) return;
      btnPdfOutline.style.display = "inline-flex";
      btnPdfOutline.addEventListener("click", () => {
        const tocDrawer = document.getElementById("toc-drawer");
        const tocList = document.getElementById("toc-list");
        if (!tocDrawer || !tocList) return;
        tocList.innerHTML = "";
        const renderNodes = (items, depth) => {
          items.forEach((item) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "toc-item-btn";
            btn.style.cssText = `display:block;width:100%;text-align:left;padding:7px 8px 7px ${10 + depth * 14}px;border-radius:6px;background:transparent;border:none;color:var(--r-text);font-size:0.82rem;cursor:pointer;`;
            btn.textContent = item.title || "Seção";
            btn.addEventListener("click", async () => {
              try {
                let dest = item.dest;
                if (typeof dest === "string") dest = await pdfDoc.getDestination(dest);
                if (Array.isArray(dest) && dest[0]) {
                  const pageIdx = await pdfDoc.getPageIndex(dest[0]);
                  api.goToPage(pageIdx + 1);
                  tocDrawer.classList.remove("open");
                }
              } catch (_) {}
            });
            tocList.appendChild(btn);
            if (item.items && item.items.length) renderNodes(item.items, depth + 1);
          });
        };
        renderNodes(outline, 0);
        tocDrawer.classList.toggle("open");
      });
    } catch (_) {}
  }

  // 7. Busca Textual no EPUB (via epubBook.spine)
  function initEpubSearch(api) {
    const searchBar = document.getElementById("reader-search-bar");
    const btnToggleSearch = document.getElementById("btn-toggle-pdf-search");
    const btnCloseSearch = document.getElementById("btn-close-pdf-search");
    const searchInput = document.getElementById("pdf-search-input");
    const searchStatus = document.getElementById("pdf-search-status");
    const btnNext = document.getElementById("btn-pdf-search-next");
    const btnPrev = document.getElementById("btn-pdf-search-prev");
    if (!searchInput) return;
    searchInput.placeholder = "Buscar texto no EPUB...";

    if (btnToggleSearch && searchBar) {
      btnToggleSearch.addEventListener("click", (e) => {
        if (api.getFormat() !== "epub") return;
        e.stopImmediatePropagation();
        const isOpen = searchBar.style.display === "flex";
        searchBar.style.display = isOpen ? "none" : "flex";
        if (!isOpen) searchInput.focus();
      }, true);
    }
    if (btnCloseSearch && searchBar) {
      btnCloseSearch.addEventListener("click", (e) => {
        if (api.getFormat() !== "epub") return;
        e.stopImmediatePropagation();
        searchBar.style.display = "none";
      }, true);
    }

    let epubMatches = [];
    let matchIdx = -1;

    async function runEpubSearch(q) {
      const term = (q || "").trim();
      epubMatches = [];
      matchIdx = -1;
      if (!term) {
        if (searchStatus) searchStatus.textContent = "";
        return;
      }
      const book = api.getEpubBook();
      if (!book || !book.spine) return;
      if (searchStatus) searchStatus.textContent = "Buscando...";
      const items = book.spine.spineItems || [];
      for (const item of items) {
        try {
          await item.load(book.load.bind(book));
          const found = item.find(term) || [];
          found.forEach((f) => epubMatches.push(f));
          item.unload();
          if (epubMatches.length >= 80) break;
        } catch (_) {}
      }
      if (epubMatches.length === 0) {
        if (searchStatus) searchStatus.textContent = "0 resultados";
        return;
      }
      matchIdx = 0;
      goToMatch(0);
    }

    function goToMatch(idx) {
      if (!epubMatches.length) return;
      matchIdx = ((idx % epubMatches.length) + epubMatches.length) % epubMatches.length;
      const m = epubMatches[matchIdx];
      if (m && m.cfi) api.goToCfi(m.cfi);
      if (searchStatus) searchStatus.textContent = `${matchIdx + 1} / ${epubMatches.length}`;
    }

    searchInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        e.stopImmediatePropagation();
        runEpubSearch(searchInput.value);
      }
    }, true);
    if (btnNext) {
      btnNext.addEventListener("click", (e) => {
        if (api.getFormat() !== "epub") return;
        e.stopImmediatePropagation();
        goToMatch(matchIdx + 1);
      }, true);
    }
    if (btnPrev) {
      btnPrev.addEventListener("click", (e) => {
        if (api.getFormat() !== "epub") return;
        e.stopImmediatePropagation();
        goToMatch(matchIdx - 1);
      }, true);
    }
  }

  // Inicialização quando o motor do leitor estiver pronto
  window.addEventListener("lectoria:reader-ready", () => {
    const api = window.__lectoriaReader;
    if (!api) return;
    if (api.getFormat() === "epub") {
      if (nightDimRow) nightDimRow.style.display = "none";
      initEpubSearch(api);
      const rend = api.getEpubRendition();
      if (rend && typeof rend.on === "function") {
        rend.on("relocated", (loc) => {
          try {
            const pct = loc && loc.start && typeof loc.start.percentage === "number"
              ? Math.round(loc.start.percentage * 100)
              : null;
            const rawHref = loc && loc.start && loc.start.href
              ? loc.start.href.split("/").pop().replace(/\.x?html?$/i, "")
              : "";
            if (chapterLabel && rawHref) {
              chapterLabel.textContent = `· ${rawHref}`;
            }
            if (pct !== null && footerFill) footerFill.style.width = `${pct}%`;
            if (pct !== null) {
              const epubLabel = `${rawHref || "EPUB"} · ${pct}%`;
              if (footerPos) footerPos.textContent = epubLabel;
              const mobileInd = document.getElementById("btn-mobile-page-indicator");
              if (mobileInd) mobileInd.textContent = epubLabel;
            }
          } catch (_) {}
        });
      }
    } else {
      initPdfOutline(api.getPdfDoc(), api);
      refreshFooterMarkers();
    }
    syncFooterProgress();
    // Observa mudanças na barra legada de progresso e indicador de salvamento sem polling pesado
    const legacyFill = document.getElementById("reading-progress-fill");
    const legacySave = document.getElementById("save-indicator");
    const mo = new MutationObserver(() => syncFooterProgress());
    if (legacyFill) mo.observe(legacyFill, { attributes: true, attributeFilter: ["style"] });
    if (legacySave) mo.observe(legacySave, { childList: true, characterData: true, subtree: true });
  });
})();
