/**
 * Leitor CSP-safe do manifesto de assets injetado via `<meta name="lectoria-asset-manifest">`.
 */

let _cachedManifest = null;

export function getAssetManifest() {
  if (_cachedManifest) return _cachedManifest;
  const meta = document.querySelector('meta[name="lectoria-asset-manifest"]');
  if (!meta) {
    _cachedManifest = {};
    return _cachedManifest;
  }
  try {
    const parsed = JSON.parse(meta.getAttribute("content") || "{}");
    _cachedManifest = parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    _cachedManifest = {};
  }
  return _cachedManifest;
}

export function resolveAssetUrl(path) {
  const manifest = getAssetManifest();
  return manifest[path] || path;
}
