"""Router inspeksi AI (/api/health, /api/predict, /api/history)."""

from __future__ import annotations

import asyncio
import os

from fastapi import APIRouter, Cookie, File, Form, HTTPException, Request, UploadFile

from app.config import CONFIG
from app.core.security import ImageValidator
from app.database.repository import db
from app.routers.common import ALLOWED_IMAGE_TYPES, client_ip, logger, rate_limiter
from app.services.auth_service import auth_service
from app.size_pipeline import ARUCO_DICTS

router = APIRouter(tags=["inspection"])


@router.get("/api/health")
def health(request: Request):
    orchestrator = getattr(request.app.state, "orchestrator", None)
    ready = orchestrator is not None
    cfg = db.get_settings()
    return {
        "status": "ok" if ready else "loading",
        "device": str(orchestrator.skin_predictor.device) if ready else None,
        "skin_engines": orchestrator.skin_predictor.available_engines if ready else [],
        "default_skin_engine": cfg.get("default_skin_engine"),
        "eye_engines": orchestrator.eye_predictor.available_engines if ready else [],
        "eye_gate_ready": orchestrator.eye_predictor.gate_ready if ready else False,
        "size_yolo_ready": orchestrator.size_estimator.yolo_ready if ready else False,
        "default_eye_engine": cfg.get("default_eye_engine", "ensemble"),
        "aruco_dicts": list(ARUCO_DICTS.keys()),
        "settings": cfg,
    }


@router.post("/api/predict")
async def predict(
    request: Request,
    file: UploadFile = File(...),
    mode: str = Form("all"),
    skin_engine: str | None = Form(None),
    eye_engine: str | None = Form(None),
    ref_width_cm: float = Form(35.0),
    aruco_size_cm: float | None = Form(None),
    aruco_dict: str | None = Form(None),
    roi_x: float | None = Form(None),
    roi_y: float | None = Form(None),
    roi_w: float | None = Form(None),
    roi_h: float | None = Form(None),
    eye_roi_x: float | None = Form(None),
    eye_roi_y: float | None = Form(None),
    eye_roi_w: float | None = Form(None),
    eye_roi_h: float | None = Form(None),
    cal_x1: float | None = Form(None),
    cal_y1: float | None = Form(None),
    cal_x2: float | None = Form(None),
    cal_y2: float | None = Form(None),
    cal_ref_cm: float | None = Form(None),
    aqualens_user: str | None = Cookie(default=None),
):
    if not rate_limiter.allow(f"predict:{client_ip(request)}", max_requests=30, window_seconds=60):
        raise HTTPException(status_code=429, detail="Terlalu banyak permintaan deteksi. Coba lagi dalam 1 menit.")

    orchestrator = getattr(request.app.state, "orchestrator", None)
    if orchestrator is None:
        raise HTTPException(status_code=503, detail="Model masih dimuat, coba beberapa saat lagi.")

    content_type = (file.content_type or "").lower()
    if content_type and content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(status_code=400, detail="Format file tidak didukung. Gunakan gambar JPG, PNG, atau WEBP.")

    raw_bytes = await file.read()
    try:
        ImageValidator.validate_image_bytes(raw_bytes, max_bytes=CONFIG.max_upload_bytes)
    except ValueError as exc:
        status_code = 413 if "melebihi batas" in str(exc) else 400
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc

    chosen_mode = mode.lower().strip()
    roi_pct = (
        (float(roi_x), float(roi_y), float(roi_w), float(roi_h))
        if None not in (roi_x, roi_y, roi_w, roi_h) and roi_w > 5 and roi_h > 5
        else None
    )
    eye_roi_pct = (
        (float(eye_roi_x), float(eye_roi_y), float(eye_roi_w), float(eye_roi_h))
        if None not in (eye_roi_x, eye_roi_y, eye_roi_w, eye_roi_h) and eye_roi_w > 2 and eye_roi_h > 2
        else (roi_pct if chosen_mode == "eye" else None)
    )

    manual_cal = (
        (float(cal_x1), float(cal_y1), float(cal_x2), float(cal_y2), float(cal_ref_cm))
        if None not in (cal_x1, cal_y1, cal_x2, cal_y2, cal_ref_cm) and float(cal_ref_cm) > 0
        else None
    )

    try:
        uid = auth_service.verify_user_cookie(aqualens_user)
        return await asyncio.to_thread(
            orchestrator.run,
            raw_bytes=raw_bytes,
            filename=os.path.basename(file.filename or "upload.jpg"),
            mode=chosen_mode,
            skin_engine=skin_engine,
            eye_engine=eye_engine,
            ref_width_cm=ref_width_cm,
            aruco_size_cm=aruco_size_cm,
            aruco_dict=aruco_dict,
            roi_pct=roi_pct,
            eye_roi_pct=eye_roi_pct,
            manual_cal=manual_cal,
            user_id=uid,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Gagal memproses gambar pada /api/predict: %s", exc)
        raise HTTPException(
            status_code=422,
            detail="Gambar tidak dapat diproses. Pastikan foto jelas dan tidak rusak.",
        ) from exc


@router.get("/api/history")
def api_history(
    limit: int = 50,
    status: str | None = None,
    mode: str | None = None,
    aqualens_user: str | None = Cookie(default=None),
):
    uid = auth_service.verify_user_cookie(aqualens_user)
    if uid is None:
        return {"authenticated": False, "items": []}
    return {"authenticated": True, "items": db.get_history(limit=limit, status=status, mode=mode, user_id=uid)}
