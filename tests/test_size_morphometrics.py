"""Unit tests untuk pipeline morfometrik ikan (YOLOv8-Seg + PCA + TL/FL/SL + ArUco Multi-ID + Kalibrasi 2 Titik)."""

from __future__ import annotations

import io
import unittest

import cv2
import numpy as np
from PIL import Image

from app.size_pipeline import (
    clean_and_validate_mask,
    detect_aruco_marker,
    estimate_fish_size,
    extract_morphometrics_pca,
)


def _make_synthetic_fish_mask(h: int = 500, w: int = 800, forked: bool = True, angle_deg: float = 0.0) -> np.ndarray:
    """Membuat siluet ikan sintetis (badan elips + pangkal ekor menyempit + sirip ekor bercagak/rata)."""
    mask = np.zeros((h, w), dtype=np.uint8)
    cy = h // 2
    # Badan ikan (x: 150..520)
    cv2.ellipse(mask, (335, cy), (185, 65), 0, 0, 360, 255, -1)
    # Pangkal ekor menyempit (x: 500..570)
    pts_ped = np.array([[495, cy - 36], [565, cy - 12], [565, cy + 12], [495, cy + 36]], np.int32)
    cv2.fillPoly(mask, [pts_ped], 255)
    # Sirip ekor (x: 560..660)
    if forked:
        pts_tail = np.array(
            [[560, cy - 12], [655, cy - 55], [610, cy], [655, cy + 55], [560, cy + 12]],
            np.int32,
        )
    else:
        pts_tail = np.array(
            [[560, cy - 12], [655, cy - 45], [655, cy + 45], [560, cy + 12]],
            np.int32,
        )
    cv2.fillPoly(mask, [pts_tail], 255)

    if abs(angle_deg) > 1e-3:
        m = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle_deg, 1.0)
        mask = cv2.warpAffine(mask, m, (w, h), flags=cv2.INTER_NEAREST, borderValue=0)
    return mask


def _encode_png(bgr: np.ndarray) -> bytes:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="PNG")
    return buf.getvalue()


class TestSizeMorphometricsPipeline(unittest.TestCase):
    def test_pca_rotation_invariance_and_forked_vs_non_forked(self):
        m0 = _make_synthetic_fish_mask(forked=True, angle_deg=0.0)
        m35 = _make_synthetic_fish_mask(forked=True, angle_deg=32.0)

        r0 = extract_morphometrics_pca(m0)
        r35 = extract_morphometrics_pca(m35)

        self.assertEqual(r0["tail_type"], "forked")
        self.assertLess(r0["fl_px"], r0["tl_px"])
        self.assertLess(r0["sl_px"], r0["fl_px"])
        self.assertAlmostEqual(r0["tl_px"], r35["tl_px"], delta=12.0)

        m_flat = _make_synthetic_fish_mask(forked=False, angle_deg=0.0)
        rf = extract_morphometrics_pca(m_flat)
        self.assertEqual(rf["tail_type"], "non_forked")
        self.assertEqual(rf["fl_px"], rf["tl_px"])

    def test_clean_and_validate_mask_rejects_full_border_or_tiny_mask(self):
        full = np.full((200, 300), 255, dtype=np.uint8)
        self.assertIsNone(clean_and_validate_mask(full))

        tiny = np.zeros((200, 300), dtype=np.uint8)
        tiny[100:103, 150:153] = 255
        self.assertIsNone(clean_and_validate_mask(tiny))

    def test_aruco_multi_id_and_tilt_ratio(self):
        img = np.full((600, 800, 3), 245, dtype=np.uint8)
        aruco_dict = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
        marker = cv2.aruco.generateImageMarker(aruco_dict, 1, 120)
        marker_bgr = cv2.cvtColor(marker, cv2.COLOR_GRAY2BGR)
        img[40:160, 40:160] = marker_bgr

        info = detect_aruco_marker(img, "DICT_4X4_50")
        self.assertIsNotNone(info)
        self.assertEqual(info["id"], 1)
        self.assertFalse(info["tilt_warning"])
        self.assertLess(info["tilt_ratio"], 1.15)

    def test_graceful_degradation_and_manual_2point_calibration(self):
        # Gambar ikan gelap di atas latar putih bersih (tanpa ArUco)
        img = np.full((500, 800, 3), 245, dtype=np.uint8)
        mask = _make_synthetic_fish_mask(500, 800, forked=True, angle_deg=0.0)
        img[mask > 0] = (45, 70, 95)
        raw = _encode_png(img)

        # 1. Tanpa ArUco & tanpa kalibrasi manual -> Graceful Degradation (tidak menebak cm)
        res_uncal = estimate_fish_size(raw, yolo_model_path=None)
        self.assertFalse(res_uncal["calibrated"])
        self.assertEqual(res_uncal["calibration_method"], "uncalibrated_px")
        self.assertIsNone(res_uncal["length_cm"])
        self.assertIsNone(res_uncal["tl_cm"])
        self.assertGreater(res_uncal["tl_px"], 400)
        self.assertGreater(res_uncal["fl_tl_ratio"], 0.5)

        # 2. Dengan Kalibrasi Manual 2 Titik (jarak 10% lebar = 80 px di skala 800 -> 10.0 cm)
        res_man = estimate_fish_size(raw, yolo_model_path=None, manual_cal=(10.0, 10.0, 20.0, 10.0, 10.0))
        self.assertTrue(res_man["calibrated"])
        self.assertEqual(res_man["calibration_method"], "manual_2point")
        self.assertIsNotNone(res_man["tl_cm"])
        self.assertIsNotNone(res_man["fl_cm"])
        self.assertIsNotNone(res_man["sl_cm"])
        self.assertLess(res_man["sl_cm"], res_man["tl_cm"])


if __name__ == "__main__":
    unittest.main()
