"""
InspectionOrchestrator (OOP) — mengoordinasikan modul Kulit, Mata, Ukuran, fusi skor, & logging DB.
"""

from __future__ import annotations

from typing import Any

from app.database.repository import DatabaseManager
from app.eye_pipeline import EyeFreshnessPredictor
from app.pipeline import FishFreshnessPredictor, LABEL_INFO
from app.services.gatekeeper import FishGatekeeper
from app.services.size_service import FishSizeEstimator


class InspectionOrchestrator:
    """Koordinator utama proses inspeksi ikan multi-modul."""

    def __init__(
        self,
        skin_predictor: FishFreshnessPredictor,
        eye_predictor: EyeFreshnessPredictor,
        size_estimator: FishSizeEstimator,
        db_manager: DatabaseManager,
        gatekeeper: FishGatekeeper | None = None,
    ) -> None:
        self.skin_predictor = skin_predictor
        self.eye_predictor = eye_predictor
        self.size_estimator = size_estimator
        self.db = db_manager
        self.gatekeeper = gatekeeper

    @staticmethod
    def combine_overall(
        skin_res: dict[str, Any] | None,
        eye_res: dict[str, Any] | None,
        skin_weight: float = 0.60,
    ) -> dict[str, Any] | None:
        """Menggabungkan probabilitas kesegaran kulit & mata menjadi skor terpadu."""
        if not skin_res and not eye_res:
            return None
        if skin_res and not eye_res:
            return {
                "label": skin_res["label"],
                "display_label": skin_res["display_label"],
                "confidence": skin_res["confidence"],
                "recommendation": skin_res["recommendation"],
                "probabilities": skin_res["probabilities"],
                "fusion_note": "Penilaian berdasarkan analisis patch kulit.",
            }
        if eye_res and not skin_res:
            return {
                "label": eye_res["label"],
                "display_label": eye_res["display_label"],
                "confidence": eye_res["confidence"],
                "recommendation": eye_res["recommendation"],
                "probabilities": eye_res["probabilities"],
                "fusion_note": "Penilaian berdasarkan analisis kesegaran mata.",
            }

        w_skin = max(0.0, min(1.0, float(skin_weight)))
        w_eye = 1.0 - w_skin
        classes = ["segar", "kurang_segar", "busuk"]
        combined = {
            c: round(
                w_skin * float(skin_res["probabilities"].get(c, 0.0))
                + w_eye * float(eye_res["probabilities"].get(c, 0.0)),
                1,
            )
            for c in classes
        }
        best_key = max(classes, key=lambda c: combined[c])
        info = LABEL_INFO[best_key]
        return {
            "label": best_key,
            "display_label": info["display"],
            "confidence": combined[best_key],
            "recommendation": info["recommendation"],
            "probabilities": combined,
            "skin_weight_pct": int(round(w_skin * 100)),
            "eye_weight_pct": int(round(w_eye * 100)),
            "fusion_note": f"Gabungan analisis Kulit ({int(round(w_skin * 100))}%) dan Mata ({int(round(w_eye * 100))}%).",
        }

    def run(
        self,
        raw_bytes: bytes,
        filename: str | None,
        mode: str = "all",
        skin_engine: str | None = None,
        eye_engine: str | None = None,
        ref_width_cm: float = 35.0,
        aruco_size_cm: float | None = None,
        aruco_dict: str | None = None,
        roi_pct: tuple[float, float, float, float] | None = None,
        eye_roi_pct: tuple[float, float, float, float] | None = None,
        manual_cal: tuple[float, float, float, float, float] | None = None,
        user_id: int | None = None,
    ) -> dict[str, Any]:
        chosen_mode = mode.lower().strip()
        if chosen_mode not in {"all", "freshness", "size", "skin", "eye"}:
            chosen_mode = "all"

        eye_only_detected = False
        if self.gatekeeper is not None and roi_pct is None and eye_roi_pct is None:
            gk = self.gatekeeper.inspect_input(raw_bytes, chosen_mode)
            chosen_mode = gk["effective_mode"]
            eye_only_detected = bool(gk.get("eye_only_detected", False))

        cfg = self.db.get_settings()
        used_skin_engine = skin_engine or cfg["default_skin_engine"]
        used_eye_engine = eye_engine or cfg["default_eye_engine"]
        used_aruco_cm = float(aruco_size_cm) if aruco_size_cm is not None else float(cfg["aruco_size_cm"])
        used_aruco_dict = aruco_dict or str(cfg["aruco_dict"])
        used_skin_weight = float(cfg["skin_weight"])

        skin_res = (
            self.skin_predictor.predict(raw_bytes, roi_pct=roi_pct, engine=used_skin_engine)
            if chosen_mode in ("all", "freshness", "skin")
            else None
        )
        eye_res = (
            self.eye_predictor.predict(
                raw_bytes,
                roi_pct=eye_roi_pct,
                engine=used_eye_engine,
                strict_gate=(chosen_mode == "eye"),
            )
            if chosen_mode in ("all", "freshness", "eye") and self.eye_predictor.is_available
            else None
        )
        size_res = (
            self.size_estimator.predict(
                raw_bytes,
                ref_width_cm=ref_width_cm,
                aruco_size_cm=used_aruco_cm,
                aruco_dict=used_aruco_dict,
                roi_pct=roi_pct,
                manual_cal=manual_cal,
            )
            if chosen_mode in ("all", "size")
            else None
        )

        overall = self.combine_overall(skin_res, eye_res, skin_weight=used_skin_weight)
        total_ms = sum(r["processing_ms"] for r in (skin_res, eye_res, size_res) if r is not None)

        payload = {
            "mode": chosen_mode,
            "eye_only_detected": eye_only_detected,
            "filename": filename,
            "overall": overall,
            "skin": skin_res,
            "eye": eye_res,
            "size": size_res,
            "total_processing_ms": total_ms,
        }
        payload["inspection_id"] = self.db.log_inspection(payload, user_id=user_id)
        return payload
