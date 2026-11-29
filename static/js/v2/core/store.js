/**
 * Estado mínimo compartilhado no cliente (isolado por usuário; limpo no logout).
 */

const SIDEBAR_KEY = "lectoria_v2_sidebar_collapsed";
const listeners = new Set();

const state = {
  user: null,
  sidebarCollapsed: false,
};

try {
  state.sidebarCollapsed = localStorage.getItem(SIDEBAR_KEY) === "1";
} catch {
  state.sidebarCollapsed = false;
}

function notify() {
  for (const fn of listeners) {
    try {
      fn(getStoreSnapshot());
    } catch {
      // Isola falhas de assinantes
    }
  }
}

export function getStoreSnapshot() {
  return { ...state };
}

export function subscribeStore(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function setCurrentUser(user) {
  state.user = user || null;
  notify();
}

export function toggleSidebarCollapsed(forceValue) {
  const next = typeof forceValue === "boolean" ? forceValue : !state.sidebarCollapsed;
  state.sidebarCollapsed = next;
  try {
    localStorage.setItem(SIDEBAR_KEY, next ? "1" : "0");
  } catch {
    // Sem persistência caso localStorage esteja bloqueado
  }
  notify();
  return next;
}

export function clearUserScopedState() {
  state.user = null;
  try {
    sessionStorage.clear();
  } catch {
    // Ignora
  }
  notify();
}
