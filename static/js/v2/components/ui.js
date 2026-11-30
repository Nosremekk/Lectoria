/**
 * Componentes canônicos reutilizáveis da Biblioteca 2.0 (100% DOM seguro, zero inline handlers,
 * foco acessível, fechamento por Escape e limpeza adequada de event listeners).
 */
import { createIcon } from "./icons.js";

function el(tag, className = "", text = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

export function createButton({ label, variant = "secondary", icon = null, type = "button", onClick = null, ariaLabel = null } = {}) {
  const btn = el("button", `v2-btn v2-btn-${variant}`);
  btn.type = type;
  if (ariaLabel) btn.setAttribute("aria-label", ariaLabel);
  if (icon) btn.appendChild(createIcon(icon, 16));
  if (label) btn.appendChild(el("span", "", label));
  if (typeof onClick === "function") btn.addEventListener("click", onClick);
  return btn;
}

export function createProgressBar(percent) {
  const clamped = Math.max(0, Math.min(100, Number(percent) || 0));
  const track = el("div", "v2-progress-track");
  track.setAttribute("role", "progressbar");
  track.setAttribute("aria-valuenow", String(Math.round(clamped)));
  track.setAttribute("aria-valuemin", "0");
  track.setAttribute("aria-valuemax", "100");
  const fill = el("div", "v2-progress-fill");
  fill.style.width = `${clamped}%`;
  track.appendChild(fill);
  return track;
}

export function createPageHeader({ title, subtitle = "", actions = [] } = {}) {
  const header = el("header", "v2-page-header");
  const left = el("div");
  left.appendChild(el("h1", "v2-page-title", title));
  if (subtitle) left.appendChild(el("p", "v2-page-subtitle", subtitle));
  header.appendChild(left);
  if (actions.length > 0) {
    const right = el("div", "v2-row");
    for (const act of actions) right.appendChild(act);
    header.appendChild(right);
  }
  return header;
}

export function createSectionHeader({ title, actionLabel = "", actionHref = "" } = {}) {
  const header = el("div", "v2-section-header");
  header.appendChild(el("h2", "v2-section-title", title));
  if (actionLabel && actionHref) {
    const link = el("a", "v2-section-action", actionLabel);
    link.href = actionHref;
    header.appendChild(link);
  }
  return header;
}

export function createFormField({ id, label, type = "text", value = "", placeholder = "", onInput = null } = {}) {
  const wrap = el("div", "v2-field");
  const lbl = el("label", "v2-label", label);
  lbl.htmlFor = id;
  const input = el("input", "v2-input");
  input.id = id;
  input.type = type;
  input.value = value;
  if (placeholder) input.placeholder = placeholder;
  if (typeof onInput === "function") input.addEventListener("input", onInput);
  wrap.append(lbl, input);
  return { root: wrap, input };
}

export function createSelect({ id, label, options = [], value = "", onChange = null } = {}) {
  const wrap = el("div", "v2-field");
  const lbl = el("label", "v2-label", label);
  lbl.htmlFor = id;
  const select = el("select", "v2-select");
  select.id = id;
  for (const opt of options) {
    const o = document.createElement("option");
    o.value = opt.value;
    o.textContent = opt.label;
    if (opt.value === value) o.selected = true;
    select.appendChild(o);
  }
  if (typeof onChange === "function") select.addEventListener("change", onChange);
  wrap.append(lbl, select);
  return { root: wrap, select };
}

export function createFilterChip({ label, onRemove = null } = {}) {
  const chip = el("span", "v2-chip");
  chip.appendChild(el("span", "", label));
  if (typeof onRemove === "function") {
    const rm = el("button", "v2-btn-ghost");
    rm.type = "button";
    rm.setAttribute("aria-label", `Remover filtro ${label}`);
    rm.textContent = "×";
    rm.style.border = "0";
    rm.style.padding = "0 4px";
    rm.addEventListener("click", onRemove);
    chip.appendChild(rm);
  }
  return chip;
}

export function createEmptyState({ title, description = "", action = null } = {}) {
  const box = el("div", "v2-state-box");
  box.appendChild(el("h3", "v2-section-title", title));
  if (description) box.appendChild(el("p", "v2-page-subtitle", description));
  if (action) box.appendChild(action);
  return box;
}

export function createLoadingState(message = "Carregando...") {
  const box = el("div", "v2-state-box");
  box.setAttribute("role", "status");
  box.setAttribute("aria-live", "polite");
  box.appendChild(el("p", "v2-page-subtitle", message));
  return box;
}

export function createErrorState({ title = "Não foi possível carregar", description = "", onRetry = null } = {}) {
  const box = el("div", "v2-state-box");
  box.setAttribute("role", "alert");
  box.appendChild(el("h3", "v2-section-title", title));
  if (description) box.appendChild(el("p", "v2-page-subtitle", description));
  if (typeof onRetry === "function") {
    box.appendChild(createButton({ label: "Tentar novamente", variant: "secondary", onClick: onRetry }));
  }
  return box;
}

let activeMenuCleanup = null;

export function openContextMenu({ anchorEl, items = [] } = {}) {
  if (activeMenuCleanup) activeMenuCleanup();
  const menu = el("div", "v2-menu");
  menu.setAttribute("role", "menu");

  const abort = new AbortController();
  const close = () => {
    abort.abort();
    menu.remove();
    if (activeMenuCleanup === close) activeMenuCleanup = null;
    if (anchorEl && typeof anchorEl.focus === "function") anchorEl.focus();
  };
  activeMenuCleanup = close;

  for (const item of items) {
    const btn = el("button", `v2-menu-item${item.danger ? " is-danger" : ""}`, item.label);
    btn.type = "button";
    btn.setAttribute("role", "menuitem");
    btn.addEventListener("click", () => {
      close();
      if (typeof item.onSelect === "function") item.onSelect();
    }, { signal: abort.signal });
    menu.appendChild(btn);
  }

  document.body.appendChild(menu);
  const rect = anchorEl.getBoundingClientRect();
  const left = Math.min(window.innerWidth - menu.offsetWidth - 12, Math.max(12, rect.left));
  const top = Math.min(window.innerHeight - menu.offsetHeight - 12, rect.bottom + 6);
  menu.style.left = `${left}px`;
  menu.style.top = `${top}px`;

  const firstItem = menu.querySelector("button");
  if (firstItem) firstItem.focus();

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      e.preventDefault();
      close();
    }
  }, { signal: abort.signal });

  setTimeout(() => {
    document.addEventListener("click", (e) => {
      if (!menu.contains(e.target) && e.target !== anchorEl) close();
    }, { signal: abort.signal });
  }, 0);

  return close;
}

export function createLibraryCard({ title, subtitle = "", href = "/libraries", coverUrl = "", coverUrls = [] } = {}) {
  const link = el("a", "v2-library-card");
  link.href = href;
  const urls = (Array.isArray(coverUrls) && coverUrls.length > 0)
    ? coverUrls.slice(0, 4)
    : (coverUrl ? [coverUrl] : []);

  const collage = el("div", "v2-library-collage");
  if (urls.length > 0) {
    for (let i = 0; i < 4; i++) {
      const slot = el("div", "v2-library-collage-slot");
      const src = urls[i];
      if (src) {
        const img = document.createElement("img");
        img.src = src;
        img.alt = "";
        img.loading = "lazy";
        img.decoding = "async";
        slot.appendChild(img);
      }
      collage.appendChild(slot);
    }
  } else {
    const empty = el("div", "v2-library-collage-empty");
    empty.textContent = title || "Biblioteca";
    collage.appendChild(empty);
  }
  link.appendChild(collage);
  link.appendChild(el("span", "v2-library-card-title", title));
  if (subtitle) link.appendChild(el("span", "v2-library-card-meta", subtitle));
  return link;
}

export function createBookCard({ book, onMenuAction = null } = {}) {
  const card = el("article", "v2-book-card");
  const bookHref = `/book/${encodeURIComponent(book.id)}`;

  const coverLink = el("a", "v2-book-cover-link");
  coverLink.href = bookHref;
  coverLink.setAttribute("aria-label", book.title || "Abrir obra");

  const img = document.createElement("img");
  img.className = "v2-book-cover-img";
  img.src = `/api/books/${encodeURIComponent(book.id)}/cover?variant=card`;
  img.alt = book.title || "Capa do livro";
  img.loading = "lazy";
  img.decoding = "async";
  coverLink.appendChild(img);

  if (Number(book.edition_count || 0) > 1) {
    coverLink.appendChild(el("span", "v2-edition-pill", `${book.edition_count} ed.`));
  } else if (Number(book.file_count || 0) > 1) {
    coverLink.appendChild(el("span", "v2-edition-pill", `${book.file_count} arq.`));
  }

  card.appendChild(coverLink);

  if (typeof onMenuAction === "function") {
    const menuBtn = el("button", "v2-book-card-menu-trigger");
    menuBtn.type = "button";
    menuBtn.setAttribute("aria-label", `Mais ações para ${book.title || "obra"}`);
    menuBtn.appendChild(createIcon("more", 16));
    menuBtn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      openContextMenu({
        anchorEl: menuBtn,
        items: [
          { label: "Abrir página da obra", onSelect: () => onMenuAction("details", book) },
          { label: "Ler agora", onSelect: () => onMenuAction("read", book) },
          { label: book.is_favorite ? "Remover dos favoritos" : "Adicionar aos favoritos", onSelect: () => onMenuAction("toggle_favorite", book) },
          { label: book.want_to_read ? "Remover de Quero ler" : "Adicionar a Quero ler", onSelect: () => onMenuAction("toggle_want_to_read", book) },
          { label: "Baixar arquivo original", onSelect: () => onMenuAction("download", book) },
        ],
      });
    });
    card.appendChild(menuBtn);
  }

  const pct = Number(book.progress_percent || 0);
  if (pct > 0 && pct < 100) {
    card.appendChild(createProgressBar(pct));
  }

  const titleLink = el("a", "v2-book-title", book.title || "Sem título");
  titleLink.href = bookHref;
  card.appendChild(titleLink);

  if (book.author) {
    card.appendChild(el("p", "v2-book-author", book.author));
  }
  return card;
}

export function createBookListItem({ book, onMenuAction = null } = {}) {
  const row = el("article", "v2-book-list-item");
  const bookHref = `/book/${encodeURIComponent(book.id)}`;

  const coverLink = document.createElement("a");
  coverLink.href = bookHref;
  coverLink.setAttribute("aria-label", book.title || "Abrir obra");
  const img = document.createElement("img");
  img.className = "v2-book-list-thumb";
  img.src = `/api/books/${encodeURIComponent(book.id)}/cover?variant=thumb`;
  img.alt = "";
  img.loading = "lazy";
  img.decoding = "async";
  coverLink.appendChild(img);

  const meta = el("div", "v2-book-list-meta");
  const titleLink = el("a", "v2-book-list-title", book.title || "Sem título");
  titleLink.href = bookHref;
  meta.appendChild(titleLink);

  const subParts = [];
  if (book.author) subParts.push(book.author);
  if (book.format) subParts.push(book.format);
  if (Number(book.edition_count || 0) > 1) subParts.push(`${book.edition_count} edições`);
  else if (Number(book.file_count || 0) > 1) subParts.push(`${book.file_count} arquivos`);
  if (Number(book.progress_percent || 0) > 0) subParts.push(`${Math.round(book.progress_percent)}% lido`);
  meta.appendChild(el("div", "v2-book-list-sub", subParts.join(" · ")));

  const actions = el("div", "v2-book-list-actions v2-row");
  actions.style.gap = "0.4rem";
  actions.appendChild(createButton({
    label: "Ler",
    variant: "primary",
    onClick: () => onMenuAction && onMenuAction("read", book),
  }));
  const moreBtn = createButton({
    label: "Ações",
    variant: "secondary",
    onClick: () => {
      if (!onMenuAction) return;
      openContextMenu({
        anchorEl: moreBtn,
        items: [
          { label: "Abrir página da obra", onSelect: () => onMenuAction("details", book) },
          { label: book.is_favorite ? "Remover dos favoritos" : "Adicionar aos favoritos", onSelect: () => onMenuAction("toggle_favorite", book) },
          { label: book.want_to_read ? "Remover de Quero ler" : "Adicionar a Quero ler", onSelect: () => onMenuAction("toggle_want_to_read", book) },
          { label: "Baixar arquivo original", onSelect: () => onMenuAction("download", book) },
        ],
      });
    },
  });
  actions.appendChild(moreBtn);

  row.append(coverLink, meta, actions);
  return row;
}

export function openConfirmDialog({ title, description, confirmLabel = "Confirmar", cancelLabel = "Cancelar", danger = false } = {}) {
  return new Promise((resolve) => {
    const prevFocus = document.activeElement;
    const backdrop = el("div", "v2-dialog-backdrop");
    const dialog = el("div", "v2-dialog");
    dialog.setAttribute("role", "alertdialog");
    dialog.setAttribute("aria-modal", "true");
    dialog.setAttribute("aria-labelledby", "v2-confirm-title");

    const heading = el("h2", "v2-section-title", title);
    heading.id = "v2-confirm-title";
    dialog.appendChild(heading);
    if (description) dialog.appendChild(el("p", "v2-page-subtitle", description));

    const abort = new AbortController();
    const finish = (accepted) => {
      abort.abort();
      backdrop.remove();
      if (prevFocus && typeof prevFocus.focus === "function") prevFocus.focus();
      resolve(accepted);
    };

    const actions = el("div", "v2-dialog-actions");
    const cancelBtn = createButton({ label: cancelLabel, variant: "secondary", onClick: () => finish(false) });
    const confirmBtn = createButton({
      label: confirmLabel,
      variant: danger ? "danger" : "primary",
      onClick: () => finish(true),
    });
    actions.append(cancelBtn, confirmBtn);
    dialog.appendChild(actions);
    backdrop.appendChild(dialog);
    document.body.appendChild(backdrop);

    cancelBtn.focus();
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        finish(false);
      }
    }, { signal: abort.signal });
  });
}

let toastRegion = null;

export function showToast(message, durationMs = 3500) {
  if (!toastRegion || !document.body.contains(toastRegion)) {
    toastRegion = el("div", "v2-toast-region");
    toastRegion.setAttribute("role", "status");
    toastRegion.setAttribute("aria-live", "polite");
    document.body.appendChild(toastRegion);
  }
  const item = el("div", "v2-toast", message);
  toastRegion.appendChild(item);
  setTimeout(() => item.remove(), durationMs);
}
