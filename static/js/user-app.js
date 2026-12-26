const serverStatus = document.getElementById("serverStatus");
const freshModeTabs = document.querySelectorAll(".fresh-mode-tab");
const modeActionHint = document.getElementById("modeActionHint");
const viewTabs = document.getElementById("viewTabs");
const viewTabBtns = document.querySelectorAll(".view-tab");
const canvasTitle = document.getElementById("canvasTitle");
const canvasHint = document.getElementById("canvasHint");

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
const patchLayer = document.getElementById("patchLayer");
const eyeLayer = document.getElementById("eyeLayer");
const eyeBbox = document.getElementById("eyeBbox");
const eyeLoupe = document.getElementById("eyeLoupe");
const eyeLoupeImg = document.getElementById("eyeLoupeImg");
const eyeLoupeTag = document.getElementById("eyeLoupeTag");
const roiLayer = document.getElementById("roiLayer");
const roiBox = document.getElementById("roiBox");
const scanOverlay = document.getElementById("scanOverlay");

const areaToolsBar = document.getElementById("areaToolsBar");
const btnToggleRoi = document.getElementById("btnToggleRoi");
const btnPlaceEye = document.getElementById("btnPlaceEye");
const eyeSizeControls = document.getElementById("eyeSizeControls");
const btnEyeShrink = document.getElementById("btnEyeShrink");
const btnEyeGrow = document.getElementById("btnEyeGrow");
const btnClearRoi = document.getElementById("btnClearRoi");
const eyeGradcamSection = document.getElementById("eyeGradcamSection");
const eyeGradcamGrid = document.getElementById("eyeGradcamGrid");
const btnReset = document.getElementById("btnReset");
const btnDetect = document.getElementById("btnDetect");
const errorBox = document.getElementById("errorBox");

const stateIdle = document.getElementById("stateIdle");
const stateLoading = document.getElementById("stateLoading");
const stateResult = document.getElementById("stateResult");

const overallCard = document.getElementById("overallCard");
const resultBadge = document.getElementById("resultBadge");
const processingBadge = document.getElementById("processingBadge");
const fusionNote = document.getElementById("fusionNote");
const gaugeCircle = document.getElementById("gaugeCircle");
const gaugeText = document.getElementById("gaugeText");
const resultRecommendation = document.getElementById("resultRecommendation");

const probSegarText = document.getElementById("probSegarText");
const probSegarBar = document.getElementById("probSegarBar");
const probKurangText = document.getElementById("probKurangText");
const probKurangBar = document.getElementById("probKurangBar");
const probBusukText = document.getElementById("probBusukText");
const probBusukBar = document.getElementById("probBusukBar");

const skinLabelText = document.getElementById("skinLabelText");
const skinConfText = document.getElementById("skinConfText");
const skinMetaText = document.getElementById("skinMetaText");
const skinDescText = document.getElementById("skinDescText");

const eyeCropThumb = document.getElementById("eyeCropThumb");
const eyeLabelText = document.getElementById("eyeLabelText");
const eyeConfText = document.getElementById("eyeConfText");
const eyeDescText = document.getElementById("eyeDescText");

const patchInspector = document.getElementById("patchInspector");
const patchPreviewCanvas = document.getElementById("patchPreviewCanvas");
const patchInsTitle = document.getElementById("patchInsTitle");
const patchInsBadge = document.getElementById("patchInsBadge");
const patchInsSegar = document.getElementById("patchInsSegar");
const patchInsKurang = document.getElementById("patchInsKurang");
const patchInsBusuk = document.getElementById("patchInsBusuk");

const btnCopyResult = document.getElementById("btnCopyResult");
const btnDownloadReport = document.getElementById("btnDownloadReport");
const recentHistoryList = document.getElementById("recentHistoryList");
const toast = document.getElementById("toast");

let selectedFreshMode = "freshness";
let currentFile = null;
let originalUrl = null;
let originalImgObj = null;
let overlayUrl = null;
let lastResult = null;
let cameraStream = null;
let roiMode = false;
let manualRoi = null;
let manualEyeRoi = null;
let dragStart = null;
let activePatchIdx = -1;

function showToast(msg) {
  toast.textContent = msg;
  toast.classList.remove("hidden");
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => toast.classList.add("hidden"), 2600);
}

function showError(msg) {
  errorBox.textContent = msg;
  errorBox.classList.remove("hidden");
}

function clearError() {
  errorBox.classList.add("hidden");
  errorBox.textContent = "";
}

function setResultView(state) {
  stateIdle.classList.toggle("hidden", state !== "idle");
  stateLoading.classList.toggle("hidden", state !== "loading");
  stateResult.classList.toggle("hidden", state !== "result");
}

function labelBadgeClasses(label) {
  if (label === "segar") return "bg-success-container text-on-success-container";
  if (label === "kurang_segar") return "bg-warning-container text-on-warning-container";
  return "bg-error-container text-on-error-container";
}

function labelStrokeColor(label) {
  if (label === "segar") return "#10B981";
  if (label === "kurang_segar") return "#F59E0B";
  return "#EF4444";
}

async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    if (data.status === "ok") {
      serverStatus.innerHTML = '<span class="w-2 h-2 rounded-full bg-fresh-emerald" aria-hidden="true"></span><span>Model Siap</span>';
      serverStatus.className = "inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-success-container text-on-success-container text-xs font-semibold";
    }
  } catch {
    serverStatus.innerHTML = '<span class="w-2 h-2 rounded-full bg-spoiled-rose" aria-hidden="true"></span><span>Koneksi Terputus</span>';
    serverStatus.className = "inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-error-container text-on-error-container text-xs font-semibold";
  }
}

async function loadRecentHistory() {
  const sec = document.getElementById("recentHistorySection");
  try {
    const res = await fetch("/api/history?limit=4&mode=freshness");
    const data = await res.json();
    if (!data.authenticated) {
      if (sec) sec.classList.add("hidden");
      return;
    }
    if (sec) sec.classList.remove("hidden");
    const items = data.items || [];
    if (!items.length) {
      recentHistoryList.innerHTML = '<span class="text-xs text-on-surface-variant col-span-full">Belum ada riwayat pemeriksaan kesegaran di akun Anda.</span>';
      return;
    }
    const esc = window.AquaUtils.escapeHtml;
    recentHistoryList.innerHTML = items.map((it) => {
      const lbl = it.overall_label === "segar" ? "Segar" : it.overall_label === "kurang_segar" ? "Kurang Segar" : "Busuk";
      const badgeCls = labelBadgeClasses(it.overall_label);
      return `
        <div class="p-3 rounded-md bg-surface-container-low border border-outline flex flex-col gap-1.5">
          <div class="flex items-center justify-between gap-2">
            <span class="px-2 py-0.5 rounded-full text-[11px] font-bold ${badgeCls}">${lbl}</span>
            <span class="text-[11px] text-on-surface-variant tabular-nums">${esc((it.created_at || "").slice(11, 16))}</span>
          </div>
          <div class="text-xs font-semibold text-on-surface truncate">${esc(it.filename || "Foto Ikan")}</div>
          <div class="flex justify-between text-[11px] text-on-surface-variant tabular-nums">
            <span>Gabungan: ${it.overall_confidence ?? "-"}%</span>
            <span>Kulit/Mata: ${it.skin_confidence ?? "-"}% / ${it.eye_confidence ?? "-"}%</span>
          </div>
        </div>
      `;
    }).join("");
  } catch {
    recentHistoryList.innerHTML = '<span class="text-xs text-on-surface-variant">Gagal memuat riwayat.</span>';
  }
}

const speciesScopeText = document.getElementById("speciesScopeText");

function syncModeControls() {
  if (modeActionHint) {
    if (selectedFreshMode === "eye") {
      modeActionHint.textContent = "Fokus mata ikan (close-up atau geser bulatan biru ke mata)";
    } else if (selectedFreshMode === "skin") {
      modeActionHint.textContent = "Fokus kulit badan (Kembung/Makarel, Nila, Tuna)";
    } else {
      modeActionHint.textContent = "Gabungan kulit & mata (Kembung/Makarel, Nila, Tuna)";
    }
  }
  if (speciesScopeText) {
    if (selectedFreshMode === "eye") {
      speciesScopeText.innerHTML = 'Mode <strong class="text-on-surface">Khusus Mata</strong> menilai kejernihan kornea dan pupil, sehingga lebih fleksibel digunakan untuk berbagai jenis ikan mentah.';
    } else {
      speciesScopeText.innerHTML = 'Analisis kulit saat ini mendukung <strong class="text-on-surface">Ikan Kembung (Makarel)</strong>, <strong class="text-on-surface">Ikan Nila</strong>, dan <strong class="text-on-surface">Ikan Tuna</strong> mentah. Untuk ikan jenis lain (misalnya kakap merah atau lele), pilih mode <strong class="text-on-surface">Khusus Mata</strong> agar hasil lebih akurat.';
    }
  }
  const hasPhoto = Boolean(currentFile);
  if (areaToolsBar) areaToolsBar.classList.toggle("hidden", !hasPhoto);
  btnToggleRoi.classList.toggle("hidden", !hasPhoto || selectedFreshMode === "eye");
  if (btnPlaceEye) {
    btnPlaceEye.classList.toggle("hidden", !hasPhoto || selectedFreshMode === "skin");
  }
}

freshModeTabs.forEach((btn) => {
  btn.addEventListener("click", () => {
    selectedFreshMode = btn.dataset.freshMode;
    freshModeTabs.forEach((b) => {
      const active = b === btn;
      b.setAttribute("aria-selected", active ? "true" : "false");
      b.className = active
        ? "fresh-mode-tab px-3 py-2 rounded bg-primary text-on-primary text-xs font-semibold whitespace-nowrap transition-colors"
        : "fresh-mode-tab px-3 py-2 rounded text-on-surface-variant hover:bg-surface-container-low text-xs font-semibold whitespace-nowrap transition-colors";
    });
    syncModeControls();
  });
});

function setActiveView(viewName) {
  viewTabBtns.forEach((b) => {
    const active = b.dataset.view === viewName;
    b.className = active
      ? "view-tab px-2.5 py-1.5 rounded text-xs font-semibold bg-primary-container text-on-primary-container"
      : "view-tab px-2.5 py-1.5 rounded text-xs font-semibold text-on-surface-variant hover:bg-surface-container-low";
  });

  if (viewName === "mask" && overlayUrl) {
    previewImage.src = overlayUrl;
  } else if (originalUrl) {
    previewImage.src = originalUrl;
  }

  patchLayer.classList.toggle("hidden", viewName !== "patch" && viewName !== "both");
  eyeLayer.classList.toggle("hidden", viewName !== "eye" && viewName !== "both");
  if (eyeLoupe) eyeLoupe.classList.toggle("hidden", viewName !== "eye");
}

viewTabBtns.forEach((b) => b.addEventListener("click", () => setActiveView(b.dataset.view)));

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
    if (blob) {
      loadSelectedFile(new File([blob], "kamera_ikan.jpg", { type: "image/jpeg" }));
    }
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
  if (file.size > 10 * 1024 * 1024) {
    showError("Ukuran berkas melebihi batas 10 MB.");
    return;
  }

  stopCamera();
  if (originalUrl && originalUrl.startsWith("blob:")) URL.revokeObjectURL(originalUrl);
  currentFile = file;
  originalUrl = URL.createObjectURL(file);
  originalImgObj = new Image();
  originalImgObj.src = originalUrl;
  overlayUrl = null;
  lastResult = null;
  manualEyeRoi = null;
  activePatchIdx = -1;

  clearRoi();
  patchLayer.innerHTML = "";
  patchInspector.classList.add("hidden");

  previewImage.src = originalUrl;
  dropzone.classList.add("hidden");
  cameraBox.classList.add("hidden");
  previewBox.classList.remove("hidden");
  viewTabs.classList.add("hidden");
  canvasTitle.classList.remove("hidden");
  btnReset.classList.remove("hidden");
  btnDetect.disabled = false;
  syncModeControls();
  setActiveView("original");
  setResultView("idle");
}

btnReset.addEventListener("click", () => {
  clearError();
  stopCamera();
  if (originalUrl && originalUrl.startsWith("blob:")) URL.revokeObjectURL(originalUrl);
  currentFile = null;
  originalUrl = null;
  originalImgObj = null;
  overlayUrl = null;
  lastResult = null;
  manualEyeRoi = null;
  fileInput.value = "";
  clearRoi();
  eyeLayer.classList.add("hidden");
  if (eyeSizeControls) eyeSizeControls.classList.add("hidden");
  if (eyeGradcamSection) eyeGradcamSection.classList.add("hidden");
  if (btnPlaceEye) btnPlaceEye.classList.remove("bg-primary-container", "text-on-primary-container");
  previewBox.classList.add("hidden");
  cameraBox.classList.add("hidden");
  dropzone.classList.remove("hidden");
  viewTabs.classList.add("hidden");
  canvasTitle.classList.remove("hidden");
  btnToggleRoi.classList.add("hidden");
  if (btnPlaceEye) btnPlaceEye.classList.add("hidden");
  if (areaToolsBar) areaToolsBar.classList.add("hidden");
  btnReset.classList.add("hidden");
  btnDetect.disabled = true;
  setResultView("idle");
});

btnToggleRoi.addEventListener("click", () => {
  roiMode = !roiMode;
  if (roiMode) {
    setActiveView("original");
    roiLayer.classList.remove("hidden");
    btnToggleRoi.classList.add("bg-primary-container", "text-on-primary-container");
    if (btnPlaceEye) btnPlaceEye.classList.remove("bg-primary-container", "text-on-primary-container");
    canvasHint.textContent = "Seret kotak di atas badan ikan untuk menandai area patch kulit secara manual.";
    canvasHint.classList.remove("hidden");
  } else {
    roiLayer.classList.add("hidden");
    btnToggleRoi.classList.remove("bg-primary-container", "text-on-primary-container");
  }
});

function makeSquareEyeRoi(cxPct, cyPct, sideFrac = 0.22) {
  const natW = (originalImgObj && originalImgObj.naturalWidth) || previewImage.naturalWidth || 4;
  const natH = (originalImgObj && originalImgObj.naturalHeight) || previewImage.naturalHeight || 3;
  const minDim = Math.min(natW, natH);
  const clampedFrac = Math.max(0.10, Math.min(0.85, sideFrac));
  const sidePx = clampedFrac * minDim;
  const wPct = Math.min(98, (sidePx / natW) * 100);
  const hPct = Math.min(98, (sidePx / natH) * 100);
  const xPct = Math.max(0, Math.min(100 - wPct, cxPct - wPct / 2));
  const yPct = Math.max(0, Math.min(100 - hPct, cyPct - hPct / 2));
  return { x_pct: xPct, y_pct: yPct, w_pct: wPct, h_pct: hPct, side_frac: clampedFrac };
}

function applyEyeBboxStyle(box) {
  if (!box) return;
  eyeBbox.style.left = `${box.x_pct}%`;
  eyeBbox.style.top = `${box.y_pct}%`;
  eyeBbox.style.width = `${box.w_pct}%`;
  eyeBbox.style.height = `${box.h_pct}%`;
}

function renderEyeGradcam(eye) {
  if (!eyeGradcamSection || !eyeGradcamGrid) return;
  const modelsList = (eye && Array.isArray(eye.per_model) ? eye.per_model : []).filter((m) => m.gradcam_image);
  if (!modelsList.length && eye && eye.gradcam_image) {
    modelsList.push({
      name: eye.model_used || "Model Mata",
      display_label: eye.display_label,
      confidence: eye.confidence,
      gradcam_image: eye.gradcam_image,
    });
  }
  if (!modelsList.length) {
    eyeGradcamSection.classList.add("hidden");
    eyeGradcamGrid.innerHTML = "";
    return;
  }
  const esc = window.AquaUtils.escapeHtml;
  eyeGradcamGrid.className = modelsList.length === 1 ? "grid grid-cols-1 max-w-[160px] gap-2" : "grid grid-cols-3 gap-2";
  eyeGradcamGrid.innerHTML = modelsList
    .map((m) => {
      const shortName = esc(String(m.name || "Model").replace(" v3 (Mata)", ""));
      return `
        <div class="flex flex-col gap-1 p-1.5 rounded bg-surface-container border border-outline text-center">
          <img src="${m.gradcam_image}" alt="Grad-CAM ${shortName}" class="w-full aspect-square object-cover rounded border border-outline" />
          <span class="text-[10px] font-bold text-on-surface truncate" title="${shortName}">${shortName}</span>
          <span class="text-[10px] font-semibold text-primary tabular-nums">${esc(m.display_label)} (${m.confidence}%)</span>
        </div>`;
    })
    .join("");
  eyeGradcamSection.classList.remove("hidden");
}

if (btnPlaceEye) {
  btnPlaceEye.addEventListener("click", () => {
    roiMode = false;
    roiLayer.classList.add("hidden");
    btnToggleRoi.classList.remove("bg-primary-container", "text-on-primary-container");

    if (!manualEyeRoi) {
      manualEyeRoi = makeSquareEyeRoi(30, 45, 0.24);
    } else {
      const cx = manualEyeRoi.x_pct + manualEyeRoi.w_pct / 2;
      const cy = manualEyeRoi.y_pct + manualEyeRoi.h_pct / 2;
      manualEyeRoi = makeSquareEyeRoi(cx, cy, manualEyeRoi.side_frac || 0.24);
    }
    applyEyeBboxStyle(manualEyeRoi);
    eyeLayer.classList.remove("hidden");
    if (eyeSizeControls) eyeSizeControls.classList.remove("hidden");
    if (eyeLoupe && !lastResult) eyeLoupe.classList.add("hidden");
    btnPlaceEye.classList.add("bg-primary-container", "text-on-primary-container");
    btnClearRoi.classList.remove("hidden");
    canvasHint.textContent = "Geser bulatan crop 1:1 tepat ke bola mata ikan (gunakan −/+ untuk atur ukuran), lalu klik Cek Kesegaran Sekarang.";
    canvasHint.classList.remove("hidden");
  });
}

function adjustEyeCropSize(delta) {
  if (!manualEyeRoi) return;
  const cx = manualEyeRoi.x_pct + manualEyeRoi.w_pct / 2;
  const cy = manualEyeRoi.y_pct + manualEyeRoi.h_pct / 2;
  const curFrac = manualEyeRoi.side_frac || 0.24;
  manualEyeRoi = makeSquareEyeRoi(cx, cy, curFrac + delta);
  applyEyeBboxStyle(manualEyeRoi);
}

if (btnEyeShrink) btnEyeShrink.addEventListener("click", () => adjustEyeCropSize(-0.05));
if (btnEyeGrow) btnEyeGrow.addEventListener("click", () => adjustEyeCropSize(0.05));

btnClearRoi.addEventListener("click", () => {
  clearRoi();
  manualEyeRoi = null;
  if (!lastResult) eyeLayer.classList.add("hidden");
  if (eyeSizeControls) eyeSizeControls.classList.add("hidden");
  if (btnPlaceEye) btnPlaceEye.classList.remove("bg-primary-container", "text-on-primary-container");
  canvasHint.classList.add("hidden");
  showToast("Area manual direset ke deteksi otomatis.");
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
    showToast("Area ikan ditandai. Klik Cek Kesegaran Sekarang.");
  } else {
    clearRoi();
  }
});

btnDetect.addEventListener("click", async () => {
  if (!currentFile) return;
  clearError();
  btnDetect.disabled = true;
  scanOverlay.classList.remove("hidden");
  setResultView("loading");
  const stopStepper = window.AquaUtils.startStepper(["loadingStep1", "loadingStep2", "loadingStep3"], 600);

  try {
    const fd = new FormData();
    fd.append("file", currentFile);
    fd.append("mode", selectedFreshMode);
    if (manualRoi && manualRoi.w > 5 && manualRoi.h > 5) {
      fd.append("roi_x", manualRoi.x.toFixed(2));
      fd.append("roi_y", manualRoi.y.toFixed(2));
      fd.append("roi_w", manualRoi.w.toFixed(2));
      fd.append("roi_h", manualRoi.h.toFixed(2));
    }
    if (manualEyeRoi) {
      fd.append("eye_roi_x", manualEyeRoi.x_pct.toFixed(2));
      fd.append("eye_roi_y", manualEyeRoi.y_pct.toFixed(2));
      fd.append("eye_roi_w", manualEyeRoi.w_pct.toFixed(2));
      fd.append("eye_roi_h", manualEyeRoi.h_pct.toFixed(2));
    }

    const res = await fetch("/api/predict", { method: "POST", body: fd });
    const data = await window.AquaUtils.parseJsonSafe(res);
    if (!res.ok) throw new Error(data.detail || "Gagal memproses gambar.");

    lastResult = data;
    renderResult(data);
    loadRecentHistory();
  } catch (err) {
    showError(err.message || "Terjadi kesalahan saat menganalisis foto.");
    setResultView("idle");
  } finally {
    stopStepper();
    scanOverlay.classList.add("hidden");
    btnDetect.disabled = false;
  }
});

function showPatchDetail(p, idx) {
  activePatchIdx = idx;
  Array.from(patchLayer.children).forEach((el, i) => {
    el.classList.toggle("ring-2", i === idx);
    el.classList.toggle("ring-white", i === idx);
    el.classList.toggle("bg-white/20", i === idx);
  });

  patchInspector.classList.remove("hidden");
  patchInsTitle.textContent = `Patch #${p.id}`;
  patchInsBadge.textContent = `${p.display_label} (${p.confidence}%)`;
  patchInsSegar.textContent = `${p.probabilities.segar ?? 0}%`;
  patchInsKurang.textContent = `${p.probabilities.kurang_segar ?? 0}%`;
  patchInsBusuk.textContent = `${p.probabilities.busuk ?? 0}%`;

  // Crop and draw the exact selected patch from originalImgObj
  if (originalImgObj && originalImgObj.complete && originalImgObj.naturalWidth > 0) {
    const ctx = patchPreviewCanvas.getContext("2d");
    const sx = (p.x_pct / 100) * originalImgObj.naturalWidth;
    const sy = (p.y_pct / 100) * originalImgObj.naturalHeight;
    const sw = (p.w_pct / 100) * originalImgObj.naturalWidth;
    const sh = (p.h_pct / 100) * originalImgObj.naturalHeight;
    ctx.clearRect(0, 0, patchPreviewCanvas.width, patchPreviewCanvas.height);
    ctx.drawImage(originalImgObj, sx, sy, sw, sh, 0, 0, patchPreviewCanvas.width, patchPreviewCanvas.height);
  }
}

function renderPatches(skin) {
  patchLayer.innerHTML = "";
  if (!skin || !skin.patches || !skin.patches.length) return;

  skin.patches.forEach((p, idx) => {
    const box = document.createElement("button");
    box.type = "button";
    box.style.left = `${p.x_pct}%`;
    box.style.top = `${p.y_pct}%`;
    box.style.width = `${p.w_pct}%`;
    box.style.height = `${p.h_pct}%`;
    const col = labelStrokeColor(p.label);
    box.style.borderColor = col;
    box.className = "absolute border-2 rounded-sm bg-black/10 hover:bg-black/25 transition-all flex items-start justify-start";
    box.innerHTML = `<span style="background:${col}" class="text-white text-[10px] font-bold px-1 leading-tight">K${p.id}</span>`;

    box.addEventListener("mouseenter", () => showPatchDetail(p, idx));
    box.addEventListener("click", () => showPatchDetail(p, idx));
    patchLayer.appendChild(box);
  });

  // Automatically preview Patch #1 right after detection
  showPatchDetail(skin.patches[0], 0);
}

function renderEyeOverlay(eye) {
  if (!eye) return;
  const b = eye.eye_box_pct || eye.eye_box;
  if (b) {
    eyeBbox.style.left = `${b.x_pct}%`;
    eyeBbox.style.top = `${b.y_pct}%`;
    eyeBbox.style.width = `${b.w_pct}%`;
    eyeBbox.style.height = `${b.h_pct}%`;
    manualEyeRoi = { ...b };
  }
  if (eye.eye_crop_image) {
    eyeLoupeImg.src = eye.eye_crop_image;
    eyeLoupeTag.textContent = `${eye.display_label} (${eye.confidence}%)`;
  }
}

// Make eye circle draggable onto the exact eye position and re-evaluate eye freshness
(function initDraggableEyeBox() {
  let dragging = false;
  let startMouse = null;
  let startBox = null;

  eyeBbox.addEventListener("pointerdown", (e) => {
    if (!manualEyeRoi) return;
    e.stopPropagation();
    e.preventDefault();
    eyeBbox.setPointerCapture(e.pointerId);
    dragging = true;
    startMouse = { x: e.clientX, y: e.clientY };
    startBox = { ...manualEyeRoi };
  });

  eyeBbox.addEventListener("pointermove", (e) => {
    if (!dragging || !startMouse || !startBox) return;
    const stageRect = eyeLayer.getBoundingClientRect();
    if (!stageRect.width || !stageRect.height) return;
    const dxPct = ((e.clientX - startMouse.x) / stageRect.width) * 100;
    const dyPct = ((e.clientY - startMouse.y) / stageRect.height) * 100;
    const nx = Math.max(0, Math.min(100 - startBox.w_pct, startBox.x_pct + dxPct));
    const ny = Math.max(0, Math.min(100 - startBox.h_pct, startBox.y_pct + dyPct));
    manualEyeRoi = { ...startBox, x_pct: nx, y_pct: ny };
    eyeBbox.style.left = `${nx}%`;
    eyeBbox.style.top = `${ny}%`;
  });

  eyeBbox.addEventListener("pointerup", async () => {
    if (!dragging) return;
    dragging = false;
    startMouse = null;
    if (!currentFile || !manualEyeRoi) return;

    // Jika belum pernah deteksi, cukup simpan posisi bulatan mata untuk dipakai saat klik Cek Kesegaran
    if (!lastResult) {
      showToast("Posisi bulatan mata disimpan. Klik Cek Kesegaran Sekarang.");
      return;
    }

    // Jika hasil sudah ada, evaluasi ulang kesegaran mata secara live pada posisi baru (~200ms)
    try {
      const fd = new FormData();
      fd.append("file", currentFile);
      fd.append("mode", "eye");
      fd.append("eye_roi_x", manualEyeRoi.x_pct.toFixed(2));
      fd.append("eye_roi_y", manualEyeRoi.y_pct.toFixed(2));
      fd.append("eye_roi_w", manualEyeRoi.w_pct.toFixed(2));
      fd.append("eye_roi_h", manualEyeRoi.h_pct.toFixed(2));
      const res = await fetch("/api/predict", { method: "POST", body: fd });
      const data = await window.AquaUtils.parseJsonSafe(res);
      if (res.ok && data.eye) {
        const eye = data.eye;
        eyeLabelText.textContent = eye.display_label;
        eyeConfText.textContent = `${eye.confidence}%`;
        eyeDescText.textContent = eye.description || eye.eye_description || "";
        if (eye.eye_crop_image) {
          eyeCropThumb.src = eye.eye_crop_image;
          eyeCropThumb.classList.remove("hidden");
          eyeLoupeImg.src = eye.eye_crop_image;
        }
        eyeLoupeTag.textContent = `${eye.display_label} (${eye.confidence}%)`;
        renderEyeGradcam(eye);
        showToast(`Area mata diperbarui: ${eye.display_label} (${eye.confidence}%)`);
      }
    } catch {
      // keep silent if transient
    }
  });
})();

function renderResult(data) {
  setResultView("result");
  viewTabs.classList.remove("hidden");
  canvasTitle.classList.add("hidden");

  const overall = data.overall;
  const skin = data.skin;
  const eye = data.eye;

  if (skin && skin.overlay_image) overlayUrl = skin.overlay_image;

  if (overall) {
    overallCard.classList.remove("hidden");
    resultBadge.textContent = overall.display_label;
    resultBadge.className = `inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-sm font-bold ${labelBadgeClasses(overall.label)}`;
    processingBadge.textContent = `${data.total_processing_ms} ms`;
    fusionNote.textContent = overall.fusion_note || "";
    resultRecommendation.textContent = overall.recommendation;

    const conf = Math.max(0, Math.min(100, Number(overall.confidence || 0)));
    const circ = 97.4;
    gaugeCircle.style.strokeDashoffset = (circ - (conf / 100) * circ).toFixed(2);
    gaugeCircle.style.stroke = labelStrokeColor(overall.label);
    gaugeText.textContent = `${Math.round(conf)}%`;

    const p = overall.probabilities || {};
    probSegarText.textContent = `${p.segar ?? 0}%`;
    probSegarBar.style.width = `${p.segar ?? 0}%`;
    probKurangText.textContent = `${p.kurang_segar ?? 0}%`;
    probKurangBar.style.width = `${p.kurang_segar ?? 0}%`;
    probBusukText.textContent = `${p.busuk ?? 0}%`;
    probBusukBar.style.width = `${p.busuk ?? 0}%`;

    const lowConfEl = document.getElementById("lowConfidenceAlert");
    if (lowConfEl) {
      const sortedProbs = [Number(p.segar || 0), Number(p.kurang_segar || 0), Number(p.busuk || 0)].sort((a, b) => b - a);
      const margin = sortedProbs[0] - (sortedProbs[1] || 0);
      lowConfEl.classList.toggle("hidden", !(conf < 60 || margin < 12));
    }
  }

  if (skin) {
    skinLabelText.textContent = skin.display_label;
    skinConfText.textContent = `${skin.confidence}%`;
    skinMetaText.textContent = `${skin.n_patches} patch • ${skin.model_used}`;
    if (skinDescText) skinDescText.textContent = skin.description || "";
    renderPatches(skin);
  } else {
    skinLabelText.textContent = "Tidak dijalankan (Mode Mata)";
    skinConfText.textContent = "-";
    skinMetaText.textContent = "";
    if (skinDescText) skinDescText.textContent = "";
    patchLayer.innerHTML = "";
    patchInspector.classList.add("hidden");
  }

  if (eye) {
    eyeLabelText.textContent = eye.display_label;
    eyeConfText.textContent = `${eye.confidence}%`;
    eyeDescText.textContent = eye.description || eye.eye_description || "";
    if (eye.eye_crop_image) {
      eyeCropThumb.src = eye.eye_crop_image;
      eyeCropThumb.classList.remove("hidden");
    }
    renderEyeOverlay(eye);
    renderEyeGradcam(eye);
  } else {
    eyeLabelText.textContent = "Tidak tersedia";
    eyeConfText.textContent = "-";
    eyeDescText.textContent = "";
    eyeCropThumb.classList.add("hidden");
    renderEyeGradcam(null);
  }

  if (selectedFreshMode === "eye" || data.eye_only_detected || !skin) {
    setActiveView("eye");
    canvasHint.textContent = data.eye_only_detected && selectedFreshMode !== "eye"
      ? "Terdeteksi foto close-up mata saja — analisis difokuskan khusus pada mata ikan."
      : "Mode Khusus Mata Ikan: menampilkan area mata dan kaca pembesar zoom.";
  } else {
    setActiveView("both");
    canvasHint.textContent = (skin && skin.warning)
      ? skin.warning
      : "Kotak K1-K10 = Patch Kulit (klik untuk lihat potongannya) | Lingkaran biru putus-putus = Area Mata.";
  }
  canvasHint.classList.remove("hidden");
}

const btnDownloadCard = document.getElementById("btnDownloadCard");
if (btnDownloadCard) {
  btnDownloadCard.addEventListener("click", () => {
    if (!lastResult || !lastResult.overall) return;
    const ov = lastResult.overall;
    const p = ov.probabilities || {};
    window.AquaUtils.downloadResultCard({
      title: "Kartu Hasil Cek Kesegaran Ikan",
      badge: `${ov.display_label} (${Math.round(ov.confidence)}%)`,
      badgeColor: labelStrokeColor(ov.label),
      subtitle: ov.fusion_note || "Analisis Kesegaran AquaLens AI",
      metrics: [
        { label: "Probabilitas Segar", value: `${p.segar ?? 0}%` },
        { label: "Probabilitas Kurang Segar", value: `${p.kurang_segar ?? 0}%` },
        { label: "Probabilitas Busuk", value: `${p.busuk ?? 0}%` },
        { label: "Rincian Kulit / Mata", value: `${lastResult.skin ? lastResult.skin.display_label : "-"} / ${lastResult.eye ? lastResult.eye.display_label : "-"}` },
      ],
      note: ov.recommendation || "",
      imageEl: originalImgObj || previewImage,
      filename: `aqualens_kesegaran_${lastResult.inspection_id || "kartu"}.png`,
    });
    showToast("Kartu hasil PNG berhasil diunduh.");
  });
}

btnCopyResult.addEventListener("click", async () => {
  if (!lastResult) return;
  const lines = ["Ringkasan Kesegaran Ikan AquaLens"];
  if (lastResult.overall) lines.push(`Kesegaran Gabungan: ${lastResult.overall.display_label} (${lastResult.overall.confidence}%)`);
  if (lastResult.skin) lines.push(`Kulit: ${lastResult.skin.display_label} (${lastResult.skin.confidence}%)`);
  if (lastResult.eye) lines.push(`Mata: ${lastResult.eye.display_label} (${lastResult.eye.confidence}%)`);
  await navigator.clipboard.writeText(lines.join("\n"));
  showToast("Ringkasan hasil disalin ke clipboard.");
});

btnDownloadReport.addEventListener("click", () => {
  if (!lastResult) return;
  const blob = new Blob([JSON.stringify(lastResult, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `aqualens_kesegaran_${lastResult.inspection_id || "scan"}.json`;
  a.click();
});

checkHealth();
loadRecentHistory();
