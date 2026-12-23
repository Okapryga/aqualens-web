"""
Inference pipeline untuk deteksi kesegaran ikan (Hybrid DenseNet121 + 37 Fitur Klasik + SVM).
Mereplikasi secara identik:
  - 02_preprocessing.py  (resize 1024, segment_tray, auto_head_side, remove_head, erosi, patch 96x96)
  - 03_ekstraksi_fitur.py (37 fitur klasik + DenseNet121 ImageNet embedding 1024-d)
  - 06_model_e3_hybrid.py (sc_a, sc_b, pca, sc_z, penyeimbangan akar dimensi, SVC)
  - utils_project.py      (full_proba & rata-rata probabilitas patch -> foto)
"""

from __future__ import annotations

import base64
import io
import time
from pathlib import Path
from typing import Any

import cv2
import joblib
import numpy as np
from PIL import Image, ImageOps
from skimage.feature import graycomatrix, graycoprops, local_binary_pattern
import torch
import torch.nn as nn
from torchvision import models
from torchvision import transforms as T

from app.services.vision_base import BaseFishPredictor

# ==============================================================================
# KONSTANTA PIPELINE (IDENTIK DENGAN TRAINING)
# ==============================================================================
WORK_SIZE = 1024
HEAD_FRAC = 0.20
ERODE_SIZE = 9
PATCH_SIZE = 96
STRIDE = 64
MAX_PATCHES = 10
MIN_COV = 0.90
MAX_MASK_FRAC = 0.45

SPEC_V, SPEC_S = 235, 40
GLCM_PROPS = ["contrast", "dissimilarity", "homogeneity", "energy", "correlation", "ASM"]

IMNET_MEAN = [0.485, 0.456, 0.406]
IMNET_STD = [0.229, 0.224, 0.225]

LABEL_INFO = {
    "segar": {
        "display": "Segar",
        "recommendation": "Ikan dalam kondisi segar dan layak dikonsumsi atau diolah langsung.",
    },
    "kurang_segar": {
        "display": "Kurang Segar",
        "recommendation": "Kesegaran ikan mulai menurun. Sebaiknya segera dimasak matang atau periksa kembali bau dan tekstur dagingnya.",
    },
    "busuk": {
        "display": "Busuk",
        "recommendation": "Ikan terindikasi sudah tidak segar/busuk dan tidak disarankan untuk dikonsumsi.",
    },
}

SKIN_DESCRIPTIONS = {
    "segar": "Warna kulit dan sisik tampak cerah mengilap, tekstur rapat, dan tidak kusam atau berlendir tebal.",
    "kurang_segar": "Kilap permukaan kulit mulai memudar, warna sisik agak kusam, atau tekstur mulai melunak.",
    "busuk": "Permukaan kulit tampak kusam/pucat, warna memudar, dan tekstur menunjukkan tanda pembusukan.",
}


# ==============================================================================
# 1. PREPROCESSING (02_preprocessing.py)
# ==============================================================================
def decode_image_bytes(raw_bytes: bytes) -> np.ndarray:
    """Membaca bytes gambar dengan memperbaiki orientasi EXIF (foto HP) lalu konversi ke BGR."""
    pil_img = Image.open(io.BytesIO(raw_bytes))
    pil_img = ImageOps.exif_transpose(pil_img).convert("RGB")
    rgb = np.array(pil_img, dtype=np.uint8)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def resize_long_side(img: np.ndarray, long_side: int = WORK_SIZE) -> np.ndarray:
    h, w = img.shape[:2]
    scale = long_side / max(h, w)
    if abs(scale - 1.0) < 1e-3:
        return img
    interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
    return cv2.resize(img, (int(round(w * scale)), int(round(h * scale))), interpolation=interp)


def segment_tray(img: np.ndarray, factor: float = 1.0, use_border_bg: bool = False) -> np.ndarray:
    h, w = img.shape[:2]
    lab_img = cv2.cvtColor(cv2.GaussianBlur(img, (9, 9), 0), cv2.COLOR_BGR2LAB).astype(np.float32)

    if use_border_bg:
        # Estimasi warna latar dari pinggiran foto (6% tiap sisi) agar tetap akurat meski ikan besar
        bh, bw = max(4, int(0.06 * h)), max(4, int(0.06 * w))
        border_pixels = np.concatenate([
            lab_img[:bh, :, :].reshape(-1, 3),
            lab_img[-bh:, :, :].reshape(-1, 3),
            lab_img[:, :bw, :].reshape(-1, 3),
            lab_img[:, -bw:, :].reshape(-1, 3),
        ], axis=0)
        bg = np.median(border_pixels, axis=0)
    else:
        bg = np.median(lab_img.reshape(-1, 3), axis=0)

    d = np.sqrt(((lab_img[..., 1:] - bg[1:]) ** 2).sum(-1) + (0.6 * (lab_img[..., 0] - bg[0])) ** 2)
    d8 = np.clip(d / max(float(np.percentile(d, 99.5)), 1e-6) * 255, 0, 255).astype(np.uint8)
    otsu_t, _ = cv2.threshold(d8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    _, m = cv2.threshold(d8, factor * otsu_t, 255, cv2.THRESH_BINARY)

    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k)

    ke = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (21, 21))
    core = cv2.erode(m, ke)
    n, lab, stats, cent = cv2.connectedComponentsWithStats(core, connectivity=8)

    best, best_area = 0, 0
    for strict in (True, False):
        for i in range(1, n):
            x, y, cw, ch, area = stats[i]
            if strict and (x <= 1 or y <= 1 or x + cw >= w - 1 or y + ch >= h - 1):
                continue
            cx, cy = cent[i]
            if not (0.15 * w < cx < 0.85 * w and 0.15 * h < cy < 0.85 * h):
                continue
            if area > best_area:
                best, best_area = i, area
        if best:
            break

    if best == 0:
        return np.zeros_like(m)

    comp = np.where(lab == best, 255, 0).astype(np.uint8)
    m = cv2.bitwise_and(cv2.dilate(comp, ke), m)
    kc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, kc)

    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(m)
    cv2.drawContours(filled, cnts, -1, 255, thickness=cv2.FILLED)
    return filled


def _mask_touches_too_many_borders(mask: np.ndarray) -> bool:
    """Cek apakah mask menempel di >=3 sisi tepi foto (tanda yang terambil justru background)."""
    top = (mask[0, :] > 0).mean() > 0.15
    bottom = (mask[-1, :] > 0).mean() > 0.15
    left = (mask[:, 0] > 0).mean() > 0.15
    right = (mask[:, -1] > 0).mean() > 0.15
    return (int(top) + int(bottom) + int(left) + int(right)) >= 3


def segment_grabcut(img: np.ndarray, roi_pct: tuple[float, float, float, float] | None = None) -> np.ndarray:
    """Segmentasi objek ikan dengan GrabCut cepat (diperkecil dulu agar ~150 ms).
    Berfungsi baik untuk latar non-nampan (meja, es, piring, pasar) maupun pilihan area manual."""
    h, w = img.shape[:2]
    scale = min(1.0, 360.0 / max(h, w))
    sw, sh = max(32, int(round(w * scale))), max(32, int(round(h * scale)))
    small = cv2.resize(img, (sw, sh), interpolation=cv2.INTER_AREA)

    if roi_pct is not None:
        rx, ry, rw, rh = roi_pct
        x0 = max(1, min(sw - 10, int(round(rx / 100.0 * sw))))
        y0 = max(1, min(sh - 10, int(round(ry / 100.0 * sh))))
        cw = max(8, min(sw - x0 - 1, int(round(rw / 100.0 * sw))))
        ch = max(8, min(sh - y0 - 1, int(round(rh / 100.0 * sh))))
        rect = (x0, y0, cw, ch)
    else:
        mx, my = max(4, int(0.06 * sw)), max(4, int(0.06 * sh))
        rect = (mx, my, sw - 2 * mx, sh - 2 * my)

    gc_mask = np.zeros((sh, sw), np.uint8)
    bgd = np.zeros((1, 65), np.float64)
    fgd = np.zeros((1, 65), np.float64)
    try:
        if roi_pct is None:
            # Tandai tepi luar 3% sebagai background pasti & area tengah 35% sebagai probable foreground
            gc_mask[:, :] = cv2.GC_PR_BGD
            mx_i, my_i = max(2, int(0.08 * sw)), max(2, int(0.08 * sh))
            gc_mask[my_i : sh - my_i, mx_i : sw - mx_i] = cv2.GC_PR_FGD
            bx, by = max(1, int(0.03 * sw)), max(1, int(0.03 * sh))
            gc_mask[:by, :] = cv2.GC_BGD
            gc_mask[-by:, :] = cv2.GC_BGD
            gc_mask[:, :bx] = cv2.GC_BGD
            gc_mask[:, -bx:] = cv2.GC_BGD
            cv2.grabCut(small, gc_mask, None, bgd, fgd, 4, cv2.GC_INIT_WITH_MASK)
        else:
            cv2.grabCut(small, gc_mask, rect, bgd, fgd, 4, cv2.GC_INIT_WITH_RECT)
    except cv2.error:
        return np.zeros((h, w), np.uint8)

    bin_small = np.where((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)

    # Ambil komponen terbesar yang dominan
    n, lab, stats, _ = cv2.connectedComponentsWithStats(bin_small, connectivity=8)
    if n <= 1:
        return np.zeros((h, w), np.uint8)
    best = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    bin_small = np.where(lab == best, 255, 0).astype(np.uint8)

    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
    bin_small = cv2.morphologyEx(bin_small, cv2.MORPH_CLOSE, k_close)
    cnts, _ = cv2.findContours(bin_small, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled_small = np.zeros_like(bin_small)
    cv2.drawContours(filled_small, cnts, -1, 255, thickness=cv2.FILLED)

    return cv2.resize(filled_small, (w, h), interpolation=cv2.INTER_NEAREST)


def auto_head_side(mask: np.ndarray) -> str:
    ys, xs = np.where(mask > 0)
    if len(xs) == 0:
        return "left"
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    crop = mask[y0:y1, x0:x1] > 0
    if (x1 - x0) >= (y1 - y0):
        n = max(1, int(0.3 * crop.shape[1]))
        return "left" if crop[:, :n].sum() >= crop[:, -n:].sum() else "right"
    n = max(1, int(0.3 * crop.shape[0]))
    return "top" if crop[:n].sum() >= crop[-n:].sum() else "bottom"


def remove_head(mask: np.ndarray, side: str, frac: float = HEAD_FRAC) -> np.ndarray:
    m = mask.copy()
    ys, xs = np.where(m > 0)
    if len(xs) == 0:
        return m
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    if side == "left":
        m[:, : x0 + int(frac * (x1 - x0))] = 0
    elif side == "right":
        m[:, x1 - int(frac * (x1 - x0)):] = 0
    elif side == "top":
        m[: y0 + int(frac * (y1 - y0)), :] = 0
    elif side == "bottom":
        m[y1 - int(frac * (y1 - y0)):, :] = 0
    return m


def _select_spread_candidates(cands: list[tuple[int, int]], k: int) -> list[tuple[int, int]]:
    """Pilih maksimal k kandidat patch yang tersebar merata di seluruh badan ikan (farthest-point)."""
    if len(cands) <= k:
        return cands
    pts = np.array(cands, dtype=np.float32)
    # Mulai dari titik paling dekat ke pusat massa badan ikan
    centroid = pts.mean(axis=0)
    first = int(np.argmin(((pts - centroid) ** 2).sum(axis=1)))
    chosen = [first]
    min_dist = ((pts - pts[first]) ** 2).sum(axis=1)

    for _ in range(k - 1):
        nxt = int(np.argmax(min_dist))
        chosen.append(nxt)
        d_new = ((pts - pts[nxt]) ** 2).sum(axis=1)
        min_dist = np.minimum(min_dist, d_new)

    chosen.sort()
    return [cands[i] for i in chosen]


def extract_patches(img: np.ndarray, body_mask: np.ndarray) -> list[tuple[int, int, int, np.ndarray]]:
    """Mengambil patch persegi STRICT di dalam area badan ikan (tidak keluar dari bentuk ikan).
    Mengembalikan list of (x, y, box_size, crop_96x96)."""
    ys, xs = np.where(body_mask > 0)
    if len(xs) == 0:
        return []
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()) + 1, int(ys.min()), int(ys.max()) + 1
    H, W = img.shape[:2]

    # Coba dulu ukuran standar 96x96 dengan syarat ketat 100% di dalam badan ikan (1.00 -> 0.98 -> 0.95)
    for box_size in (PATCH_SIZE, 72, 56):
        stride = max(24, box_size // 3)
        for min_cov in (1.0, 0.98, 0.95):
            cands = []
            for y in range(y0, max(y1 - box_size, y0) + 1, stride):
                for x in range(x0, max(x1 - box_size, x0) + 1, stride):
                    if y + box_size > H or x + box_size > W:
                        continue
                    if (body_mask[y : y + box_size, x : x + box_size] > 0).mean() >= min_cov:
                        cands.append((x, y))
            if cands:
                picked = _select_spread_candidates(cands, MAX_PATCHES)
                out = []
                for x, y in picked:
                    crop = img[y : y + box_size, x : x + box_size].copy()
                    if box_size != PATCH_SIZE:
                        crop = cv2.resize(crop, (PATCH_SIZE, PATCH_SIZE), interpolation=cv2.INTER_CUBIC)
                    out.append((x, y, box_size, crop))
                return out

    return []


def extract_center_fallback_patches(img: np.ndarray) -> list[tuple[int, int, int, np.ndarray]]:
    """Fallback terakhir jika semua segmentasi gagal."""
    H, W = img.shape[:2]
    if H < PATCH_SIZE or W < PATCH_SIZE:
        crop = cv2.resize(img, (PATCH_SIZE, PATCH_SIZE), interpolation=cv2.INTER_AREA)
        return [(0, 0, min(H, W), crop)]

    x0, x1 = int(0.25 * W), int(0.75 * W)
    y0, y1 = int(0.25 * H), int(0.75 * H)
    cands = []
    for y in range(y0, max(y1 - PATCH_SIZE, y0) + 1, STRIDE):
        for x in range(x0, max(x1 - PATCH_SIZE, x0) + 1, STRIDE):
            if y + PATCH_SIZE <= H and x + PATCH_SIZE <= W:
                cands.append((x, y))

    if not cands:
        cx = max(0, (W - PATCH_SIZE) // 2)
        cy = max(0, (H - PATCH_SIZE) // 2)
        return [(cx, cy, PATCH_SIZE, img[cy : cy + PATCH_SIZE, cx : cx + PATCH_SIZE].copy())]

    picked = _select_spread_candidates(cands, MAX_PATCHES)
    return [(x, y, PATCH_SIZE, img[y : y + PATCH_SIZE, x : x + PATCH_SIZE].copy()) for x, y in picked]


# ==============================================================================
# 2. EKSTRAKSI 37 FITUR KLASIK (03_ekstraksi_fitur.py)
# ==============================================================================
def extract_glcm_features(gray: np.ndarray) -> list[float]:
    g = (gray // 8).astype(np.uint8)
    glcm = graycomatrix(
        g,
        distances=[1, 3],
        angles=[0, np.pi / 4, np.pi / 2, 3 * np.pi / 4],
        levels=32,
        symmetric=True,
        normed=True,
    )
    out = []
    for d_i in range(2):
        for pr in GLCM_PROPS:
            out.append(float(graycoprops(glcm, pr)[d_i].mean()))
    return out


def extract_classical_single(bgr: np.ndarray) -> np.ndarray:
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

    feats: list[float] = []
    for c in range(3):
        feats += [float(lab[..., c].mean()), float(lab[..., c].std())]

    S, V = hsv[..., 1], hsv[..., 2]
    hr = hsv[..., 0] * (2 * np.pi / 180.0)
    feats += [
        float(S.mean()),
        float(S.std()),
        float(V.mean()),
        float(V.std()),
        float(np.cos(hr).mean()),
        float(np.sin(hr).mean()),
    ]

    feats += extract_glcm_features(gray)

    lbp = local_binary_pattern(gray, 8, 1, method="uniform")
    hist, _ = np.histogram(lbp, bins=np.arange(0, 11), density=True)
    feats += hist.tolist()

    feats.append(float(((V > SPEC_V) & (S < SPEC_S)).mean()))
    feats.append(float(np.log1p(cv2.Laplacian(gray, cv2.CV_64F).var())))
    feats.append(float((cv2.Canny(gray, 50, 150) > 0).mean()))

    return np.nan_to_num(np.array(feats, dtype=np.float32))


# ==============================================================================
# 3. FUNGSI PROBABILITAS (utils_project.py)
# ==============================================================================
def full_proba(model, X: np.ndarray, n_classes: int = 3) -> np.ndarray:
    if hasattr(model, "predict_proba"):
        p = model.predict_proba(X)
    elif hasattr(model, "decision_function"):
        d = np.asarray(model.decision_function(X), dtype=np.float64)
        if d.ndim == 1:
            d = np.column_stack([-d, d])
        e = np.exp(d - d.max(axis=1, keepdims=True))
        p = e / e.sum(axis=1, keepdims=True)
    else:
        raise ValueError(f"Model {type(model).__name__} tidak memiliki predict_proba atau decision_function.")
    out = np.zeros((len(X), n_classes), dtype=np.float64)
    out[:, model.classes_] = p
    return out


# ==============================================================================
# 4. VISUALISASI AREA PATCH YANG DIANALISIS
# ==============================================================================
def render_overlay_base64(
    img: np.ndarray,
    mask: np.ndarray | None,
    body: np.ndarray | None,
    patches: list[tuple[int, int, int, np.ndarray]],
    patch_preds: list[int],
) -> str:
    """Membuat gambar preview dengan kontur badan ikan & kotak patch berwarna sesuai prediksi patch."""
    vis = img.copy()
    if mask is not None and mask.sum() > 0:
        c1, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(vis, c1, -1, (160, 220, 120), 2)
    if body is not None and body.sum() > 0:
        c2, _ = cv2.findContours(body, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(vis, c2, -1, (255, 170, 50), 2)

    # Warna BGR per kelas: 0=hijau (segar), 1=oranye (kurang segar), 2=merah (busuk)
    colors = {0: (80, 200, 60), 1: (0, 180, 255), 2: (60, 70, 235)}
    for (x, y, bsize, _), cls_idx in zip(patches, patch_preds):
        col = colors.get(cls_idx, (255, 255, 255))
        cv2.rectangle(vis, (x, y), (x + bsize, y + bsize), col, 3)

    ok, buf = cv2.imencode(".jpg", vis, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    if not ok:
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


# ==============================================================================
# 5. PREDICTOR CLASS (MENDUKUNG HYBRID V2 TERBARU, DENSENET121 FINE-TUNE, & HYBRID LAMA)
# ==============================================================================
class FishFreshnessPredictor(BaseFishPredictor):
    def __init__(
        self,
        hybrid_model_path: Path,
        finetune_dir: Path | None = None,
        hybrid_v2_dir: Path | None = None,
    ):
        super().__init__()
        self.class_names: list[str] = ["segar", "kurang_segar", "busuk"]
        self.eval_tf = T.Compose([
            T.Resize((224, 224)),
            T.ToTensor(),
            T.Normalize(IMNET_MEAN, IMNET_STD),
        ])

        self.hybrid_model_path = hybrid_model_path
        self.finetune_dir = finetune_dir
        self.hybrid_v2_dir = hybrid_v2_dir

        # 1. Model Kulit Terbaru: Hybrid v2 (SVM / RF + DenseNet121 Frozen)
        self._hybrid_v2_loaded = False
        self.v2_sc_a = self.v2_sc_b = self.v2_pca = self.v2_sc_z = None
        self.v2_svm = self.v2_rf = None
        self.v2_cnn = None
        if hybrid_v2_dir is not None and (hybrid_v2_dir / "model_hybrid_svm_densenet121.joblib").is_file():
            self._ensure_hybrid_v2_loaded()

        # 2. Model Opsional: E2 DenseNet121 Fine-Tune (5-Fold Ensemble)
        self.finetune_models: list[nn.Module] = []
        if finetune_dir is not None and finetune_dir.is_dir():
            pt_files = sorted(finetune_dir.glob("fold*_densenet121.pt"))
            for pt in pt_files:
                net = models.densenet121(weights=None)
                net.classifier = nn.Linear(net.classifier.in_features, len(self.class_names))
                state = torch.load(pt, map_location=self.device, weights_only=True)
                net.load_state_dict(state)
                net.eval().to(self.device)
                self.finetune_models.append(net)

        # 3. Hybrid v1 lama (dimuat lazy saat dipilih)
        self._hybrid_loaded = False
        self.bundle = None
        self.sc_a = self.sc_b = self.pca = self.sc_z = self.clf = None
        self.cnn = None

    @property
    def hybrid_v2_ready(self) -> bool:
        return self._hybrid_v2_loaded
        self.backbone_name = "densenet121"

        if not self._hybrid_v2_loaded and not self.finetune_models:
            self._ensure_hybrid_loaded()

    @property
    def default_engine(self) -> str:
        if self._hybrid_v2_loaded:
            return "hybrid_v2"
        return "finetune" if self.finetune_models else "hybrid"

    @property
    def available_engines(self) -> list[dict[str, str]]:
        engines = []
        if self._hybrid_v2_loaded:
            engines.append({
                "id": "hybrid_v2",
                "name": "Hybrid SVM + DenseNet121 Fine-Tuned (Terbaru)",
            })
            if self.v2_rf is not None:
                engines.append({
                    "id": "hybrid_v2_rf",
                    "name": "Hybrid RF + DenseNet121 Fine-Tuned (Terbaru)",
                })
        if self.finetune_models:
            engines.append({
                "id": "finetune",
                "name": f"DenseNet121 Fine-Tune ({len(self.finetune_models)}-Fold)",
            })
        if self.hybrid_model_path.is_file():
            engines.append({
                "id": "hybrid",
                "name": "Hybrid SVM + DenseNet121 (v1)",
            })
        return engines

    def _ensure_hybrid_v2_loaded(self):
        if self._hybrid_v2_loaded or self.hybrid_v2_dir is None:
            return
        d = self.hybrid_v2_dir
        self.v2_sc_a = joblib.load(d / "scaler_klasik_hybrid.joblib")
        self.v2_sc_b = joblib.load(d / "scaler_cnn_hybrid.joblib")
        self.v2_pca = joblib.load(d / "pca_cnn_hybrid.joblib")
        self.v2_sc_z = joblib.load(d / "scaler_pca_hybrid.joblib")
        self.v2_svm = joblib.load(d / "model_hybrid_svm_densenet121.joblib")
        rf_path = d / "model_hybrid_rf_densenet121.joblib"
        if rf_path.is_file():
            self.v2_rf = joblib.load(rf_path)

        cfg_path = d / "model_config_hybrid.json"
        self.v2_config: dict[str, Any] = {}
        if cfg_path.is_file():
            import json
            self.v2_config = json.loads(cfg_path.read_text(encoding="utf-8"))

        weight_name = str(self.v2_config.get("cnn_weight_file") or "web_densenet121_finetuned.pt")
        ft_weight_path = d / weight_name
        if ft_weight_path.is_file():
            cnn = models.densenet121(weights=None)
            cnn.classifier = nn.Linear(cnn.classifier.in_features, len(self.class_names))
            sd = torch.load(ft_weight_path, map_location=self.device, weights_only=True)
            if isinstance(sd, dict) and "model_state_dict" in sd:
                sd = sd["model_state_dict"]
            cnn.load_state_dict(sd, strict=True)
            cnn.classifier = nn.Identity()
            self.v2_cnn_mode = "finetuned_best_fold"
        else:
            cnn = models.densenet121(weights=models.DenseNet121_Weights.IMAGENET1K_V1)
            cnn.classifier = nn.Identity()
            self.v2_cnn_mode = "frozen_imagenet"

        self.v2_cnn = cnn.eval().to(self.device)
        self._hybrid_v2_loaded = True

    @torch.no_grad()
    def _predict_patches_hybrid_v2(self, crops_bgr: list[np.ndarray], use_rf: bool = False) -> np.ndarray:
        """Pipeline Hybrid v2 (scaler_klasik, scaler_cnn, pca_cnn, scaler_pca, SVM/RF)."""
        self._ensure_hybrid_v2_loaded()
        Xc = np.stack([extract_classical_single(c) for c in crops_bgr], axis=0)
        batch = self._crops_to_tensor(crops_bgr)
        Xe = self.v2_cnn(batch).cpu().numpy().astype(np.float32)

        A = self.v2_sc_a.transform(Xc)
        Z = self.v2_pca.transform(self.v2_sc_b.transform(Xe))
        H = np.hstack([
            A / np.sqrt(A.shape[1]),
            self.v2_sc_z.transform(Z) / np.sqrt(Z.shape[1]),
        ])
        clf = self.v2_rf if (use_rf and self.v2_rf is not None) else self.v2_svm
        return full_proba(clf, H, len(self.class_names))

    def _ensure_hybrid_loaded(self):
        if self._hybrid_loaded:
            return
        if not self.hybrid_model_path.is_file():
            raise FileNotFoundError(f"File model hybrid tidak ditemukan: {self.hybrid_model_path}")

        self.bundle = joblib.load(self.hybrid_model_path)
        self.sc_a = self.bundle["sc_a"]
        self.sc_b = self.bundle["sc_b"]
        self.pca = self.bundle["pca"]
        self.sc_z = self.bundle["sc_z"]
        self.clf = self.bundle["clf"]
        self.class_names = list(self.bundle.get("class_names", self.class_names))
        self.backbone_name = str(self.bundle.get("backbone", "densenet121")).lower()

        if self.backbone_name == "densenet121":
            cnn = models.densenet121(weights=models.DenseNet121_Weights.IMAGENET1K_V1)
            cnn.classifier = nn.Identity()
        elif self.backbone_name == "efficientnet_b0":
            cnn = models.efficientnet_b0(weights=models.EfficientNet_B0_Weights.IMAGENET1K_V1)
            cnn.classifier = nn.Identity()
        else:
            raise ValueError(f"Backbone tidak didukung: {self.backbone_name}")

        self.cnn = cnn.eval().to(self.device)
        self._hybrid_loaded = True

    def _crops_to_tensor(self, crops_bgr: list[np.ndarray]) -> torch.Tensor:
        tensors = []
        for bgr in crops_bgr:
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            tensors.append(self.eval_tf(Image.fromarray(rgb)))
        return torch.stack(tensors, dim=0).to(self.device)

    @torch.no_grad()
    def _predict_patches_finetune(self, crops_bgr: list[np.ndarray]) -> np.ndarray:
        """Ensemble 5-fold DenseNet121 Fine-Tune (rata-rata softmax seluruh fold)."""
        batch = self._crops_to_tensor(crops_bgr)
        probs_sum = np.zeros((len(crops_bgr), len(self.class_names)), dtype=np.float64)
        for net in self.finetune_models:
            logits = net(batch)
            probs_sum += torch.softmax(logits, dim=1).cpu().numpy()
        return probs_sum / len(self.finetune_models)

    @torch.no_grad()
    def _predict_patches_hybrid(self, crops_bgr: list[np.ndarray]) -> np.ndarray:
        """Pipeline E3 Hybrid SVM (37 fitur klasik + DenseNet121 ImageNet + PCA + SVC)."""
        self._ensure_hybrid_loaded()
        Xc = np.stack([extract_classical_single(c) for c in crops_bgr], axis=0)
        batch = self._crops_to_tensor(crops_bgr)
        Xe = self.cnn(batch).cpu().numpy().astype(np.float32)

        A = self.sc_a.transform(Xc)
        Z = self.pca.transform(self.sc_b.transform(Xe))
        H = np.hstack([
            A / np.sqrt(A.shape[1]),
            self.sc_z.transform(Z) / np.sqrt(Z.shape[1]),
        ])
        return full_proba(self.clf, H, len(self.class_names))

    def _mask_to_body_and_patches(
        self, img: np.ndarray, mask: np.ndarray, max_frac: float = 0.65
    ) -> tuple[np.ndarray | None, list[tuple[int, int, int, np.ndarray]]]:
        if mask is None or mask.sum() == 0:
            return None, []
        frac = float((mask > 0).mean())
        if frac < 0.02 or frac > max_frac:
            return None, []
        if _mask_touches_too_many_borders(mask):
            return None, []
        side = auto_head_side(mask)
        body_raw = remove_head(mask, side, HEAD_FRAC)
        # Erosi lebih dalam (15x15) agar sirip/tepi tidak masuk patch; fallback ke 9x9 bila ikan tipis
        body = cv2.erode(body_raw, np.ones((15, 15), np.uint8))
        patches = extract_patches(img, body)
        if not patches:
            body = cv2.erode(body_raw, np.ones((ERODE_SIZE, ERODE_SIZE), np.uint8))
            patches = extract_patches(img, body)
        return body, patches

    def predict(
        self,
        raw_bytes: bytes,
        roi_pct: tuple[float, float, float, float] | None = None,
        engine: str | None = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()

        chosen_engine = (engine or self.default_engine).lower()
        if chosen_engine == "finetune" and not self.finetune_models:
            chosen_engine = "hybrid"

        img = decode_image_bytes(raw_bytes)
        img = resize_long_side(img, WORK_SIZE)

        patches: list[tuple[int, int, int, np.ndarray]] = []
        used_mask: np.ndarray | None = None
        used_body: np.ndarray | None = None
        warning: str | None = None
        segmentation_mode = "tray_segmented"

        if roi_pct is not None:
            # Mode pilihan area manual oleh user -> GrabCut fokus di dalam kotak pilihan
            mask = segment_grabcut(img, roi_pct=roi_pct)
            body, cand_patches = self._mask_to_body_and_patches(img, mask, max_frac=0.85)
            if cand_patches:
                patches, used_mask, used_body = cand_patches, mask, body
                segmentation_mode = "manual_roi_grabcut"
            else:
                # Fallback ketat di dalam kotak ROI yang digambar user
                h, w = img.shape[:2]
                rx, ry, rw, rh = roi_pct
                x0 = max(0, int(rx / 100.0 * w))
                y0 = max(0, int(ry / 100.0 * h))
                x1 = min(w, int((rx + rw) / 100.0 * w))
                y1 = min(h, int((ry + rh) / 100.0 * h))
                roi_mask = np.zeros((h, w), np.uint8)
                roi_mask[y0:y1, x0:x1] = 255
                patches = extract_patches(img, roi_mask)
                used_mask, used_body = roi_mask, roi_mask
                segmentation_mode = "manual_roi_box"
        else:
            # Tier 1: Segmentasi nampan standar (identik 02_preprocessing.py) + varian border-bg
            for use_border in (False, True):
                for fac in (1.0, 0.7):
                    mask = segment_tray(img, fac, use_border_bg=use_border)
                    max_f = MAX_MASK_FRAC if not use_border else 0.65
                    body, cand_patches = self._mask_to_body_and_patches(img, mask, max_frac=max_f)
                    if cand_patches:
                        patches, used_mask, used_body = cand_patches, mask, body
                        segmentation_mode = "border_segmented" if use_border else "tray_segmented"
                        break
                if patches:
                    break

            # Tier 2: GrabCut otomatis untuk latar bebas (meja, piring, es, foto close-up)
            if not patches:
                mask = segment_grabcut(img, roi_pct=None)
                body, cand_patches = self._mask_to_body_and_patches(img, mask, max_frac=0.75)
                if cand_patches:
                    patches, used_mask, used_body = cand_patches, mask, body
                    segmentation_mode = "grabcut_segmented"

        if not patches:
            segmentation_mode = "center_fallback"
            patches = extract_center_fallback_patches(img)
            warning = (
                "Bentuk ikan sulit dipisahkan otomatis dari latar. "
                "Gunakan tombol 'Tandai Area Ikan' untuk memilih badan ikan secara manual."
            )

        crops = [crop for _, _, _, crop in patches]

        # Tahap 2 & 3: Prediksi per patch sesuai engine terpilih
        if chosen_engine == "hybrid_v2" and self._hybrid_v2_loaded:
            patch_probs = self._predict_patches_hybrid_v2(crops, use_rf=False)
            model_used = "Hybrid SVM + DenseNet121 (Terbaru)"
        elif chosen_engine == "hybrid_v2_rf" and self._hybrid_v2_loaded:
            patch_probs = self._predict_patches_hybrid_v2(crops, use_rf=True)
            model_used = "Hybrid RF + DenseNet121 (Terbaru)"
        elif chosen_engine == "finetune" and self.finetune_models:
            patch_probs = self._predict_patches_finetune(crops)
            model_used = f"DenseNet121 Fine-Tune ({len(self.finetune_models)}-Fold)"
        else:
            patch_probs = self._predict_patches_hybrid(crops)
            model_used = "Hybrid SVM + DenseNet121 (v1)"

        patch_preds = patch_probs.argmax(axis=1).tolist()

        # Tahap 4: Agregasi patch -> foto (rata-rata probabilitas, utils_project.py)
        mean_probs = patch_probs.mean(axis=0)
        pred_idx = int(np.argmax(mean_probs))
        pred_key = self.class_names[pred_idx]
        info = LABEL_INFO.get(pred_key, {"display": pred_key, "recommendation": ""})

        overlay_b64 = render_overlay_base64(img, used_mask, used_body, patches, patch_preds)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)

        img_h, img_w = img.shape[:2]
        patch_details = []
        for idx, ((x, y, bsize, _), probs_row, cls_idx) in enumerate(zip(patches, patch_probs, patch_preds)):
            p_key = self.class_names[cls_idx]
            p_info = LABEL_INFO.get(p_key, {"display": p_key})
            patch_details.append({
                "id": idx + 1,
                "x_pct": round(x / img_w * 100, 2),
                "y_pct": round(y / img_h * 100, 2),
                "w_pct": round(bsize / img_w * 100, 2),
                "h_pct": round(bsize / img_h * 100, 2),
                "label": p_key,
                "display_label": p_info["display"],
                "confidence": round(float(probs_row[cls_idx]) * 100, 1),
                "probabilities": {
                    name: round(float(probs_row[i]) * 100, 1)
                    for i, name in enumerate(self.class_names)
                },
            })

        return {
            "label": pred_key,
            "display_label": info["display"],
            "description": SKIN_DESCRIPTIONS.get(pred_key, info["recommendation"]),
            "recommendation": info["recommendation"],
            "confidence": round(float(mean_probs[pred_idx]) * 100, 1),
            "probabilities": {
                name: round(float(mean_probs[i]) * 100, 1)
                for i, name in enumerate(self.class_names)
            },
            "n_patches": len(patches),
            "patches": patch_details,
            "model_used": model_used,
            "engine": chosen_engine,
            "segmentation_mode": segmentation_mode,
            "warning": warning,
            "overlay_image": overlay_b64,
            "processing_ms": elapsed_ms,
        }
