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

  function startStepper(stepIds, intervalMs = 650) {
    const els = stepIds.map((id) => document.getElementById(id)).filter(Boolean);
    if (!els.length) return () => {};
    let idx = 0;
    const render = () => {
      els.forEach((el, i) => {
        el.classList.remove("text-primary", "font-semibold", "text-fresh-emerald");
        const icon = el.querySelector("[data-step-icon]");
        if (i < idx) {
          el.classList.add("text-fresh-emerald", "font-semibold");
          if (icon) icon.textContent = "check_circle";
        } else if (i === idx) {
          el.classList.add("text-primary", "font-semibold");
          if (icon) icon.textContent = "progress_activity";
        } else {
          if (icon) icon.textContent = "radio_button_unchecked";
        }
      });
    };
    render();
    const timer = setInterval(() => {
      if (idx < els.length - 1) {
        idx += 1;
        render();
      }
    }, intervalMs);
    return () => clearInterval(timer);
  }

  function downloadResultCard({ title, badge, badgeColor = "#066C79", subtitle, metrics = [], note = "", imageEl = null, filename = "aqualens_hasil.png" }) {
    const W = 960;
    const H = 540;
    const canvas = document.createElement("canvas");
    canvas.width = W;
    canvas.height = H;
    const ctx = canvas.getContext("2d");

    // Background & card
    ctx.fillStyle = "#F5F8FA";
    ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = "#FFFFFF";
    ctx.fillRect(24, 24, W - 48, H - 48);
    ctx.strokeStyle = "#CBD5E1";
    ctx.lineWidth = 2;
    ctx.strokeRect(24, 24, W - 48, H - 48);

    // Top brand header bar
    ctx.fillStyle = "#066C79";
    ctx.fillRect(24, 24, W - 48, 72);
    ctx.fillStyle = "#FFFFFF";
    ctx.font = "bold 24px 'Plus Jakarta Sans', Arial, sans-serif";
    ctx.fillText("AquaLens AI", 52, 67);
    ctx.font = "500 14px Inter, Arial, sans-serif";
    ctx.fillStyle = "#D8F3F6";
    ctx.fillText(title || "Laporan Inspeksi Ikan", 215, 66);

    const dateStr = new Date().toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short" });
    ctx.textAlign = "right";
    ctx.fillText(dateStr, W - 52, 66);
    ctx.textAlign = "left";

    // Left fish thumbnail
    const imgX = 52;
    const imgY = 122;
    const imgW = 360;
    const imgH = 290;
    ctx.fillStyle = "#F1F5F9";
    ctx.fillRect(imgX, imgY, imgW, imgH);
    if (imageEl && imageEl.complete && imageEl.naturalWidth > 0) {
      const ratio = Math.min(imgW / imageEl.naturalWidth, imgH / imageEl.naturalHeight);
      const dw = imageEl.naturalWidth * ratio;
      const dh = imageEl.naturalHeight * ratio;
      ctx.drawImage(imageEl, imgX + (imgW - dw) / 2, imgY + (imgH - dh) / 2, dw, dh);
    }
    ctx.strokeStyle = "#E2E8F0";
    ctx.strokeRect(imgX, imgY, imgW, imgH);

    // Right info panel
    const rx = 442;
    ctx.fillStyle = badgeColor;
    ctx.fillRect(rx, 122, 230, 44);
    ctx.fillStyle = "#FFFFFF";
    ctx.font = "bold 20px 'Plus Jakarta Sans', Arial, sans-serif";
    ctx.fillText(String(badge || "-"), rx + 16, 151);

    if (subtitle) {
      ctx.fillStyle = "#475569";
      ctx.font = "600 15px Inter, Arial, sans-serif";
      ctx.fillText(String(subtitle), rx, 194);
    }

    let my = 230;
    metrics.slice(0, 4).forEach((m) => {
      ctx.fillStyle = "#F8FAFC";
      ctx.fillRect(rx, my - 22, 462, 38);
      ctx.strokeStyle = "#E2E8F0";
      ctx.strokeRect(rx, my - 22, 462, 38);
      ctx.fillStyle = "#475569";
      ctx.font = "500 14px Inter, Arial, sans-serif";
      ctx.fillText(String(m.label), rx + 14, my + 2);
      ctx.fillStyle = "#0F172A";
      ctx.font = "bold 15px Inter, Arial, sans-serif";
      ctx.textAlign = "right";
      ctx.fillText(String(m.value), rx + 448, my + 2);
      ctx.textAlign = "left";
      my += 46;
    });

    // Footer note
    ctx.fillStyle = "#475569";
    ctx.font = "500 13px Inter, Arial, sans-serif";
    const cleanNote = String(note || "Dihasilkan secara otomatis oleh AquaLens AI (okapryg-aqualens-ai.hf.space)");
    ctx.fillText(cleanNote.slice(0, 105), 52, 456);
    ctx.fillStyle = "#94A3B8";
    ctx.font = "500 12px Inter, Arial, sans-serif";
    ctx.fillText("AquaLens AI — Sistem Inspeksi Kesegaran & Dimensi Ikan Berbasis Computer Vision", 52, 488);

    const a = document.createElement("a");
    a.href = canvas.toDataURL("image/png");
    a.download = filename;
    a.click();
  }

  global.AquaUtils = Object.freeze({ escapeHtml, parseJsonSafe, startStepper, downloadResultCard });
})(window);
