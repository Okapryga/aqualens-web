"""
FishSizeEstimator (OOP) — membungkus pipeline estimasi ukuran & kalibrasi ArUco.
"""

from __future__ import annotations

from typing import Any

from app.services.vision_base import BaseFishPredictor
from app.size_pipeline import ARUCO_DICTS, estimate_fish_size


class FishSizeEstimator(BaseFishPredictor):
    """Estimator dimensi ikan (panjang, lebar, bobot) berbasis ArUco & kontur."""

    @property
    def supported_dicts(self) -> list[str]:
        return list(ARUCO_DICTS.keys())

    def predict(
        self,
        raw_bytes: bytes,
        ref_width_cm: float = 35.0,
        aruco_size_cm: float = 5.0,
        aruco_dict: str = "DICT_4X4_50",
        roi_pct: tuple[float, float, float, float] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        return estimate_fish_size(
            raw_bytes,
            ref_width_cm=ref_width_cm,
            aruco_size_cm=aruco_size_cm,
            aruco_dict=aruco_dict,
            roi_pct=roi_pct,
        )
