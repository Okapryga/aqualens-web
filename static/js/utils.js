/**
 * Utilitas frontend terpusat untuk AquaLens AI (DRY & keamanan XSS / JSON parsing).
 */
(function (global) {
  function escapeHtml(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  async function parseJsonSafe(res, fallbackDetail = "Server mengalami gangguan sementara.") {
    const raw = await res.text();
    try {
      return JSON.parse(raw);
    } catch {
      return { detail: fallbackDetail };
    }
  }

  global.AquaUtils = Object.freeze({ escapeHtml, parseJsonSafe });
})(window);
