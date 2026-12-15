/**
 * Cliente HTTP enxuto para ES Modules da Biblioteca 2.0.
 * Reutiliza exatamente o cookie `lectoria_csrf` e o contrato CSRF/sessão existentes no backend.
 */

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

export function getCsrfToken() {
  const cookies = document.cookie ? document.cookie.split(";") : [];
  for (const part of cookies) {
    const idx = part.indexOf("=");
    if (idx === -1) continue;
    const name = part.slice(0, idx).trim();
    if (name === "lectoria_csrf") {
      return decodeURIComponent(part.slice(idx + 1).trim());
    }
  }
  return "";
}

export class HttpError extends Error {
  constructor(status, detail, payload = null) {
    super(detail || `Erro HTTP ${status}`);
    this.name = "HttpError";
    this.status = status;
    this.payload = payload;
  }
}

export async function apiFetch(url, options = {}) {
  const method = String(options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers || {});
  if (!SAFE_METHODS.has(method)) {
    const csrf = getCsrfToken();
    if (csrf && !headers.has("X-CSRF-Token")) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  let body = options.body;
  if (body && typeof body === "object" && !(body instanceof FormData) && !(body instanceof Blob)) {
    if (!headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    body = JSON.stringify(body);
  }

  const res = await fetch(url, {
    ...options,
    method,
    headers,
    body,
    credentials: "same-origin",
  });

  if (res.status === 204) return null;
  const contentType = res.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  const data = isJson ? await res.json().catch(() => null) : await res.text().catch(() => "");

  if (!res.ok) {
    const detail = (data && typeof data === "object" && (data.detail || data.message)) || `HTTP ${res.status}`;
    throw new HttpError(res.status, detail, data);
  }
  return data;
}
