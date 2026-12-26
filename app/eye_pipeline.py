"""
Modul 2 — Pipeline Deteksi Kesegaran Mata Ikan (Eye Freshness v3 + MobileNetV2 Gatekeeper).
Mendukung 3 arsitektur terlatih di models/eye/:
  - efficientnet_b0_best_v3.pth
  - mobilenet_v2_best_v3.pth
  - resnet50_best_v3.pth
Ditambah gatekeeper khusus mata ikan:
  - mobilenet_v2_gate_best.pth (fish_eye vs not_fish_eye, threshold 0.75)
Serta mode Ensemble (rata-rata probabilitas 3 model).
"""

from __future__ import annotations

import base64
import logging
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger("aqualens.eye")

import cv2
import numpy as np
from PIL import Image
import torch
import torch.nn as nn
from torchvision import models
from torchvision import transforms as T

from app.services.vision_base import BaseFishPredictor

from app.pipeline import (
    IMNET_MEAN,
    IMNET_STD,
    LABEL_INFO,
    WORK_SIZE,
    auto_head_side,
    decode_image_bytes,
    resize_long_side,
    segment_grabcut,
    segment_tray,
    _mask_touches_too_many_borders,
)

EYE_CLASS_NAMES = ["segar", "kurang_segar", "busuk"]

EYE_DESCRIPTIONS = {
    "segar": "Kornea tampak jernih, pupil hitam tegas, dan permukaan mata cembung cerah.",
    "kurang_segar": "Kornea mulai sedikit keruh/redup dan kecembungan mata mulai berkurang.",
    "busuk": "Kornea tampak keruh/memerah, pupil pudar, dan mata cenderung cekung.",
}


def _build_eye_net(arch: str, n_classes: int = 3) -> nn.Module:
    if arch == "efficientnet_b0":
        net = models.efficientnet_b0(weights=None)
        net.classifier[1] = nn.Linear(net.classifier[1].in_features, n_classes)
        return net
    if arch == "mobilenet_v2":
        net = models.mobilenet_v2(weights=None)
        net.classifier[1] = nn.Linear(net.classifier[1].in_features, n_classes)
        return net
    if arch == "resnet50":
        net = models.resnet50(weights=None)
        net.fc = nn.Linear(net.fc.in_features, n_classes)
        return net
    raise ValueError(f"Arsitektur mata tidak dikenali: {arch}")


def _square_bounds(cx: int, cy: int, side: int, w: int, h: int) -> tuple[int, int, int, int]:
    """Menghitung koordinat kotak crop rasio 1:1 yang tetap berada di dalam batas citra."""
    s = max(16, min(int(side), w, h))
    half = s // 2
    x0 = max(0, min(w - s, int(cx) - half))
    y0 = max(0, min(h - s, int(cy) - half))
    return x0, y0, x0 + s, y0 + s


def _detect_pupil_in_head(
    head_crop: np.ndarray, head_mask: np.ndarray, bw: int, bh: int, hx0: int, hy0: int
) -> tuple[int, int] | None:
    """Mencari koordinat titik pusat pupil di area kepala menggunakan HoughCircles lalu fallback komponen gelap."""
    gray = cv2.cvtColor(head_crop, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (7, 7), 0)
    inner_head = cv2.erode(head_mask, np.ones((11, 11), np.uint8))
    if (inner_head > 0).sum() < 80:
        inner_head = head_mask

    best_pt: tuple[int, int] | None = None
    best_score = -1.0

    min_r = max(4, int(0.015 * max(bw, bh)))
    max_r = max(min_r + 6, int(0.08 * max(bw, bh)))
    circles = cv2.HoughCircles(
        blur, cv2.HOUGH_GRADIENT, dp=1.2, minDist=max(16, min_r * 2),
        param1=60, param2=18, minRadius=min_r, maxRadius=max_r,
    )
    if circles is not None:
        hh, hw = head_crop.shape[:2]
        for cx_c, cy_c, r_c in np.round(circles[0]).astype(int):
            if not (0 <= cx_c < hw and 0 <= cy_c < hh) or inner_head[cy_c, cx_c] == 0:
                continue
            center_mean = float(blur[max(0, cy_c - r_c) : min(hh, cy_c + r_c + 1), max(0, cx_c - r_c) : min(hw, cx_c + r_c + 1)].mean())
            outer_mean = float(blur[max(0, cy_c - 2 * r_c) : min(hh, cy_c + 2 * r_c + 1), max(0, cx_c - 2 * r_c) : min(hw, cx_c + 2 * r_c + 1)].mean())
            contrast = outer_mean - center_mean
            if contrast > 8.0 and contrast > best_score:
                best_score = contrast
                best_pt = (hx0 + cx_c, hy0 + cy_c)

    if best_pt is not None:
        return best_pt

    thr = float(np.percentile(blur[inner_head > 0], 12))
    dark = ((blur <= thr) & (inner_head > 0)).astype(np.uint8) * 255
    n_cc, _, stats, cent = cv2.connectedComponentsWithStats(dark, connectivity=8)
    for i in range(1, n_cc):
        _, _, cw_c, ch_c, area = stats[i]
        if area < 12:
            continue
        score = (min(cw_c, ch_c) / max(1, max(cw_c, ch_c))) * (area / max(1, cw_c * ch_c)) * min(area, 600)
        if score > best_score:
            best_score = score
            best_pt = (hx0 + int(cent[i][0]), hy0 + int(cent[i][1]))
    return best_pt


def _locate_eye_crop(
    img: np.ndarray,
    roi_pct: tuple[float, float, float, float] | None = None,
) -> tuple[np.ndarray, dict[str, float], str]:
    """Menentukan area crop mata ikan rasio 1:1 (persegi)."""
    h, w = img.shape[:2]
    if roi_pct is not None:
        rx, ry, rw, rh = roi_pct
        cx = int(round((rx + rw / 2.0) / 100.0 * w))
        cy = int(round((ry + rh / 2.0) / 100.0 * h))
        side = int(round(max(rw / 100.0 * w, rh / 100.0 * h)))
        if side >= 16:
            x0, y0, x1, y1 = _square_bounds(cx, cy, side, w, h)
            box = {"x_pct": round(x0 / w * 100, 2), "y_pct": round(y0 / h * 100, 2), "w_pct": round((x1 - x0) / w * 100, 2), "h_pct": round((y1 - y0) / h * 100, 2)}
            return img[y0:y1, x0:x1].copy(), box, "manual_roi_1x1"

    mask = None
    for use_border in (False, True):
        m = segment_tray(img, 1.0, use_border_bg=use_border)
        if 0.03 <= float((m > 0).mean()) <= 0.65 and not _mask_touches_too_many_borders(m):
            mask = m
            break
    if mask is None:
        m = segment_grabcut(img)
        if 0.03 <= float((m > 0).mean()) <= 0.72 and not _mask_touches_too_many_borders(m):
            mask = m

    if mask is not None and mask.sum() > 0:
        ys, xs = np.where(mask > 0)
        x0, x1, y0, y1 = int(xs.min()), int(xs.max()) + 1, int(ys.min()), int(ys.max()) + 1
        side_dir = auto_head_side(mask)
        bw, bh = x1 - x0, y1 - y0
        if side_dir == "left":
            hx0, hy0, hx1, hy1 = x0, y0, min(w, x0 + int(0.26 * bw)), y1
        elif side_dir == "right":
            hx0, hy0, hx1, hy1 = max(0, x1 - int(0.26 * bw)), y0, x1, y1
        elif side_dir == "top":
            hx0, hy0, hx1, hy1 = x0, y0, x1, min(h, y0 + int(0.26 * bh))
        else:
            hx0, hy0, hx1, hy1 = x0, max(0, y1 - int(0.26 * bh)), x1, y1

        head_crop, head_mask = img[hy0:hy1, hx0:hx1], mask[hy0:hy1, hx0:hx1]
        if head_crop.size > 0 and (head_mask > 0).sum() > 100:
            best_pt = _detect_pupil_in_head(head_crop, head_mask, bw, bh, hx0, hy0)
            if best_pt is not None:
                ex0, ey0, ex1, ey1 = _square_bounds(best_pt[0], best_pt[1], max(72, int(0.22 * max(bw, bh))), w, h)
                box = {"x_pct": round(ex0 / w * 100, 2), "y_pct": round(ey0 / h * 100, 2), "w_pct": round((ex1 - ex0) / w * 100, 2), "h_pct": round((ey1 - ey0) / h * 100, 2)}
                return img[ey0:ey1, ex0:ex1].copy(), box, "auto_head_eye"

    x0, y0, x1, y1 = _square_bounds(w // 2, h // 2, min(w, h), w, h)
    box = {"x_pct": round(x0 / w * 100, 2), "y_pct": round(y0 / h * 100, 2), "w_pct": round((x1 - x0) / w * 100, 2), "h_pct": round((y1 - y0) / h * 100, 2)}
    return img[y0:y1, x0:x1].copy(), box, "full_closeup_1x1"


def _encode_thumb_b64(bgr: np.ndarray, size: int = 240) -> str:
    thumb = cv2.resize(bgr, (size, size), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", thumb, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    if not ok:
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


def _get_gradcam_target_layer(net: nn.Module, arch: str) -> nn.Module:
    if arch in ("efficientnet_b0", "mobilenet_v2"):
        return net.features[-1]
    if arch == "resnet50":
        return net.layer4[-1]
    raise ValueError(f"Layer target Grad-CAM tidak dikenali untuk arsitektur: {arch}")


def _compute_gradcam_overlay_b64(
    net: nn.Module,
    arch: str,
    input_tensor: torch.Tensor,
    eye_crop_bgr: np.ndarray,
    target_class_idx: int,
    size: int = 240,
) -> str:
    """Menghitung peta panas Grad-CAM dari lapisan konvolusi akhir dan melapisinya pada citra mata."""
    activations: list[torch.Tensor] = []
    gradients: list[torch.Tensor] = []
    target_layer = _get_gradcam_target_layer(net, arch)

    def _fwd_hook(_module, _inp, output):
        activations.append(output.detach())

    def _bwd_hook(_module, _grad_in, grad_out):
        if grad_out and grad_out[0] is not None:
            gradients.append(grad_out[0].detach())

    h_fwd = target_layer.register_forward_hook(_fwd_hook)
    h_bwd = target_layer.register_full_backward_hook(_bwd_hook)
    try:
        with torch.enable_grad():
            net.zero_grad(set_to_none=True)
            x = input_tensor.detach().clone().requires_grad_(True)
            logits = net(x)
            score = logits[0, int(target_class_idx)]
            score.backward()
    except Exception as exc:
        logger.warning("Grad-CAM gagal dihitung untuk %s: %s", arch, exc)
        return ""
    finally:
        h_fwd.remove()
        h_bwd.remove()
        net.zero_grad(set_to_none=True)

    if not activations or not gradients:
        return ""

    acts = activations[0]
    grads = gradients[0]
    weights = grads.mean(dim=(2, 3), keepdim=True)
    cam = torch.relu((weights * acts).sum(dim=1, keepdim=False))[0].cpu().numpy()
    cam_max = float(cam.max())
    if cam_max > 1e-8:
        cam = (cam - float(cam.min())) / max(cam_max - float(cam.min()), 1e-8)
    else:
        cam = np.zeros_like(cam, dtype=np.float32)

    cam_u8 = np.clip(cam * 255.0, 0, 255).astype(np.uint8)
    cam_resized = cv2.resize(cam_u8, (size, size), interpolation=cv2.INTER_CUBIC)
    heatmap_bgr = cv2.applyColorMap(cam_resized, cv2.COLORMAP_JET)
    base_bgr = cv2.resize(eye_crop_bgr, (size, size), interpolation=cv2.INTER_AREA)
    blended = cv2.addWeighted(base_bgr, 0.58, heatmap_bgr, 0.42, 0)

    ok, buf = cv2.imencode(".jpg", blended, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    if not ok:
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


GATE_WEIGHT_FILENAME = "mobilenet_v2_gate_best.pth"
GATE_FISH_EYE_CLASS = "fish_eye"
GATE_CONFIDENCE_THRESHOLD = 0.75
GATE_REJECTION_MESSAGE = (
    "Gambar ditolak: foto yang diunggah bukan citra mata ikan. "
    "Silakan unggah foto close-up mata ikan."
)


def _load_checkpoint(path: Path, device: torch.device) -> Any:
    try:
        return torch.load(path, map_location=device, weights_only=True)
    except Exception:
        return torch.load(path, map_location=device, weights_only=False)


def _extract_state_dict(checkpoint: Any) -> dict[str, torch.Tensor]:
    if isinstance(checkpoint, dict) and "model_state_dict" in checkpoint:
        sd = checkpoint["model_state_dict"]
    elif isinstance(checkpoint, dict) and "state_dict" in checkpoint:
        sd = checkpoint["state_dict"]
    elif isinstance(checkpoint, dict):
        sd = checkpoint
    else:
        raise ValueError("Format checkpoint model mata tidak dikenali.")
    return {(k[7:] if k.startswith("module.") else k): v for k, v in sd.items()}


class EyeGatekeeperModel:
    """Gatekeeper biner MobileNetV2 (fish_eye vs not_fish_eye) untuk validasi citra mata ikan."""

    def __init__(self, eye_dir: Path, device: torch.device) -> None:
        self.device = device
        self.weight_path = eye_dir / GATE_WEIGHT_FILENAME
        self.model: nn.Module | None = None
        self.fish_eye_idx: int = 0

        if not self.weight_path.is_file():
            return

        ckpt = _load_checkpoint(self.weight_path, device)
        sd = _extract_state_dict(ckpt)
        if isinstance(ckpt, dict) and isinstance(ckpt.get("class_to_idx"), dict):
            c2i = {str(k): int(v) for k, v in ckpt["class_to_idx"].items()}
            if GATE_FISH_EYE_CLASS in c2i:
                self.fish_eye_idx = c2i[GATE_FISH_EYE_CLASS]

        net = models.mobilenet_v2(weights=None)
        net.classifier[1] = nn.Linear(net.last_channel, 2)
        net.load_state_dict(sd, strict=True)
        net.eval().to(device)
        self.model = net

    @property
    def is_ready(self) -> bool:
        return self.model is not None

    @torch.no_grad()
    def check(self, input_tensor: torch.Tensor) -> tuple[bool, float]:
        """Mengembalikan (passed, fish_eye_prob)."""
        if self.model is None:
            return True, 1.0
        logits = self.model(input_tensor)
        probs = torch.softmax(logits, dim=1)[0]
        pred_idx = int(torch.argmax(probs).item())
        fish_eye_prob = float(probs[self.fish_eye_idx].item())
        passed = (pred_idx == self.fish_eye_idx) and (fish_eye_prob >= GATE_CONFIDENCE_THRESHOLD)
        return passed, fish_eye_prob


class EyeFreshnessPredictor(BaseFishPredictor):
    MODEL_SPECS = [
        ("efficientnet_b0", "efficientnet_b0_best_v3.pth", "EfficientNet-B0 v3 (Mata)"),
        ("mobilenet_v2", "mobilenet_v2_best_v3.pth", "MobileNetV2 v3 (Mata)"),
        ("resnet50", "resnet50_best_v3.pth", "ResNet50 v3 (Mata)"),
    ]

    def __init__(self, eye_dir: Path):
        super().__init__()
        self.eye_dir = eye_dir
        self.class_names = list(EYE_CLASS_NAMES)
        self.eval_tf = T.Compose([
            T.Resize((224, 224)),
            T.ToTensor(),
            T.Normalize(IMNET_MEAN, IMNET_STD),
        ])

        self.models_map: dict[str, nn.Module] = {}
        self.model_labels: dict[str, str] = {}
        self.gate_model = EyeGatekeeperModel(eye_dir, self.device)

        if eye_dir.is_dir():
            for arch, fname, label in self.MODEL_SPECS:
                fpath = eye_dir / fname
                if fpath.is_file():
                    net = _build_eye_net(arch, len(self.class_names))
                    ckpt = _load_checkpoint(fpath, self.device)
                    sd = _extract_state_dict(ckpt)
                    net.load_state_dict(sd, strict=True)
                    net.eval().to(self.device)
                    self.models_map[arch] = net
                    self.model_labels[arch] = label

    @property
    def is_available(self) -> bool:
        return len(self.models_map) > 0

    @property
    def gate_ready(self) -> bool:
        return self.gate_model.is_ready

    @property
    def available_engines(self) -> list[dict[str, str]]:
        engines = []
        if len(self.models_map) > 1:
            engines.append({
                "id": "ensemble",
                "name": f"Ensemble {len(self.models_map)} Model Mata v3 (Rekomendasi)",
            })
        for arch, label in self.model_labels.items():
            engines.append({"id": arch, "name": label})
        return engines

    def predict(
        self,
        raw_bytes: bytes,
        roi_pct: tuple[float, float, float, float] | None = None,
        engine: str | None = None,
        strict_gate: bool = False,
        include_gradcam: bool = True,
    ) -> dict[str, Any]:
        if not self.is_available:
            raise RuntimeError("Model mata ikan belum tersedia di folder models/eye/.")

        t0 = time.perf_counter()
        img = resize_long_side(decode_image_bytes(raw_bytes), WORK_SIZE)
        eye_crop, eye_box, crop_mode = _locate_eye_crop(img, roi_pct=roi_pct)

        rgb = cv2.cvtColor(eye_crop, cv2.COLOR_BGR2RGB)
        tensor = self.eval_tf(Image.fromarray(rgb)).unsqueeze(0).to(self.device)

        with torch.no_grad():
            gate_passed, gate_prob = self.gate_model.check(tensor)
        if strict_gate and self.gate_model.is_ready and not gate_passed:
            raise ValueError(GATE_REJECTION_MESSAGE)

        chosen = (engine or ("ensemble" if len(self.models_map) > 1 else next(iter(self.models_map)))).lower()
        per_model_scores: dict[str, dict[str, Any]] = {}
        primary_gradcam = ""

        if chosen == "ensemble" or chosen not in self.models_map:
            probs_sum = np.zeros(len(self.class_names), dtype=np.float64)
            for arch, net in self.models_map.items():
                with torch.no_grad():
                    p = torch.softmax(net(tensor), dim=1).cpu().numpy()[0]
                probs_sum += p
                idx_m = int(np.argmax(p))
                gcam = (
                    _compute_gradcam_overlay_b64(net, arch, tensor, eye_crop, idx_m, size=240)
                    if include_gradcam
                    else ""
                )
                if not primary_gradcam and gcam:
                    primary_gradcam = gcam
                per_model_scores[arch] = {
                    "arch": arch,
                    "name": self.model_labels[arch],
                    "label": self.class_names[idx_m],
                    "display_label": LABEL_INFO[self.class_names[idx_m]]["display"],
                    "confidence": round(float(p[idx_m]) * 100, 1),
                    "gradcam_image": gcam,
                }
            probs = probs_sum / len(self.models_map)
            model_used = f"Ensemble {len(self.models_map)} Model Mata v3"
        else:
            net = self.models_map[chosen]
            with torch.no_grad():
                probs = torch.softmax(net(tensor), dim=1).cpu().numpy()[0]
            idx_m = int(np.argmax(probs))
            primary_gradcam = (
                _compute_gradcam_overlay_b64(net, chosen, tensor, eye_crop, idx_m, size=240)
                if include_gradcam
                else ""
            )
            per_model_scores[chosen] = {
                "arch": chosen,
                "name": self.model_labels[chosen],
                "label": self.class_names[idx_m],
                "display_label": LABEL_INFO[self.class_names[idx_m]]["display"],
                "confidence": round(float(probs[idx_m]) * 100, 1),
                "gradcam_image": primary_gradcam,
            }
            model_used = self.model_labels[chosen]

        pred_idx = int(np.argmax(probs))
        pred_key = self.class_names[pred_idx]
        info = LABEL_INFO.get(pred_key, {"display": pred_key, "recommendation": ""})
        elapsed_ms = int((time.perf_counter() - t0) * 1000)

        return {
            "label": pred_key,
            "display_label": info["display"],
            "description": EYE_DESCRIPTIONS.get(pred_key, info["recommendation"]),
            "recommendation": info["recommendation"],
            "confidence": round(float(probs[pred_idx]) * 100, 1),
            "probabilities": {
                name: round(float(probs[i]) * 100, 1)
                for i, name in enumerate(self.class_names)
            },
            "eye_gate_passed": gate_passed,
            "eye_gate_confidence": round(gate_prob * 100, 1),
            "eye_box": eye_box,
            "eye_crop_image": _encode_thumb_b64(eye_crop, 240),
            "gradcam_image": primary_gradcam,
            "crop_mode": crop_mode,
            "model_used": model_used,
            "per_model": list(per_model_scores.values()),
            "processing_ms": elapsed_ms,
        }
