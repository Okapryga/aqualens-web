const serverStatus = document.getElementById("serverStatus");
const dropzone = document.getElementById("dropzone");
const fileInput = document.getElementById("fileInput");
const btnChooseFile = document.getElementById("btnChooseFile");
const btnOpenCamera = document.getElementById("btnOpenCamera");
const btnCloseCamera = document.getElementById("btnCloseCamera");
const btnCapture = document.getElementById("btnCapture");
const cameraBox = document.getElementById("cameraBox");
const cameraVideo = document.getElementById("cameraVideo");

const previewBox = document.getElementById("previewBox");
const previewImage = document.getElementById("previewImage");
const sizeSvgLayer = document.getElementById("sizeSvgLayer");
const roiLayer = document.getElementById("roiLayer");
const roiBox = document.getElementById("roiBox");
const canvasHint = document.getElementById("canvasHint");

const btnToggleRoi = document.getElementById("btnToggleRoi");
const btnClearRoi = document.getElementById("btnClearRoi");
const btnReset = document.getElementById("btnReset");
const btnMeasure = document.getElementById("btnMeasure");
const errorBox = document.getElementById("errorBox");

const stateIdle = document.getElementById("stateIdle");
const stateResult = document.getElementById("stateResult");
const calibrationBadge = document.getElementById("calibrationBadge");
const sizeLengthText = document.getElementById("sizeLengthText");
const sizeWidthText = document.getElementById("sizeWidthText");
const sizeWeightText = document.getElementById("sizeWeightText");
const sizeCategoryText = document.getElementById("sizeCategoryText");
const sizeAreaText = document.getElementById("sizeAreaText");
const sizeMsText = document.getElementById("sizeMsText");
const sizeWarningBox = document.getElementById("sizeWarningBox");
const toast = document.getElementById("toast");

let currentFile = null;
let originalUrl = null;
let cameraStream = null;
let roiMode = false;
let manualRoi = null;
let dragStart = null;

function showToast(msg) {
  toast.textContent = msg;
  toast.classList.remove("hidden");
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => toast.classList.add("hidden"), 2500);
}

function showError(msg) {
  errorBox.textContent = msg;
  errorBox.classList.remove("hidden");
}

function clearError() {
  errorBox.classList.add("hidden");
  errorBox.textContent = "";
}

async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    if (data.status === "ok") {
      serverStatus.innerHTML = '<span class="w-2 h-2 rounded-full bg-fresh-emerald" aria-hidden="true"></span><span>Sistem Siap</span>';
      serverStatus.className = "inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-success-container text-on-success-container text-xs font-semibold";
    }
  } catch {
    serverStatus.innerHTML = '<span class="w-2 h-2 rounded-full bg-spoiled-rose" aria-hidden="true"></span><span>Koneksi Terputus</span>';
    serverStatus.className = "inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-error-container text-on-error-container text-xs font-semibold";
  }
}

btnChooseFile.addEventListener("click", (e) => {
  e.stopPropagation();
  fileInput.click();
});
dropzone.addEventListener("click", () => fileInput.click());
dropzone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropzone.classList.add("border-primary");
});
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("border-primary"));
dropzone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropzone.classList.remove("border-primary");
  if (e.dataTransfer.files[0]) loadSelectedFile(e.dataTransfer.files[0]);
});
fileInput.addEventListener("change", () => {
  if (fileInput.files[0]) loadSelectedFile(fileInput.files[0]);
});

document.addEventListener("paste", (e) => {
  const item = Array.from(e.clipboardData?.items || []).find((i) => i.type.startsWith("image/"));
  if (item) {
    const file = item.getAsFile();
    if (file) loadSelectedFile(file);
  }
});

async function stopCamera() {
  if (cameraStream) {
    cameraStream.getTracks().forEach((t) => t.stop());
    cameraStream = null;
  }
}

btnOpenCamera.addEventListener("click", async (e) => {
  e.stopPropagation();
  clearError();
  try {
    cameraStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
    cameraVideo.srcObject = cameraStream;
    dropzone.classList.add("hidden");
    previewBox.classList.add("hidden");
    cameraBox.classList.remove("hidden");
  } catch {
    showError("Tidak dapat mengakses kamera. Pastikan izin kamera di browser aktif.");
  }
});

btnCloseCamera.addEventListener("click", () => {
  stopCamera();
  cameraBox.classList.add("hidden");
  dropzone.classList.remove("hidden");
});

btnCapture.addEventListener("click", () => {
  const canvas = document.createElement("canvas");
  canvas.width = cameraVideo.videoWidth || 1280;
  canvas.height = cameraVideo.videoHeight || 720;
  canvas.getContext("2d").drawImage(cameraVideo, 0, 0, canvas.width, canvas.height);
  canvas.toBlob((blob) => {
    if (blob) loadSelectedFile(new File([blob], "ukur_ikan.jpg", { type: "image/jpeg" }));
  }, "image/jpeg", 0.92);
});

function clearRoi() {
  manualRoi = null;
  roiMode = false;
  dragStart = null;
  roiLayer.classList.add("hidden");
  roiBox.classList.add("hidden");
  btnClearRoi.classList.add("hidden");
  btnToggleRoi.classList.remove("bg-primary-container", "text-on-primary-container");
}

function loadSelectedFile(file) {
  clearError();
  if (!file || !file.type.startsWith("image/")) {
    showError("Pilih berkas gambar yang valid (JPG, PNG, atau WEBP).");
    return;
  }
  stopCamera();
  if (originalUrl && originalUrl.startsWith("blob:")) URL.revokeObjectURL(originalUrl);
  currentFile = file;
  originalUrl = URL.createObjectURL(file);
  clearRoi();
  resetManualCal();
  lastSizeResult = null;
  sizeSvgLayer.innerHTML = "";
  sizeSvgLayer.classList.add("hidden");

  previewImage.src = originalUrl;
  dropzone.classList.add("hidden");
  cameraBox.classList.add("hidden");
  previewBox.classList.remove("hidden");
  if (btnToggleCal) btnToggleCal.classList.remove("hidden");
  btnToggleRoi.classList.remove("hidden");
  btnReset.classList.remove("hidden");
  btnMeasure.disabled = false;
  stateIdle.classList.remove("hidden");
  stateResult.classList.add("hidden");
}

btnReset.addEventListener("click", () => {
  clearError();
  stopCamera();
  if (originalUrl && originalUrl.startsWith("blob:")) URL.revokeObjectURL(originalUrl);
  currentFile = null;
  originalUrl = null;
  fileInput.value = "";
  clearRoi();
  resetManualCal();
  lastSizeResult = null;
  previewBox.classList.add("hidden");
  dropzone.classList.remove("hidden");
  if (btnToggleCal) btnToggleCal.classList.add("hidden");
  btnToggleRoi.classList.add("hidden");
  btnReset.classList.add("hidden");
  btnMeasure.disabled = true;
  stateIdle.classList.remove("hidden");
  stateResult.classList.add("hidden");
});

btnToggleRoi.addEventListener("click", () => {
  roiMode = !roiMode;
  if (roiMode) {
    calMode = false;
    if (calLayer) calLayer.classList.add("hidden");
    if (btnToggleCal) btnToggleCal.classList.remove("bg-primary-container", "text-on-primary-container");
    roiLayer.classList.remove("hidden");
    btnToggleRoi.classList.add("bg-primary-container", "text-on-primary-container");
    canvasHint.textContent = "Seret kotak di sekitar tubuh ikan untuk pengukuran manual.";
    canvasHint.classList.remove("hidden");
  } else {
    roiLayer.classList.add("hidden");
    btnToggleRoi.classList.remove("bg-primary-container", "text-on-primary-container");
  }
});

btnClearRoi.addEventListener("click", () => {
  clearRoi();
  showToast("Area manual dihapus.");
});

function pointerPct(e) {
  const rect = roiLayer.getBoundingClientRect();
  return {
    x: Math.max(0, Math.min(100, ((e.clientX - rect.left) / rect.width) * 100)),
    y: Math.max(0, Math.min(100, ((e.clientY - rect.top) / rect.height) * 100)),
  };
}

roiLayer.addEventListener("pointerdown", (e) => {
  if (!roiMode) return;
  roiLayer.setPointerCapture(e.pointerId);
  dragStart = pointerPct(e);
  manualRoi = { x: dragStart.x, y: dragStart.y, w: 0, h: 0 };
  roiBox.classList.remove("hidden");
});

roiLayer.addEventListener("pointermove", (e) => {
  if (!dragStart) return;
  const cur = pointerPct(e);
  const x = Math.min(dragStart.x, cur.x);
  const y = Math.min(dragStart.y, cur.y);
  const w = Math.abs(cur.x - dragStart.x);
  const h = Math.abs(cur.y - dragStart.y);
  manualRoi = { x, y, w, h };
  roiBox.style.left = `${x}%`;
  roiBox.style.top = `${y}%`;
  roiBox.style.width = `${w}%`;
  roiBox.style.height = `${h}%`;
});

roiLayer.addEventListener("pointerup", () => {
  if (!dragStart) return;
  dragStart = null;
  if (manualRoi && manualRoi.w > 5 && manualRoi.h > 5) {
    btnClearRoi.classList.remove("hidden");
    roiMode = false;
    roiLayer.classList.add("hidden");
    btnToggleRoi.classList.remove("bg-primary-container", "text-on-primary-container");
    showToast("Area ikan ditandai. Klik Ukur Ikan Sekarang.");
  } else {
    clearRoi();
  }
});

const sizeFlText = document.getElementById("sizeFlText");
const sizeSlText = document.getElementById("sizeSlText");
const sizeTailText = document.getElementById("sizeTailText");
const sizeRatioText = document.getElementById("sizeRatioText");
const sizePcaText = document.getElementById("sizePcaText");
const sizeTiltWarningBox = document.getElementById("sizeTiltWarningBox");
const btnToggleCal = document.getElementById("btnToggleCal");
const manualCalBar = document.getElementById("manualCalBar");
const manualCalStatus = document.getElementById("manualCalStatus");
const manualCalRefCm = document.getElementById("manualCalRefCm");
const btnClearCal = document.getElementById("btnClearCal");
const calLayer = document.getElementById("calLayer");

let calMode = false;
let manualCalPoints = [];

function renderCalPreviewOverlay() {
  if (!manualCalPoints.length) {
    if (!lastSizeResult) {
      sizeSvgLayer.innerHTML = "";
      sizeSvgLayer.classList.add("hidden");
    }
    return;
  }
  const ptsSvg = [];
  manualCalPoints.forEach((pt, idx) => {
    ptsSvg.push(`<circle cx="${pt.x}" cy="${pt.y}" r="1.4" fill="#F59E0B" stroke="#FFFFFF" stroke-width="0.4" />`);
    ptsSvg.push(`<text x="${pt.x + 1.8}" y="${Math.max(4, pt.y - 1)}" fill="#B45309" font-size="3" font-weight="bold">P${idx + 1}</text>`);
  });
  if (manualCalPoints.length === 2) {
    const [a, b] = manualCalPoints;
    ptsSvg.push(`<line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="#F59E0B" stroke-width="0.7" stroke-dasharray="1.4,0.8" />`);
  }
  sizeSvgLayer.innerHTML = ptsSvg.join("");
  sizeSvgLayer.classList.remove("hidden");
}

function resetManualCal() {
  calMode = false;
  manualCalPoints = [];
  if (calLayer) calLayer.classList.add("hidden");
  if (manualCalBar) manualCalBar.classList.add("hidden");
  if (btnToggleCal) btnToggleCal.classList.remove("bg-primary-container", "text-on-primary-container");
  if (manualCalStatus) manualCalStatus.textContent = "Klik 2 titik ujung benda acuan pada foto (mis. penggaris / kartu).";
}

if (btnToggleCal) {
  btnToggleCal.addEventListener("click", () => {
    calMode = !calMode;
    if (calMode) {
      roiMode = false;
      roiLayer.classList.add("hidden");
      btnToggleRoi.classList.remove("bg-primary-container", "text-on-primary-container");
      manualCalPoints = [];
      calLayer.classList.remove("hidden");
      manualCalBar.classList.remove("hidden");
      btnToggleCal.classList.add("bg-primary-container", "text-on-primary-container");
      manualCalStatus.textContent = "Klik Titik 1 ujung benda acuan pada foto...";
    } else {
      calLayer.classList.add("hidden");
      btnToggleCal.classList.remove("bg-primary-container", "text-on-primary-container");
    }
  });
}

if (btnClearCal) {
  btnClearCal.addEventListener("click", () => {
    manualCalPoints = [];
    manualCalStatus.textContent = "Titik direset. Klik Titik 1 ujung benda acuan pada foto...";
    if (calMode) calLayer.classList.remove("hidden");
    renderCalPreviewOverlay();
  });
}

if (calLayer) {
  calLayer.addEventListener("click", (e) => {
    if (!calMode) return;
    const rect = previewImage.getBoundingClientRect();
    const x = Math.max(0, Math.min(100, ((e.clientX - rect.left) / rect.width) * 100));
    const y = Math.max(0, Math.min(100, ((e.clientY - rect.top) / rect.height) * 100));
    if (manualCalPoints.length >= 2) manualCalPoints = [];
    manualCalPoints.push({ x: Number(x.toFixed(2)), y: Number(y.toFixed(2)) });
    renderCalPreviewOverlay();
    if (manualCalPoints.length === 1) {
      manualCalStatus.textContent = "Titik 1 disimpan. Sekarang klik Titik 2 ujung benda acuan...";
    } else {
      calMode = false;
      calLayer.classList.add("hidden");
      btnToggleCal.classList.remove("bg-primary-container", "text-on-primary-container");
      manualCalStatus.textContent = `2 titik kalibrasi siap (${manualCalRefCm.value} cm). Klik Ukur Ikan Sekarang.`;
      showToast("Kalibrasi manual 2 titik siap. Klik Ukur Ikan Sekarang.");
    }
  });
}

let lastSizeResult = null;
const stateLoading = document.getElementById("stateLoading");
const btnDownloadSizeCard = document.getElementById("btnDownloadSizeCard");

if (btnDownloadSizeCard) {
  btnDownloadSizeCard.addEventListener("click", () => {
    if (!lastSizeResult) return;
    const s = lastSizeResult;
    window.AquaUtils.downloadResultCard({
      title: "Kartu Hasil Morfometrik Ikan (YOLOv8-Seg + PCA)",
      badge: s.calibrated ? `TL ${s.tl_cm} cm` : `TL ${s.tl_px} px (Belum Terkalibrasi)`,
      badgeColor: s.calibrated ? "#066C79" : "#D97706",
      subtitle: s.aruco_detected
        ? `ArUco ID #${s.aruco_id} (${s.aruco_size_cm} cm)${s.tilt_ratio ? ` • R_tilt ${s.tilt_ratio}` : ""}`
        : s.calibration_method === "manual_2point"
        ? `Kalibrasi Manual 2 Titik (${s.aruco_size_cm} cm)`
        : "Mode Piksel & Rasio (Tanpa Kalibrasi cm)",
      metrics: [
        { label: "Total Length (TL)", value: s.calibrated ? `${s.tl_cm} cm (${s.tl_px} px)` : `${s.tl_px} px` },
        { label: "Fork Length (FL)", value: s.calibrated ? `${s.fl_cm} cm (FL/TL ${s.fl_tl_ratio})` : `${s.fl_px} px (FL/TL ${s.fl_tl_ratio})` },
        { label: "Standard Length (SL)", value: s.calibrated ? `${s.sl_cm} cm (SL/TL ${s.sl_tl_ratio})` : `${s.sl_px} px (SL/TL ${s.sl_tl_ratio})` },
        { label: "Tipe Ekor / Kategori", value: `${s.tail_type === "forked" ? "Bercagak (Forked)" : "Rata/Bulat"} • ${s.category}` },
      ],
      note: s.warning || "Ekstraksi morfometrik otomatis berbasis YOLOv8-Seg, PCA, dan kalibrasi skala 2D.",
      imageEl: previewImage,
      filename: `aqualens_morfometrik_${s.calibrated ? `${s.tl_cm}cm` : `${s.tl_px}px`}.png`,
    });
    showToast("Kartu ukuran PNG berhasil diunduh.");
  });
}

btnMeasure.addEventListener("click", async () => {
  if (!currentFile) return;
  clearError();
  btnMeasure.disabled = true;
  stateIdle.classList.add("hidden");
  stateResult.classList.add("hidden");
  if (stateLoading) stateLoading.classList.remove("hidden");
  const stopStepper = window.AquaUtils.startStepper(["sizeStep1", "sizeStep2", "sizeStep3"], 550);

  try {
    const fd = new FormData();
    fd.append("file", currentFile);
    fd.append("mode", "size");
    if (manualRoi && manualRoi.w > 5 && manualRoi.h > 5) {
      fd.append("roi_x", manualRoi.x.toFixed(2));
      fd.append("roi_y", manualRoi.y.toFixed(2));
      fd.append("roi_w", manualRoi.w.toFixed(2));
      fd.append("roi_h", manualRoi.h.toFixed(2));
    }
    if (manualCalPoints.length === 2 && manualCalRefCm && Number(manualCalRefCm.value) > 0) {
      fd.append("cal_x1", manualCalPoints[0].x.toFixed(2));
      fd.append("cal_y1", manualCalPoints[0].y.toFixed(2));
      fd.append("cal_x2", manualCalPoints[1].x.toFixed(2));
      fd.append("cal_y2", manualCalPoints[1].y.toFixed(2));
      fd.append("cal_ref_cm", Number(manualCalRefCm.value).toFixed(2));
    }

    const res = await fetch("/api/predict", { method: "POST", body: fd });
    const data = await window.AquaUtils.parseJsonSafe(res);
    if (!res.ok) throw new Error(data.detail || "Gagal mengukur ikan.");

    const s = data.size;
    if (!s) throw new Error("Data ukuran tidak tersedia.");
    lastSizeResult = s;

    if (stateLoading) stateLoading.classList.add("hidden");
    stateIdle.classList.add("hidden");
    stateResult.classList.remove("hidden");

    const fmtDim = (cmVal, pxVal) => (s.calibrated && cmVal !== null && cmVal !== undefined ? `${cmVal} cm` : `${pxVal} px`);
    sizeLengthText.textContent = fmtDim(s.tl_cm ?? s.length_cm, s.tl_px);
    if (sizeFlText) sizeFlText.textContent = fmtDim(s.fl_cm, s.fl_px);
    if (sizeSlText) sizeSlText.textContent = fmtDim(s.sl_cm, s.sl_px);
    sizeWidthText.textContent = fmtDim(s.width_cm, s.width_px);
    if (sizeTailText) sizeTailText.textContent = s.tail_type === "forked" ? "Ekor Bercagak (Forked)" : "Ekor Rata / Bulat (Non-Forked)";
    if (sizeRatioText) sizeRatioText.textContent = `FL/TL = ${s.fl_tl_ratio} • SL/TL = ${s.sl_tl_ratio}`;
    sizeCategoryText.textContent = `${s.category} — ${s.category_desc}`;
    sizeAreaText.textContent = s.calibrated && s.area_cm2 !== null ? `${s.area_cm2} cm²` : "Belum terkalibrasi";
    if (sizePcaText) sizePcaText.textContent = `${s.pca_angle_deg ?? 0}°`;
    sizeMsText.textContent = `${s.processing_ms} ms`;

    if (s.aruco_detected) {
      calibrationBadge.textContent = `ArUco ID #${s.aruco_id} (${s.aruco_size_cm} cm)`;
      calibrationBadge.className = "px-2.5 py-0.5 rounded-full text-xs font-semibold bg-success-container text-on-success-container";
    } else if (s.calibration_method === "manual_2point") {
      calibrationBadge.textContent = `Manual 2 Titik (${s.aruco_size_cm} cm)`;
      calibrationBadge.className = "px-2.5 py-0.5 rounded-full text-xs font-semibold bg-primary-container text-on-primary-container";
    } else {
      calibrationBadge.textContent = "Mode Piksel & Rasio";
      calibrationBadge.className = "px-2.5 py-0.5 rounded-full text-xs font-semibold bg-warning-container text-on-warning-container";
    }

    if (sizeTiltWarningBox) {
      if (s.tilt_warning) {
        sizeTiltWarningBox.textContent = `Kemiringan kamera terdeteksi (R_tilt = ${s.tilt_ratio} > 1.15). Ambil foto lebih tegak lurus dari atas agar hasil akurat.`;
        sizeTiltWarningBox.classList.remove("hidden");
      } else {
        sizeTiltWarningBox.classList.add("hidden");
      }
    }

    if (s.warning && !s.tilt_warning) {
      sizeWarningBox.textContent = s.warning;
      sizeWarningBox.classList.remove("hidden");
    } else {
      sizeWarningBox.classList.add("hidden");
    }

    // Draw ArUco polygon, manual 2-point line, and TL / FL / SL / Width lines
    const parts = [];
    if (s.aruco_detected && Array.isArray(s.aruco_box_pct)) {
      const pts = s.aruco_box_pct.map((pt) => `${pt.x_pct},${pt.y_pct}`).join(" ");
      parts.push(`<polygon points="${pts}" fill="rgba(16,185,129,0.22)" stroke="#10B981" stroke-width="0.6" />`);
      const p0 = s.aruco_box_pct[0];
      parts.push(`<text x="${p0.x_pct}" y="${Math.max(4, p0.y_pct - 1.5)}" fill="#10B981" font-size="3.0" font-weight="bold">ArUco #${s.aruco_id} (${s.aruco_size_cm}cm)</text>`);
    }
    if (s.manual_cal_line) {
      const { start, end, ref_cm } = s.manual_cal_line;
      parts.push(`<line x1="${start.x_pct}" y1="${start.y_pct}" x2="${end.x_pct}" y2="${end.y_pct}" stroke="#F59E0B" stroke-width="0.7" stroke-dasharray="1.4,0.8" />`);
      parts.push(`<circle cx="${start.x_pct}" cy="${start.y_pct}" r="1.2" fill="#F59E0B" /><circle cx="${end.x_pct}" cy="${end.y_pct}" r="1.2" fill="#F59E0B" />`);
      parts.push(`<text x="${(start.x_pct + end.x_pct) / 2}" y="${Math.max(4, (start.y_pct + end.y_pct) / 2 - 1.5)}" fill="#B45309" font-size="3.0" font-weight="bold" text-anchor="middle">Acuan ${ref_cm} cm</text>`);
    }
    if (s.length_line) {
      const { start, end } = s.length_line;
      parts.push(`<line x1="${start.x_pct}" y1="${start.y_pct}" x2="${end.x_pct}" y2="${end.y_pct}" stroke="#0B8494" stroke-width="0.75" />`);
      parts.push(`<text x="${(start.x_pct + end.x_pct) / 2}" y="${Math.max(4, (start.y_pct + end.y_pct) / 2 - 1.6)}" fill="#066C79" font-size="3.2" font-weight="bold" text-anchor="middle">TL ${fmtDim(s.tl_cm, s.tl_px)}</text>`);
    }
    if (s.fl_line && s.tail_type === "forked") {
      const { start, end } = s.fl_line;
      parts.push(`<line x1="${start.x_pct}" y1="${start.y_pct}" x2="${end.x_pct}" y2="${end.y_pct}" stroke="#10B981" stroke-width="0.6" stroke-dasharray="1.5,0.8" />`);
      parts.push(`<circle cx="${end.x_pct}" cy="${end.y_pct}" r="1.1" fill="#10B981" />`);
    }
    if (s.sl_line) {
      const { start, end } = s.sl_line;
      parts.push(`<line x1="${start.x_pct}" y1="${start.y_pct}" x2="${end.x_pct}" y2="${end.y_pct}" stroke="#6366F1" stroke-width="0.55" stroke-dasharray="0.8,0.8" />`);
      parts.push(`<circle cx="${end.x_pct}" cy="${end.y_pct}" r="1.1" fill="#6366F1" />`);
    }
    if (s.width_line) {
      const { start, end } = s.width_line;
      parts.push(`<line x1="${start.x_pct}" y1="${start.y_pct}" x2="${end.x_pct}" y2="${end.y_pct}" stroke="#F78E69" stroke-width="0.6" stroke-dasharray="1.2,0.8" />`);
    }
    sizeSvgLayer.innerHTML = parts.join("");
    sizeSvgLayer.classList.remove("hidden");
  } catch (err) {
    if (stateLoading) stateLoading.classList.add("hidden");
    stateIdle.classList.remove("hidden");
    showError(err.message || "Gagal memproses pengukuran.");
  } finally {
    stopStepper();
    btnMeasure.disabled = false;
  }
});

checkHealth();
