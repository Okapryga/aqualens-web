"""
Modul 3 — Pipeline Estimasi Ukuran & Dimensi Ikan (Fish Morphometrics + ArUco Calibration).
Mengukur panjang total (cm), lebar/tinggi badan (cm), kategori ukuran, dan estimasi bobot
menggunakan kalibrasi ArUco Marker (utama) atau lebar bidang foto/nampan (fallback).
"""

from __future__ import annotations

import time
from typing import Any

import cv2
import numpy as np

from app.pipeline import (
    WORK_SIZE,
    decode_image_bytes,
    resize_long_side,
    segment_grabcut,
    segment_tray,
    _mask_touches_too_many_borders,
)

ARUCO_DICTS: dict[str, int] = {
    "DICT_4X4_50": cv2.aruco.DICT_4X4_50,
    "DICT_4X4_100": cv2.aruco.DICT_4X4_100,
    "DICT_5X5_50": cv2.aruco.DICT_5X5_50,
    "DICT_5X5_100": cv2.aruco.DICT_5X5_100,
    "DICT_6X6_250": cv2.aruco.DICT_6X6_250,
}


def _size_category(length_cm: float) -> tuple[str, str]:
    if length_cm < 18.0:
        return "Kecil", "Ukuran porsi kecil / ekonomis (< 18 cm)."
    if length_cm <= 26.0:
        return "Sedang", "Ukuran standar konsumsi pasar (18–26 cm)."
    return "Besar", "Ukuran jumbo / grade premium (> 26 cm)."


def detect_aruco_marker(
    img: np.ndarray,
    aruco_dict_name: str = "DICT_4X4_50",
) -> dict[str, Any] | None:
    """Mendeteksi marker ArUco terbesar pada foto dan mengembalikan sudut + skala pikselnya."""
    dict_id = ARUCO_DICTS.get(aruco_dict_name, cv2.aruco.DICT_4X4_50)
    dictionary = cv2.aruco.getPredefinedDictionary(dict_id)
    params = cv2.aruco.DetectorParameters()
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

    return {
        "id": marker_id,
        "corners": pts,
        "avg_side_px": avg_side_px,
    }


def estimate_fish_size(
    raw_bytes: bytes,
    ref_width_cm: float = 35.0,
    aruco_size_cm: float = 5.0,
    aruco_dict: str = "DICT_4X4_50",
    roi_pct: tuple[float, float, float, float] | None = None,
) -> dict[str, Any]:
    """Menghitung dimensi ikan dari kontur mask dengan prioritas kalibrasi ArUco Marker."""
    t0 = time.perf_counter()
    img = resize_long_side(decode_image_bytes(raw_bytes), WORK_SIZE)
    h, w = img.shape[:2]

    aruco_info = detect_aruco_marker(img, aruco_dict_name=aruco_dict)

    mask = None
    seg_mode = "tray_segmented"

    if roi_pct is not None:
        mask = segment_grabcut(img, roi_pct=roi_pct)
        seg_mode = "manual_roi"
    else:
        for use_border in (False, True):
            m = segment_tray(img, 1.0, use_border_bg=use_border)
            frac = float((m > 0).mean())
            if 0.03 <= frac <= 0.70 and not _mask_touches_too_many_borders(m):
                mask = m
                seg_mode = "border_segmented" if use_border else "tray_segmented"
                break
        if mask is None:
            m = segment_grabcut(img)
            frac = float((m > 0).mean())
            if 0.03 <= frac <= 0.78 and not _mask_touches_too_many_borders(m):
                mask = m
                seg_mode = "grabcut_segmented"

    warning = None
    if mask is None or mask.sum() == 0:
        mask = np.zeros((h, w), np.uint8)
        cv2.ellipse(mask, (w // 2, h // 2), (int(0.32 * w), int(0.12 * h)), 0, 0, 360, 255, -1)
        seg_mode = "fallback"
        warning = "Kontur ikan sulit dipisahkan otomatis; tandai area ikan untuk pengukuran lebih presisi."

    # Pastikan area marker ArUco tidak ikut terhitung sebagai kontur ikan
    if aruco_info is not None:
        poly = aruco_info["corners"].astype(np.int32)
        cv2.fillPoly(mask, [poly], 0)
        kernel = np.ones((7, 7), np.uint8)
        pad_mask = np.zeros((h, w), np.uint8)
        cv2.fillPoly(pad_mask, [poly], 255)
        pad_mask = cv2.dilate(pad_mask, kernel, iterations=2)
        mask[pad_mask > 0] = 0

    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        mask = np.zeros((h, w), np.uint8)
        cv2.ellipse(mask, (w // 2, h // 2), (int(0.32 * w), int(0.12 * h)), 0, 0, 360, 255, -1)
        seg_mode = "fallback"
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    largest = max(cnts, key=cv2.contourArea)
    rect = cv2.minAreaRect(largest)
    box = cv2.boxPoints(rect)

    p0, p1, p2, p3 = box
    d01 = float(np.linalg.norm(p1 - p0))
    d12 = float(np.linalg.norm(p2 - p1))

    if d01 >= d12:
        px_length, px_width = d01, d12
        len_start = (p0 + p3) / 2.0
        len_end = (p1 + p2) / 2.0
        wid_start = (p0 + p1) / 2.0
        wid_end = (p3 + p2) / 2.0
    else:
        px_length, px_width = d12, d01
        len_start = (p0 + p1) / 2.0
        len_end = (p3 + p2) / 2.0
        wid_start = (p0 + p3) / 2.0
        wid_end = (p1 + p2) / 2.0

    def _pt_pct(pt: np.ndarray) -> dict[str, float]:
        return {
            "x_pct": round(float(np.clip(pt[0] / w * 100, 0, 100)), 2),
            "y_pct": round(float(np.clip(pt[1] / h * 100, 0, 100)), 2),
        }

    ref_cm = max(10.0, min(150.0, float(ref_width_cm)))
    marker_cm = max(1.0, min(50.0, float(aruco_size_cm)))

    if aruco_info is not None:
        cm_per_px = marker_cm / aruco_info["avg_side_px"]
        calibration_method = "aruco"
        aruco_detected = True
        aruco_id = aruco_info["id"]
        aruco_box_pct = [_pt_pct(pt) for pt in aruco_info["corners"]]
    else:
        cm_per_px = ref_cm / float(max(w, h))
        calibration_method = "tray_fallback"
        aruco_detected = False
        aruco_id = None
        aruco_box_pct = None
        if warning is None:
            warning = "Marker ArUco tidak terdeteksi; menggunakan estimasi lebar nampan."

    length_cm = round(px_length * cm_per_px, 1)
    width_cm = round(px_width * cm_per_px, 1)
    area_cm2 = round(float(cv2.contourArea(largest)) * (cm_per_px ** 2), 1)

    est_weight_g = int(round(0.011 * (length_cm ** 3)))
    category, cat_desc = _size_category(length_cm)
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    return {
        "length_cm": length_cm,
        "width_cm": width_cm,
        "area_cm2": area_cm2,
        "est_weight_g": est_weight_g,
        "category": category,
        "category_desc": cat_desc,
        "calibration_method": calibration_method,
        "aruco_detected": aruco_detected,
        "aruco_id": aruco_id,
        "aruco_size_cm": marker_cm,
        "aruco_dict": aruco_dict,
        "aruco_box_pct": aruco_box_pct,
        "ref_width_cm": ref_cm,
        "length_line": {"start": _pt_pct(len_start), "end": _pt_pct(len_end)},
        "width_line": {"start": _pt_pct(wid_start), "end": _pt_pct(wid_end)},
        "segmentation_mode": seg_mode,
        "warning": warning,
        "processing_ms": elapsed_ms,
    }
