/**
 * Adaptador temporário de transição entre a fundação da Biblioteca 2.0 e as superfícies
 * legadas funcionais (`static/index.html` e `static/reader.html`).
 *
 * Plano de remoção documentado:
 * - Bibliotecas / Busca: removidos na Fase 13.5
 * - Página bibliográfica `/book/:id`: removido na Fase 13.6
 * - Meu espaço / Atlas / Clubes: removido na Fase 13.7
 * - Administração completa: removido na Fase 13.8
 */

export const LEGACY_ADAPTER_REGISTRY = Object.freeze({
  home: { target: "/classic", removeInPhase: "13.6" },
  atlas: { target: "/classic?tab=atlas", removeInPhase: "13.7" },
  clubs: { target: "/classic?tab=clubs", removeInPhase: "13.7" },
  adminPanel: { target: "/classic?tab=admin", removeInPhase: "13.8" },
  reader: { target: "/reader/", removeInPhase: "13.9" },
});

export function openLegacySurface(key, suffix = "") {
  const entry = LEGACY_ADAPTER_REGISTRY[key];
  if (!entry) return;
  window.location.assign(`${entry.target}${suffix}`);
}
