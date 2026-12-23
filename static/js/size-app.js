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
  sizeSvgLayer.innerHTML = "";
  sizeSvgLayer.classList.add("hidden");

  previewImage.src = originalUrl;
  dropzone.classList.add("hidden");
  cameraBox.classList.add("hidden");
  previewBox.classList.remove("hidden");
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
  previewBox.classList.add("hidden");
  dropzone.classList.remove("hidden");
  btnToggleRoi.classList.add("hidden");
  btnReset.classList.add("hidden");
  btnMeasure.disabled = true;
  stateIdle.classList.remove("hidden");
  stateResult.classList.add("hidden");
});

btnToggleRoi.addEventListener("click", () => {
  roiMode = !roiMode;
  if (roiMode) {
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

let lastSizeResult = null;
const stateLoading = document.getElementById("stateLoading");
const btnDownloadSizeCard = document.getElementById("btnDownloadSizeCard");

if (btnDownloadSizeCard) {
  btnDownloadSizeCard.addEventListener("click", () => {
    if (!lastSizeResult) return;
    const s = lastSizeResult;
    window.AquaUtils.downloadResultCard({
      title: "Kartu Hasil Pengukuran Dimensi Ikan",
      badge: `${s.length_cm} cm × ${s.width_cm} cm`,
      badgeColor: "#066C79",
      subtitle: s.aruco_detected ? `Kalibrasi ArUco ID #${s.aruco_id} (${s.aruco_size_cm} cm)` : `Estimasi Nampan (${s.ref_width_cm} cm)`,
      metrics: [
        { label: "Panjang Total", value: `${s.length_cm} cm` },
        { label: "Lebar Badan", value: `${s.width_cm} cm` },
        { label: "Kategori Ukuran", value: `${s.category} (${s.category_desc})` },
        { label: "Luas Kontur", value: `${s.area_cm2} cm²` },
      ],
      note: s.warning || "Pengukuran otomatis berbasis kalibrasi marker ArUco AquaLens AI.",
      imageEl: previewImage,
      filename: `aqualens_ukuran_${s.length_cm}cm.png`,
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

    const res = await fetch("/api/predict", { method: "POST", body: fd });
    const data = await window.AquaUtils.parseJsonSafe(res);
    if (!res.ok) throw new Error(data.detail || "Gagal mengukur ikan.");

    const s = data.size;
    if (!s) throw new Error("Data ukuran tidak tersedia.");
    lastSizeResult = s;

    if (stateLoading) stateLoading.classList.add("hidden");
    stateIdle.classList.add("hidden");
    stateResult.classList.remove("hidden");

    sizeLengthText.textContent = `${s.length_cm} cm`;
    sizeWidthText.textContent = `${s.width_cm} cm`;
    if (sizeWeightText) sizeWeightText.textContent = `${s.est_weight_g} g`;
    sizeCategoryText.textContent = `${s.category} — ${s.category_desc}`;
    sizeAreaText.textContent = `${s.area_cm2} cm²`;
    sizeMsText.textContent = `${s.processing_ms} ms`;

    if (s.aruco_detected) {
      calibrationBadge.textContent = `ArUco ID #${s.aruco_id} (${s.aruco_size_cm} cm)`;
      calibrationBadge.className = "px-2.5 py-0.5 rounded-full text-xs font-semibold bg-success-container text-on-success-container";
    } else {
      calibrationBadge.textContent = `Estimasi Nampan (${s.ref_width_cm} cm)`;
      calibrationBadge.className = "px-2.5 py-0.5 rounded-full text-xs font-semibold bg-warning-container text-on-warning-container";
    }

    if (s.warning) {
      sizeWarningBox.textContent = s.warning;
      sizeWarningBox.classList.remove("hidden");
    } else {
      sizeWarningBox.classList.add("hidden");
    }

    // Draw ArUco polygon and length/width lines
    const parts = [];
    if (s.aruco_detected && Array.isArray(s.aruco_box_pct)) {
      const pts = s.aruco_box_pct.map((pt) => `${pt.x_pct},${pt.y_pct}`).join(" ");
      parts.push(`<polygon points="${pts}" fill="rgba(16,185,129,0.22)" stroke="#10B981" stroke-width="0.6" />`);
      const p0 = s.aruco_box_pct[0];
      parts.push(`<text x="${p0.x_pct}" y="${Math.max(4, p0.y_pct - 1.5)}" fill="#10B981" font-size="3.2" font-weight="bold">ArUco #${s.aruco_id}</text>`);
    }
    if (s.length_line) {
      const { start, end } = s.length_line;
      parts.push(`<line x1="${start.x_pct}" y1="${start.y_pct}" x2="${end.x_pct}" y2="${end.y_pct}" stroke="#0B8494" stroke-width="0.7" />`);
      const mx = (start.x_pct + end.x_pct) / 2;
      const my = (start.y_pct + end.y_pct) / 2 - 1.5;
      parts.push(`<text x="${mx}" y="${my}" fill="#066C79" font-size="3.5" font-weight="bold" text-anchor="middle">${s.length_cm} cm</text>`);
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
