/**
 * Layout compartilhado dos shells Biblioteca e Administração (sidebar recolhível 240/64px,
 * barra inferior mobile + drawer com foco gerenciado e Escape, menu de perfil acessível).
 */
import { isAdminUser, logoutSession } from "../core/auth.js";
import { getStoreSnapshot, subscribeStore, toggleSidebarCollapsed } from "../core/store.js";
import { createIcon } from "../components/icons.js";
import { openContextMenu } from "../components/ui.js";

function createNavLink({ href, label, icon, external = false }) {
  const a = document.createElement("a");
  a.className = "v2-nav-link";
  a.href = href;
  a.title = label;
  if (external) a.dataset.external = "true";
  const ic = document.createElement("span");
  ic.className = "v2-nav-icon";
  ic.appendChild(createIcon(icon, 18));
  const txt = document.createElement("span");
  txt.className = "v2-nav-text";
  txt.textContent = label;
  a.append(ic, txt);
  return a;
}

export function mountShell({
  root,
  mode = "library", // "library" | "admin"
  user = null,
  onNavigate = null,
} = {}) {
  root.innerHTML = "";
  const abort = new AbortController();

  const skip = document.createElement("a");
  skip.className = "v2-skip-link";
  skip.href = "#v2-main";
  skip.textContent = "Ir para o conteúdo principal";
  root.appendChild(skip);

  const shell = document.createElement("div");
  shell.className = "v2-shell";
  if (getStoreSnapshot().sidebarCollapsed) {
    shell.classList.add("is-sidebar-collapsed");
  }

  // Topbar
  const topbar = document.createElement("header");
  topbar.className = "v2-topbar";
  const topLeft = document.createElement("div");
  topLeft.className = "v2-topbar-left";

  const toggleBtn = document.createElement("button");
  toggleBtn.type = "button";
  toggleBtn.className = "v2-icon-btn";
  toggleBtn.id = "v2-sidebar-toggle";
  toggleBtn.setAttribute("aria-label", "Alternar menu lateral");
  toggleBtn.setAttribute("aria-expanded", String(!getStoreSnapshot().sidebarCollapsed));
  toggleBtn.appendChild(createIcon("menu", 20));
  topLeft.appendChild(toggleBtn);

  const brand = document.createElement("a");
  brand.className = "v2-brand";
  brand.href = mode === "admin" ? "/admin" : "/";
  if (mode !== "admin") brand.dataset.external = "true";
  const mark = document.createElement("span");
  mark.className = "v2-brand-mark";
  mark.appendChild(createIcon("book", 20));
  const titleSpan = document.createElement("span");
  titleSpan.textContent = "Lectoria";
  brand.append(mark, titleSpan);
  if (mode === "admin") {
    const badge = document.createElement("span");
    badge.className = "v2-brand-badge";
    badge.textContent = "Administração";
    brand.appendChild(badge);
  }
  topLeft.appendChild(brand);

  const topRight = document.createElement("div");
  topRight.className = "v2-topbar-right";

  if (mode === "library") {
    const searchLink = document.createElement("a");
    searchLink.className = "v2-icon-btn";
    searchLink.href = "/search";
    searchLink.setAttribute("aria-label", "Buscar no acervo");
    searchLink.appendChild(createIcon("search", 19));
    topRight.appendChild(searchLink);
  } else {
    const backLib = document.createElement("a");
    backLib.className = "v2-btn v2-btn-secondary";
    backLib.href = "/";
    backLib.dataset.external = "true";
    backLib.appendChild(createIcon("arrowLeft", 16));
    const sp = document.createElement("span");
    sp.textContent = "Voltar à biblioteca";
    backLib.appendChild(sp);
    topRight.appendChild(backLib);
  }

  const profileBtn = document.createElement("button");
  profileBtn.type = "button";
  profileBtn.className = "v2-icon-btn";
  profileBtn.id = "v2-profile-menu-btn";
  profileBtn.setAttribute("aria-label", "Menu do usuário");
  profileBtn.appendChild(createIcon("user", 19));
  profileBtn.addEventListener("click", () => {
    const items = [
      {
        label: user ? `${user.display_name || user.username}` : "Configurações",
        onSelect: () => (onNavigate ? onNavigate("/settings") : window.location.assign("/settings")),
      },
    ];
    if (isAdminUser(user) && mode !== "admin") {
      items.push({
        label: "Administração",
        onSelect: () => window.location.assign("/admin"),
      });
    }
    if (mode === "admin") {
      items.push({
        label: "Voltar à biblioteca",
        onSelect: () => window.location.assign("/"),
      });
    }
    items.push({
      label: "Sair",
      danger: true,
      onSelect: async () => {
        await logoutSession();
        window.location.assign("/");
      },
    });
    openContextMenu({ anchorEl: profileBtn, items });
  }, { signal: abort.signal });
  topRight.appendChild(profileBtn);

  topbar.append(topLeft, topRight);

  // Backdrop para drawer mobile
  const backdrop = document.createElement("div");
  backdrop.className = "v2-drawer-backdrop";

  // Sidebar
  const sidebar = document.createElement("aside");
  sidebar.className = "v2-sidebar";
  sidebar.setAttribute("aria-label", mode === "admin" ? "Navegação administrativa" : "Navegação principal");

  const navLinks = [];
  const addGroup = (label, entries) => {
    if (label) {
      const lbl = document.createElement("div");
      lbl.className = "v2-nav-group-label";
      lbl.textContent = label;
      sidebar.appendChild(lbl);
    }
    const group = document.createElement("nav");
    group.className = "v2-nav-group";
    for (const item of entries) {
      const link = createNavLink(item);
      navLinks.push(link);
      group.appendChild(link);
    }
    sidebar.appendChild(group);
  };

  const addDivider = () => {
    const div = document.createElement("div");
    div.className = "v2-nav-divider";
    sidebar.appendChild(div);
  };

  if (mode === "library") {
    addGroup("", [
      { href: "/", label: "Início", icon: "home" },
      { href: "/libraries", label: "Bibliotecas", icon: "library" },
      { href: "/search", label: "Busca", icon: "search" },
    ]);
    addDivider();
    addGroup("Meu espaço", [
      { href: "/me", label: "Visão geral", icon: "user" },
      { href: "/me/favorites", label: "Favoritos", icon: "heart" },
      { href: "/me/want-to-read", label: "Quero ler", icon: "bookmark" },
      { href: "/me/collections", label: "Coleções", icon: "folder" },
      { href: "/me/notebook", label: "Caderno", icon: "fileText" },
      { href: "/me/community", label: "Comunidade", icon: "book" },
      { href: "/me/atlas", label: "Atlas", icon: "atlas" },
      { href: "/me/clubs", label: "Clubes", icon: "users" },
    ]);
    addDivider();
    const footerEntries = [{ href: "/settings", label: "Configurações", icon: "settings" }];
    if (isAdminUser(user)) {
      footerEntries.push({ href: "/admin", label: "Administração", icon: "shield", external: true });
    }
    addGroup("", footerEntries);
  } else {
    addGroup("Administração", [
      { href: "/admin", label: "Visão geral", icon: "home" },
      { href: "/admin/libraries", label: "Bibliotecas e fontes", icon: "library" },
      { href: "/admin/catalog", label: "Catálogo bibliográfico", icon: "book" },
      { href: "/admin/quality", label: "Qualidade dos metadados", icon: "search" },
      { href: "/admin/covers", label: "Capas", icon: "bookmark" },
      { href: "/admin/imports", label: "Importação e upload", icon: "folder" },
      { href: "/admin/tasks", label: "Tarefas e processamento", icon: "clock" },
      { href: "/admin/users", label: "Usuários e permissões", icon: "users" },
      { href: "/admin/diagnostics", label: "Diagnóstico e manutenção", icon: "shield" },
    ]);
  }

  // Área principal
  const main = document.createElement("main");
  main.id = "v2-main";
  main.className = "v2-main";
  main.tabIndex = -1;

  shell.append(topbar, backdrop, sidebar, main);

  // Barra inferior mobile (apenas biblioteca)
  let bottomLinks = [];
  if (mode === "library") {
    const bottomNav = document.createElement("nav");
    bottomNav.className = "v2-bottom-nav";
    bottomNav.setAttribute("aria-label", "Navegação móvel");
    const items = [
      { href: "/", label: "Início", icon: "home" },
      { href: "/libraries", label: "Bibliotecas", icon: "library" },
      { href: "/search", label: "Busca", icon: "search" },
      { href: "/me", label: "Meu espaço", icon: "user" },
    ];
    for (const it of items) {
      const a = document.createElement("a");
      a.className = "v2-bottom-nav-link";
      a.href = it.href;
      if (it.external) a.dataset.external = "true";
      a.appendChild(createIcon(it.icon, 18));
      const sp = document.createElement("span");
      sp.textContent = it.label;
      a.appendChild(sp);
      bottomLinks.push(a);
      bottomNav.appendChild(a);
    }
    shell.appendChild(bottomNav);
  }

  root.appendChild(shell);

  const isMobileViewport = () => window.matchMedia("(max-width: 900px)").matches;
  const closeDrawer = () => {
    shell.classList.remove("is-drawer-open");
    backdrop.classList.remove("is-open");
    toggleBtn.setAttribute("aria-expanded", "false");
  };

  toggleBtn.addEventListener("click", () => {
    if (isMobileViewport()) {
      const willOpen = !shell.classList.contains("is-drawer-open");
      shell.classList.toggle("is-drawer-open", willOpen);
      backdrop.classList.toggle("is-open", willOpen);
      toggleBtn.setAttribute("aria-expanded", String(willOpen));
      if (willOpen && navLinks[0]) navLinks[0].focus();
    } else {
      const collapsed = toggleSidebarCollapsed();
      toggleBtn.setAttribute("aria-expanded", String(!collapsed));
    }
  }, { signal: abort.signal });

  backdrop.addEventListener("click", () => {
    closeDrawer();
    toggleBtn.focus();
  }, { signal: abort.signal });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && shell.classList.contains("is-drawer-open")) {
      closeDrawer();
      toggleBtn.focus();
    }
  }, { signal: abort.signal });

  for (const link of navLinks) {
    link.addEventListener("click", () => {
      if (isMobileViewport()) closeDrawer();
    }, { signal: abort.signal });
  }

  const unsubStore = subscribeStore((snap) => {
    shell.classList.toggle("is-sidebar-collapsed", Boolean(snap.sidebarCollapsed));
  });

  function setActivePath(pathname) {
    const clean = pathname.replace(/\/+$/, "") || "/";
    for (const link of navLinks) {
      const target = new URL(link.href, window.location.origin).pathname.replace(/\/+$/, "") || "/";
      const active =
        target === clean ||
        (target !== "/" && target !== "/admin" && target !== "/me" && clean.startsWith(`${target}/`));
      if (active) {
        link.setAttribute("aria-current", "page");
      } else {
        link.removeAttribute("aria-current");
      }
    }
    for (const link of bottomLinks) {
      const target = new URL(link.href, window.location.origin).pathname.replace(/\/+$/, "") || "/";
      const active =
        target === clean ||
        (target !== "/" && target !== "/admin" && clean.startsWith(`${target}/`));
      if (active) {
        link.setAttribute("aria-current", "page");
      } else {
        link.removeAttribute("aria-current");
      }
    }
  }

  function destroy() {
    abort.abort();
    unsubStore();
  }

  return { shell, main, setActivePath, closeDrawer, destroy };
}
