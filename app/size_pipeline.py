"""
Modul 3 — Pipeline Estimasi Panjang Morfometrik Ikan Berbasis YOLOv8-Seg, PCA, & Kalibrasi Skala 2D.

Mengimplementasikan alur lengkap:
1. Koreksi orientasi EXIF otomatis + segmentasi instan YOLOv8-Seg (`retina_masks=True`)
   dengan pembersihan morfologi (closing + opening) dan validasi rasio luas kontur (0,5% - 75%).
2. Normalisasi orientasi sumbu tubuh menggunakan Principal Component Analysis (PCA).
3. Pemindaian profil ketebalan vertikal untuk ekstraksi simultan:
   - Total Length (TL), Fork Length (FL), Standard Length (SL),
   - Tipe ekor (forked / non_forked) serta rasio proporsi bebas skala (FL/TL, SL/TL).
4. Kalibrasi skala 2D Auto-First:
   - Prioritas 1: ArUco Multi-ID (`DICT_4X4_50`: ID 0 = 5,0 cm; ID 1 = 15,0 cm)
     + CORNER_REFINE_SUBPIX + pemeriksaan kemiringan kamera (R_tilt > 1,15).
   - Prioritas 2: Kalibrasi manual dua titik berbasis jarak Euclidean.
   - Prioritas 3 (Graceful Degradation): tanpa menebak sentimeter; mengembalikan piksel & rasio FL/TL, SL/TL.
"""

from __future__ import annotations

import io
import logging
import math
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageOps

from app.pipeline import (
    WORK_SIZE,
    resize_long_side,
    segment_grabcut,
    segment_tray,
)

logger = logging.getLogger("aqualens.size")

try:
    from ultralytics import YOLO

    HAS_ULTRALYTICS = True
except ImportError:
    YOLO = None  # type: ignore[assignment]
    HAS_ULTRALYTICS = False

_YOLO_CACHE: dict[str, Any] = {}

ARUCO_DICTS: dict[str, int] = {
    "DICT_4X4_50": cv2.aruco.DICT_4X4_50,
    "DICT_4X4_100": cv2.aruco.DICT_4X4_100,
    "DICT_5X5_50": cv2.aruco.DICT_5X5_50,
    "DICT_5X5_100": cv2.aruco.DICT_5X5_100,
    "DICT_6X6_250": cv2.aruco.DICT_6X6_250,
}

# Pemetaan ukuran fisik ArUco Multi-ID (cm) sesuai protokol kalibrasi 2D
ARUCO_MULTI_ID_CM: dict[int, float] = {
    0: 5.0,
    1: 15.0,
}

TILT_RATIO_THRESHOLD: float = 1.15
MIN_MASK_AREA_RATIO: float = 0.005
MAX_MASK_AREA_RATIO: float = 0.75


def decode_exif_bgr(raw_bytes: bytes) -> np.ndarray:
    """Membaca citra dengan koreksi orientasi EXIF otomatis dan mengembalikan array BGR."""
    with Image.open(io.BytesIO(raw_bytes)) as pil_im:
        pil_im = ImageOps.exif_transpose(pil_im).convert("RGB")
        rgb = np.asarray(pil_im, dtype=np.uint8)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def load_yolo_size_model(model_path: Path | None):
    """Memuat dan men-cache model YOLOv8s-Seg untuk segmentasi badan ikan."""
    if not HAS_ULTRALYTICS or model_path is None or not model_path.is_file():
        return None
    key = str(model_path.resolve())
    if key not in _YOLO_CACHE:
        _YOLO_CACHE[key] = YOLO(key)
        logger.info("Model segmentasi ukuran YOLOv8s-Seg dimuat dari %s", model_path.name)
    return _YOLO_CACHE[key]


def clean_and_validate_mask(mask: np.ndarray) -> np.ndarray | None:
    """Morfologi closing+opening elips, ambil kontur terbesar, dan validasi geometri (0,5% - 75%, anti-4-tepi)."""
    if mask is None or mask.size == 0:
        return None
    h, w = mask.shape[:2]
    bin_mask = (mask > 0).astype(np.uint8) * 255
    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    k_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    cleaned = cv2.morphologyEx(bin_mask, cv2.MORPH_CLOSE, k_close)
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, k_open)

    cnts, _ = cv2.findContours(cleaned, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    largest = max(cnts, key=cv2.contourArea)
    out = np.zeros((h, w), dtype=np.uint8)
    cv2.drawContours(out, [largest], -1, 255, thickness=cv2.FILLED)

    area_ratio = float((out > 0).sum()) / float(max(h * w, 1))
    if not (MIN_MASK_AREA_RATIO <= area_ratio <= MAX_MASK_AREA_RATIO):
        return None

    x, y, bw, bh = cv2.boundingRect(largest)
    touches_all_four = (x <= 1) and (y <= 1) and (x + bw >= w - 1) and (y + bh >= h - 1)
    if touches_all_four:
        return None

    return out


def segment_fish_yolo(
    img: np.ndarray,
    model_path: Path | None,
    conf: float = 0.25,
) -> tuple[np.ndarray | None, float | None]:
    """Menjalankan YOLOv8-Seg dengan retina_masks=True dan mengembalikan mask tervalidasi + confidence."""
    model = load_yolo_size_model(model_path)
    if model is None:
        return None, None

    h, w = img.shape[:2]
    results = model.predict(img, conf=conf, retina_masks=True, verbose=False)
    if not results or results[0].masks is None or len(results[0].masks.data) == 0:
        return None, None

    r0 = results[0]
    masks_np = r0.masks.data.cpu().numpy()
    confs = r0.boxes.conf.cpu().numpy() if r0.boxes is not None else np.ones(len(masks_np))

    best_idx = int(np.argmax(confs))
    raw_mask = (masks_np[best_idx] > 0.5).astype(np.uint8) * 255
    if raw_mask.shape[:2] != (h, w):
        raw_mask = cv2.resize(raw_mask, (w, h), interpolation=cv2.INTER_NEAREST)

    valid_mask = clean_and_validate_mask(raw_mask)
    if valid_mask is None:
        return None, None
    return valid_mask, round(float(confs[best_idx]) * 100, 1)


def _size_category(length_cm: float | None) -> tuple[str, str]:
    if length_cm is None:
        return "Belum Terkalibrasi", "Tambahkan kartu ArUco atau kalibrasi manual 2 titik untuk satuan cm."
    if length_cm < 18.0:
        return "Kecil", "Ukuran porsi kecil / ekonomis (< 18 cm)."
    if length_cm <= 26.0:
        return "Sedang", "Ukuran standar konsumsi pasar (18–26 cm)."
    return "Besar", "Ukuran jumbo / grade premium (> 26 cm)."


def detect_aruco_marker(
    img: np.ndarray,
    aruco_dict_name: str = "DICT_4X4_50",
) -> dict[str, Any] | None:
    """Mendeteksi marker ArUco dengan CORNER_REFINE_SUBPIX dan menghitung tilt ratio (s_maks / s_min)."""
    dict_id = ARUCO_DICTS.get(aruco_dict_name, cv2.aruco.DICT_4X4_50)
    dictionary = cv2.aruco.getPredefinedDictionary(dict_id)
    params = cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    detector = cv2.aruco.ArucoDetector(dictionary, params)

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    corners, ids, _ = detector.detectMarkers(gray)
    if ids is None or len(corners) == 0:
        return None

    best_idx = 0
    best_area = -1.0
    for idx, c in enumerate(corners):
        pts = c.reshape(4, 2)
        area = float(cv2.contourArea(pts))
        if area > best_area:
            best_area = area
            best_idx = idx

    pts = corners[best_idx].reshape(4, 2)
    marker_id = int(ids[best_idx][0])
    sides = [float(np.linalg.norm(pts[(i + 1) % 4] - pts[i])) for i in range(4)]
    avg_side_px = float(np.mean(sides))
    if avg_side_px < 8.0:
        return None

    min_side = max(min(sides), 1e-6)
    tilt_ratio = round(max(sides) / min_side, 3)

    return {
        "id": marker_id,
        "corners": pts,
        "avg_side_px": avg_side_px,
        "tilt_ratio": tilt_ratio,
        "tilt_warning": tilt_ratio > TILT_RATIO_THRESHOLD,
    }


def extract_morphometrics_pca(mask: np.ndarray) -> dict[str, Any]:
    """
    Normalisasi orientasi siluet ikan berbasis PCA + pemindaian profil ketebalan vertikal
    untuk mengekstrak TL, FL, SL, lebar badan, tipe ekor (forked/non_forked), dan koordinat garis ukur
    yang dipetakan balik ke ruang koordinat citra asli.
    """
    h, w = mask.shape[:2]
    ys, xs = np.where(mask > 0)
    if len(xs) < 20:
        raise ValueError("Siluet ikan terlalu kecil untuk analisis morfometrik PCA.")

    pts = np.column_stack([xs.astype(np.float64), ys.astype(np.float64)])
    centroid = pts.mean(axis=0)
    centered = pts - centroid
    cov = np.cov(centered.T)
    eigvals, eigvecs = np.linalg.eigh(cov)
    # Vektor eigen utama (nilai eigen terbesar berada di indeks 1)
    v1 = eigvecs[:, 1]
    angle_rad = math.atan2(float(v1[1]), float(v1[0]))
    angle_deg = math.degrees(angle_rad)

    # Kanvas rotasi diperluas agar ujung mulut & ekor tidak terpotong
    diag = int(math.ceil(math.hypot(w, h))) + 20
    rot_m = cv2.getRotationMatrix2D((float(centroid[0]), float(centroid[1])), angle_deg, 1.0)
    rot_m[0, 2] += (diag / 2.0) - float(centroid[0])
    rot_m[1, 2] += (diag / 2.0) - float(centroid[1])

    rotated = cv2.warpAffine(mask, rot_m, (diag, diag), flags=cv2.INTER_NEAREST, borderValue=0)
    inv_m = cv2.invertAffineTransform(rot_m)

    ry, rx = np.where(rotated > 0)
    x_min, x_max = int(rx.min()), int(rx.max())
    span_x = max(x_max - x_min, 1)

    # Hitung profil ketebalan vertikal h(x) pada setiap kolom
    raw_h = np.zeros(span_x + 1, dtype=np.float32)
    y_tops = np.zeros(span_x + 1, dtype=np.float32)
    y_bots = np.zeros(span_x + 1, dtype=np.float32)
    for idx in range(span_x + 1):
        col = rotated[:, x_min + idx]
        nz = np.where(col > 0)[0]
        if len(nz) > 0:
            y_tops[idx] = float(nz[0])
            y_bots[idx] = float(nz[-1])
            raw_h[idx] = float(nz[-1] - nz[0] + 1)

    # Pemulusan moving average berjendela ganjil
    win = max(5, int(round(span_x * 0.03)))
    if win % 2 == 0:
        win += 1
    kernel = np.ones(win, dtype=np.float32) / float(win)
    smooth_h = np.convolve(raw_h, kernel, mode="same")

    # Tentukan arah kepala vs ekor (ekor memiliki penyempitan pangkal lebih kecil di 30% ujung)
    q = max(1, int(0.30 * len(smooth_h)))
    left_min = float(np.min(smooth_h[max(1, int(0.08 * len(smooth_h))):q])) if q > 2 else float(smooth_h[0])
    right_min = float(np.min(smooth_h[-q:max(len(smooth_h) - int(0.08 * len(smooth_h)), len(smooth_h) - q + 1)])) if q > 2 else float(smooth_h[-1])
    flipped = False
    if left_min < right_min:
        # Ekor berada di kiri -> balikkan array agar kepala di kiri (x_min) dan ekor di kanan (x_max)
        flipped = True
        smooth_h = smooth_h[::-1]
        raw_h = raw_h[::-1]
        y_tops = y_tops[::-1]
        y_bots = y_bots[::-1]

    def _idx_to_rot_x(i: int) -> float:
        return float(x_max - i) if flipped else float(x_min + i)

    # Lebar badan maksimum pada area badan (15% - 65%)
    b_start = max(0, int(0.15 * span_x))
    b_end = max(b_start + 1, int(0.65 * span_x))
    w_idx = b_start + int(np.argmax(smooth_h[b_start:b_end]))
    width_px = float(raw_h[w_idx])

    # Standard Length (SL): titik minimum ketebalan pangkal ekor di rentang 65% - 92%
    sl_start = max(1, int(0.65 * span_x))
    sl_end = max(sl_start + 1, min(span_x, int(0.92 * span_x)))
    sl_idx = sl_start + int(np.argmin(smooth_h[sl_start:sl_end]))

    # Fork Length (FL): pindai dari sl_idx ke ujung ekor mencari kolom pertama yang terbelah >= 2 segmen
    fl_idx = span_x
    tail_type = "non_forked"
    for i in range(sl_idx + 1, span_x):
        col_x = int(round(_idx_to_rot_x(i)))
        col = rotated[:, col_x] > 0
        # Hitung jumlah segmen kontinu vertikal dengan panjang minimal 3 px
        transitions = np.diff(np.concatenate(([0], col.astype(np.int8), [0])))
        starts = np.where(transitions == 1)[0]
        ends = np.where(transitions == -1)[0]
        valid_segs = [e - s for s, e in zip(starts, ends) if (e - s) >= 3]
        if len(valid_segs) >= 2:
            # Pastikan celah antar segmen cukup nyata (>= 4 px)
            gap = int(starts[1] - ends[0])
            if gap >= 4:
                fl_idx = i
                tail_type = "forked"
                break

    tl_px = float(span_x)
    sl_px = float(sl_idx)
    fl_px = float(fl_idx)

    # Titik tengah vertikal pada snout, SL, FL, TL untuk menggambar garis ukur
    y_mid_snout = float((y_tops[0] + y_bots[0]) / 2.0)
    y_mid_tl = float((y_tops[-1] + y_bots[-1]) / 2.0)
    y_mid_sl = float((y_tops[sl_idx] + y_bots[sl_idx]) / 2.0)
    y_mid_fl = float((y_tops[fl_idx] + y_bots[fl_idx]) / 2.0)

    def _map_back(rx_val: float, ry_val: float) -> np.ndarray:
        ox = inv_m[0, 0] * rx_val + inv_m[0, 1] * ry_val + inv_m[0, 2]
        oy = inv_m[1, 0] * rx_val + inv_m[1, 1] * ry_val + inv_m[1, 2]
        return np.array([ox, oy], dtype=np.float64)

    snout_orig = _map_back(_idx_to_rot_x(0), y_mid_snout)
    tl_end_orig = _map_back(_idx_to_rot_x(span_x), y_mid_tl)
    sl_end_orig = _map_back(_idx_to_rot_x(sl_idx), y_mid_sl)
    fl_end_orig = _map_back(_idx_to_rot_x(fl_idx), y_mid_fl)
    wid_start_orig = _map_back(_idx_to_rot_x(w_idx), float(y_tops[w_idx]))
    wid_end_orig = _map_back(_idx_to_rot_x(w_idx), float(y_bots[w_idx]))

    return {
        "tl_px": round(tl_px, 1),
        "fl_px": round(fl_px, 1),
        "sl_px": round(sl_px, 1),
        "width_px": round(width_px, 1),
        "fl_tl_ratio": round(fl_px / max(tl_px, 1.0), 4),
        "sl_tl_ratio": round(sl_px / max(tl_px, 1.0), 4),
        "tail_type": tail_type,
        "pca_angle_deg": round(angle_deg, 1),
        "snout_pt": snout_orig,
        "tl_end_pt": tl_end_orig,
        "fl_end_pt": fl_end_orig,
        "sl_end_pt": sl_end_orig,
        "wid_start_pt": wid_start_orig,
        "wid_end_pt": wid_end_orig,
    }


def _detect_any_aruco(img: np.ndarray, primary_dict: str) -> tuple[dict[str, Any] | None, str]:
    """Mencari marker ArUco mulai dari dictionary prioritas lalu fallback ke dictionary lain."""
    info = detect_aruco_marker(img, aruco_dict_name=primary_dict)
    if info is not None:
        return info, primary_dict
    for alt_dict in ARUCO_DICTS:
        if alt_dict == primary_dict:
            continue
        cand = detect_aruco_marker(img, aruco_dict_name=alt_dict)
        if cand is not None:
            return cand, alt_dict
    return None, primary_dict


def _segment_fish_silhouette(
    img: np.ndarray,
    roi_pct: tuple[float, float, float, float] | None,
    yolo_model_path: Path | None,
) -> tuple[np.ndarray | None, str, float | None]:
    """Segmentasi siluet ikan: Manual ROI -> YOLOv8-Seg (retina_masks) -> CIELAB-Otsu -> GrabCut."""
    if roi_pct is not None:
        return clean_and_validate_mask(segment_grabcut(img, roi_pct=roi_pct)), "manual_roi", None

    yolo_mask, yolo_conf = segment_fish_yolo(img, yolo_model_path)
    if yolo_mask is not None:
        return yolo_mask, "yolov8s_seg", yolo_conf

    for use_border in (False, True):
        m = clean_and_validate_mask(segment_tray(img, 1.0, use_border_bg=use_border))
        if m is not None:
            return m, ("border_segmented" if use_border else "tray_segmented"), None

    m = clean_and_validate_mask(segment_grabcut(img))
    return (m, "grabcut_segmented", None) if m is not None else (None, "yolov8s_seg", None)


def _resolve_scale_calibration(
    aruco_info: dict[str, Any] | None,
    aruco_size_cm: float | None,
    manual_cal: tuple[float, float, float, float, float] | None,
    w: int,
    h: int,
    pt_pct_fn,
) -> dict[str, Any]:
    """Kalibrasi skala 2D Auto-First: ArUco Multi-ID -> Manual 2 Titik -> Graceful Degradation."""
    warnings: list[str] = []
    res: dict[str, Any] = {
        "cm_per_px": None,
        "calibrated": False,
        "calibration_method": "uncalibrated_px",
        "aruco_detected": False,
        "aruco_id": None,
        "aruco_box_pct": None,
        "used_marker_cm": None,
        "tilt_ratio": None,
        "tilt_warning": False,
        "manual_cal_line": None,
        "warnings": warnings,
    }

    if aruco_info is not None:
        aruco_id = aruco_info["id"]
        used_cm = ARUCO_MULTI_ID_CM.get(aruco_id, max(1.0, min(50.0, float(aruco_size_cm or 5.0))))
        res.update({
            "aruco_detected": True,
            "aruco_id": aruco_id,
            "aruco_box_pct": [pt_pct_fn(pt) for pt in aruco_info["corners"]],
            "used_marker_cm": used_cm,
            "cm_per_px": used_cm / aruco_info["avg_side_px"],
            "calibrated": True,
            "calibration_method": "aruco",
            "tilt_ratio": aruco_info["tilt_ratio"],
            "tilt_warning": aruco_info["tilt_warning"],
        })
        if aruco_info["tilt_warning"]:
            warnings.append(
                f"Peringatan kemiringan kamera (R_tilt = {aruco_info['tilt_ratio']:.2f} > {TILT_RATIO_THRESHOLD}): "
                "ambil foto lebih tegak lurus dari atas agar galat perspektif minimal."
            )
    elif manual_cal is not None:
        cx1, cy1, cx2, cy2, cal_ref_cm = manual_cal
        p1 = np.array([cx1 / 100.0 * w, cy1 / 100.0 * h], dtype=np.float64)
        p2 = np.array([cx2 / 100.0 * w, cy2 / 100.0 * h], dtype=np.float64)
        d_px = float(np.linalg.norm(p2 - p1))
        if d_px >= 5.0 and cal_ref_cm > 0:
            used_cm = round(float(cal_ref_cm), 2)
            res.update({
                "used_marker_cm": used_cm,
                "cm_per_px": used_cm / d_px,
                "calibrated": True,
                "calibration_method": "manual_2point",
                "manual_cal_line": {"start": pt_pct_fn(p1), "end": pt_pct_fn(p2), "ref_cm": used_cm},
            })

    if not res["calibrated"]:
        warnings.append(
            "Penanda ArUco tidak terdeteksi dan kalibrasi manual belum diberikan. "
            "Sistem menampilkan ukuran piksel & rasio FL/TL, SL/TL tanpa menebak sentimeter. "
            "Gunakan kartu ArUco (ID 0 = 5 cm / ID 1 = 15 cm) atau klik tombol Kalibrasi Manual 2 Titik."
        )
    return res


def estimate_fish_size(
    raw_bytes: bytes,
    ref_width_cm: float = 35.0,
    aruco_size_cm: float | None = None,
    aruco_dict: str = "DICT_4X4_50",
    roi_pct: tuple[float, float, float, float] | None = None,
    yolo_model_path: Path | None = None,
    manual_cal: tuple[float, float, float, float, float] | None = None,
) -> dict[str, Any]:
    """
    Estimasi panjang morfometrik ikan (TL, FL, SL) berbasis YOLOv8-Seg (retina_masks=True),
    PCA, dan kalibrasi skala 2D Auto-First (ArUco Multi-ID -> Manual 2 Titik -> Graceful Degradation).
    """
    t0 = time.perf_counter()
    img = resize_long_side(decode_exif_bgr(raw_bytes), WORK_SIZE)
    h, w = img.shape[:2]

    aruco_info, used_aruco_dict = _detect_any_aruco(img, aruco_dict)
    mask, seg_mode, yolo_conf = _segment_fish_silhouette(img, roi_pct, yolo_model_path)
    if mask is None or mask.sum() == 0:
        raise ValueError(
            "Siluet ikan tidak terdeteksi atau tidak lolos validasi kontur (0,5%–75% luas foto). "
            "Pastikan 1 ekor ikan utuh tampak samping (lateral) dari mulut hingga ekor terlihat jelas."
        )

    if aruco_info is not None:
        poly = aruco_info["corners"].astype(np.int32)
        pad_mask = cv2.dilate(cv2.fillPoly(np.zeros((h, w), np.uint8), [poly], 255), np.ones((7, 7), np.uint8), iterations=2)
        mask[pad_mask > 0] = 0
        mask = clean_and_validate_mask(mask) or mask

    morph = extract_morphometrics_pca(mask)
    area_px2 = float((mask > 0).sum())

    def _pt_pct(pt: np.ndarray) -> dict[str, float]:
        return {
            "x_pct": round(float(np.clip(pt[0] / w * 100, 0, 100)), 2),
            "y_pct": round(float(np.clip(pt[1] / h * 100, 0, 100)), 2),
        }

    cal = _resolve_scale_calibration(aruco_info, aruco_size_cm, manual_cal, w, h, _pt_pct)
    cm_per_px = cal["cm_per_px"]

    tl_cm = round(morph["tl_px"] * cm_per_px, 1) if cm_per_px is not None else None
    fl_cm = round(morph["fl_px"] * cm_per_px, 1) if cm_per_px is not None else None
    sl_cm = round(morph["sl_px"] * cm_per_px, 1) if cm_per_px is not None else None
    width_cm = round(morph["width_px"] * cm_per_px, 1) if cm_per_px is not None else None
    area_cm2 = round(area_px2 * (cm_per_px ** 2), 1) if cm_per_px is not None else None
    category, cat_desc = _size_category(tl_cm)

    return {
        "calibrated": cal["calibrated"],
        "length_cm": tl_cm,
        "tl_cm": tl_cm,
        "fl_cm": fl_cm,
        "sl_cm": sl_cm,
        "width_cm": width_cm,
        "area_cm2": area_cm2,
        "tl_px": morph["tl_px"],
        "fl_px": morph["fl_px"],
        "sl_px": morph["sl_px"],
        "width_px": morph["width_px"],
        "fl_tl_ratio": morph["fl_tl_ratio"],
        "sl_tl_ratio": morph["sl_tl_ratio"],
        "tail_type": morph["tail_type"],
        "pca_angle_deg": morph["pca_angle_deg"],
        "category": category,
        "category_desc": cat_desc,
        "calibration_method": cal["calibration_method"],
        "aruco_detected": cal["aruco_detected"],
        "aruco_id": cal["aruco_id"],
        "aruco_size_cm": cal["used_marker_cm"],
        "aruco_dict": used_aruco_dict,
        "aruco_box_pct": cal["aruco_box_pct"],
        "tilt_ratio": cal["tilt_ratio"],
        "tilt_warning": cal["tilt_warning"],
        "manual_cal_line": cal["manual_cal_line"],
        "ref_width_cm": float(ref_width_cm),
        "length_line": {"start": _pt_pct(morph["snout_pt"]), "end": _pt_pct(morph["tl_end_pt"])},
        "fl_line": {"start": _pt_pct(morph["snout_pt"]), "end": _pt_pct(morph["fl_end_pt"])},
        "sl_line": {"start": _pt_pct(morph["snout_pt"]), "end": _pt_pct(morph["sl_end_pt"])},
        "width_line": {"start": _pt_pct(morph["wid_start_pt"]), "end": _pt_pct(morph["wid_end_pt"])},
        "segmentation_mode": seg_mode,
        "model_used": "YOLOv8s-Seg (Retina Masks) + PCA" if seg_mode == "yolov8s_seg" else "OpenCV Kontur + PCA",
        "yolo_confidence": yolo_conf,
        "warning": " ".join(cal["warnings"]) if cal["warnings"] else None,
        "processing_ms": int((time.perf_counter() - t0) * 1000),
    }
