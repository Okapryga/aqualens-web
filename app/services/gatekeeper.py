"""
FishGatekeeper (OOP) — Memvalidasi bahwa foto benar-benar ikan mentah (bukan benda lain
dan bukan ikan olahan seperti ikan bakar/goreng), serta mendeteksi foto close-up mata saja.
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np
from PIL import Image
import torch
from torchvision import models
from torchvision import transforms as T

from app.pipeline import (
    IMNET_MEAN,
    IMNET_STD,
    WORK_SIZE,
    decode_image_bytes,
    resize_long_side,
    segment_grabcut,
    segment_tray,
    _mask_touches_too_many_borders,
)

# Indeks kelas ikan pada ImageNet-1000
IMAGENET_FISH_INDICES = {0, 1, 2, 3, 4, 5, 6, 389, 390, 391, 392, 393, 394, 395, 396, 397}

# Indeks kelas makanan matang / alat masak / benda non-ikan yang umum pada ImageNet-1000
IMAGENET_COOKED_OR_DISH_INDICES = {
    567,  # frying pan
    581,  # grille
    909,  # wok
    923,  # plate
    924, 925, 926, 927, 928, 929, 930, 931, 932, 933, 934, 935,
    962,  # meat loaf
    963,  # pizza
    964,  # potpie
    965,  # burrito
}


class FishGatekeeper:
    """Gatekeeper untuk menolak gambar non-ikan & ikan matang (bakar/goreng), serta deteksi close-up mata."""

    def __init__(self) -> None:
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.net = models.densenet121(weights=models.DenseNet121_Weights.IMAGENET1K_V1).eval().to(self.device)
        self.tf = T.Compose([
            T.Resize((224, 224)),
            T.ToTensor(),
            T.Normalize(IMNET_MEAN, IMNET_STD),
        ])

    @torch.no_grad()
    def _imagenet_probs(self, img_bgr: np.ndarray) -> np.ndarray:
        rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
        t = self.tf(Image.fromarray(rgb)).unsqueeze(0).to(self.device)
        logits = self.net(t)
        return torch.softmax(logits, dim=1).cpu().numpy()[0]

    @staticmethod
    def _is_cooked_fish_color(img_bgr: np.ndarray, mask: np.ndarray | None) -> bool:
        """Mendeteksi ciri warna ikan matang/bakar/goreng (cokelat keemasan, oranye-merah goreng, atau gosong)."""
        region = mask > 0 if (mask is not None and mask.sum() > 200) else np.ones(img_bgr.shape[:2], dtype=bool)
        lab = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
        hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)

        a_vals = lab[..., 1][region]
        b_vals = lab[..., 2][region]
        mean_a = float(a_vals.mean())
        mean_b = float(b_vals.mean())

        # Ikan goreng/bakar memiliki pergeseran kuat ke hangat (a* > 131.5 dan b* > 139.0)
        if mean_a > 131.5 and mean_b > 139.0:
            return True

        H = hsv[..., 0][region]
        S = hsv[..., 1][region]
        V = hsv[..., 2][region]
        # Rasio piksel cokelat keemasan / gosong (hue oranye-cokelat 4..28, saturasi cukup)
        fried_ratio = float(((H >= 4) & (H <= 28) & (S >= 55) & (V >= 15) & (V <= 210)).mean())
        charred_ratio = float(((V < 45) & (S < 90)).mean())
        if fried_ratio > 0.26 or (fried_ratio > 0.18 and charred_ratio > 0.15):
            return True

        return False

    @staticmethod
    def _has_closeup_eye(img_bgr: np.ndarray) -> bool:
        """Mengecek apakah foto merupakan close-up mata ikan (lingkaran pupil/iris jelas di area tengah)."""
        h, w = img_bgr.shape[:2]
        gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
        blur = cv2.GaussianBlur(gray, (9, 9), 0)
        min_r = max(16, int(0.06 * min(h, w)))
        max_r = max(min_r + 20, int(0.42 * min(h, w)))
        circles = cv2.HoughCircles(
            blur,
            cv2.HOUGH_GRADIENT,
            dp=1.2,
            minDist=max(32, min_r * 2),
            param1=60,
            param2=26,
            minRadius=min_r,
            maxRadius=max_r,
        )
        if circles is None:
            return False
        for cx, cy, r in circles[0]:
            if 0.18 * w <= cx <= 0.82 * w and 0.18 * h <= cy <= 0.82 * h:
                return True
        return False

    @staticmethod
    def _is_elongated_fish(mask: np.ndarray) -> bool:
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            return False
        largest = max(cnts, key=cv2.contourArea)
        (_, _), (rw, rh), _ = cv2.minAreaRect(largest)
        if min(rw, rh) < 10:
            return False
        return (max(rw, rh) / min(rw, rh)) >= 1.60

    @classmethod
    def _find_whole_fish_mask(cls, img_bgr: np.ndarray) -> np.ndarray | None:
        for use_border in (False, True):
            m = segment_tray(img_bgr, 1.0, use_border_bg=use_border)
            frac = float((m > 0).mean())
            if 0.03 <= frac <= 0.65 and not _mask_touches_too_many_borders(m) and cls._is_elongated_fish(m):
                return m
        m = segment_grabcut(img_bgr)
        frac = float((m > 0).mean())
        if 0.03 <= frac <= 0.72 and not _mask_touches_too_many_borders(m) and cls._is_elongated_fish(m):
            return m
        return None

    def inspect_input(self, raw_bytes: bytes, requested_mode: str) -> dict[str, Any]:
        """Memeriksa apakah gambar valid sebagai ikan mentah dan apakah foto berupa close-up mata saja."""
        img = resize_long_side(decode_image_bytes(raw_bytes), WORK_SIZE)
        probs = self._imagenet_probs(img)

        fish_prob = float(sum(probs[i] for i in IMAGENET_FISH_INDICES))
        dish_prob = float(sum(probs[i] for i in IMAGENET_COOKED_OR_DISH_INDICES))
        top1_idx = int(np.argmax(probs))
        top1_prob = float(probs[top1_idx])

        mask = self._find_whole_fish_mask(img)
        has_whole_fish = mask is not None
        is_eye_closeup = (not has_whole_fish) and self._has_closeup_eye(img)

        # 1. Jika mode khusus mata, atau terdeteksi close-up mata tanpa badan ikan utuh
        if requested_mode == "eye" or is_eye_closeup:
            # Tetap tolak jika jelas-jelas makanan matang atau benda non-ikan berkeyakinan tinggi tanpa lingkaran mata
            if dish_prob > 0.25 or (not is_eye_closeup and fish_prob < 0.01 and top1_prob > 0.45 and requested_mode != "eye"):
                raise ValueError(
                    "Gambar tidak terdeteksi sebagai ikan mentah atau mata ikan yang valid."
                )
            if self._is_cooked_fish_color(img, None) and requested_mode != "eye":
                raise ValueError(
                    "Foto terdeteksi sebagai ikan olahan (ikan bakar/goreng). Sistem hanya mendeteksi ikan mentah."
                )
            return {"effective_mode": "eye", "eye_only_detected": True}

        # 2. Cek apakah foto merupakan makanan olahan / ikan bakar / ikan goreng
        if dish_prob > 0.22 or self._is_cooked_fish_color(img, mask):
            raise ValueError(
                "Foto terdeteksi sebagai ikan olahan (ikan bakar/goreng) atau hidangan matang. Sistem hanya mendeteksi ikan mentah."
            )

        # 3. Cek apakah gambar mengandung ikan (tolak objek non-ikan seperti manusia, kendaraan, benda, hewan lain)
        if fish_prob < 0.015 and top1_idx not in IMAGENET_FISH_INDICES and top1_prob > 0.25:
            raise ValueError(
                "Objek pada foto tidak terdeteksi sebagai ikan mentah. Unggah foto ikan mentah utuh atau close-up mata ikan."
            )

        return {"effective_mode": requested_mode, "eye_only_detected": False}
