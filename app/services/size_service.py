"""
FishSizeEstimator (OOP) — membungkus pipeline pengukuran dimensi ikan (YOLOv8s-Seg + ArUco).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.config import CONFIG
from app.services.vision_base import BaseFishPredictor
from app.size_pipeline import estimate_fish_size, load_yolo_size_model


class FishSizeEstimator(BaseFishPredictor):
    """Estimator dimensi ikan (panjang, lebar, kategori) berbasis YOLOv8s-Seg & kalibrasi ArUco."""

    def __init__(self, model_path: Path = CONFIG.size_yolo_model_path):
        super().__init__()
        self.model_path = model_path
        self._yolo_model = load_yolo_size_model(model_path)

    @property
    def yolo_ready(self) -> bool:
        return self._yolo_model is not None

    def predict(
        self,
        raw_bytes: bytes,
        ref_width_cm: float = 35.0,
        aruco_size_cm: float | None = None,
        aruco_dict: str = "DICT_4X4_50",
        roi_pct: tuple[float, float, float, float] | None = None,
        manual_cal: tuple[float, float, float, float, float] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        return estimate_fish_size(
            raw_bytes,
            ref_width_cm=ref_width_cm,
            aruco_size_cm=aruco_size_cm,
            aruco_dict=aruco_dict,
            roi_pct=roi_pct,
            yolo_model_path=self.model_path,
            manual_cal=manual_cal,
        )
