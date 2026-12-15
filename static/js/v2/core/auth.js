/**
 * Integração de autenticação e sessão reaproveitando `/api/auth/status` e `/api/auth/logout`.
 */
import { apiFetch } from "./http.js";
import { clearUserScopedState, setCurrentUser } from "./store.js";

export async function fetchAuthStatus(signal) {
  const data = await apiFetch("/api/auth/status", { signal, cache: "no-store" });
  const user = data && data.authenticated ? data.user || null : null;
  setCurrentUser(user);
  return {
    authenticated: Boolean(data && data.authenticated),
    setupRequired: Boolean(data && data.setup_required),
    user,
    version: (data && data.version) || "",
  };
}

export function isAdminUser(user) {
  return Boolean(user && String(user.role || "").toLowerCase() === "admin");
}

export async function logoutSession() {
  try {
    await apiFetch("/api/auth/logout", { method: "POST" });
  } finally {
    clearUserScopedState();
  }
}
