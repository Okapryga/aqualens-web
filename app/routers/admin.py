"""Router Admin & Super Admin (analitik, pengaturan model, manajemen akun/role, export CSV)."""

from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Cookie, HTTPException, Request, Response
from fastapi.responses import StreamingResponse

from app.database.repository import db
from app.routers.common import EMAIL_RE, logger
from app.schemas import AdminSettingsPayload, CreateAdminPayload, RoleUpdatePayload
from app.services.auth_service import auth_service
from app.size_pipeline import ARUCO_DICTS

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/analytics")
def api_admin_analytics(
    request: Request,
    response: Response,
    days: int = 7,
    aqualens_admin: str | None = Cookie(default=None),
):
    response.headers["Cache-Control"] = "no-store"
    sess = auth_service.verify_admin_session(aqualens_admin, db)
    if not sess:
        raise HTTPException(status_code=401, detail="Autentikasi admin diperlukan.")
    orchestrator = getattr(request.app.state, "orchestrator", None)
    data = db.get_admin_analytics(days=days)
    data["current_role"] = sess["role"]
    data["current_admin"] = sess["email"]
    data["current_admin_name"] = sess["full_name"]
    data["settings"] = db.get_settings()
    data["users"] = db.get_all_users(limit=100)
    data["models_health"] = {
        "skin_hybrid_v2_ready": orchestrator.skin_predictor._hybrid_v2_loaded if orchestrator else False,
        "skin_finetune_folds": len(orchestrator.skin_predictor.finetune_models) if orchestrator else 0,
        "skin_hybrid_ready": orchestrator is not None,
        "eye_models": list(orchestrator.eye_predictor.models_map.keys()) if orchestrator else [],
        "eye_gate_ready": orchestrator.eye_predictor.gate_ready if orchestrator else False,
        "aruco_dicts": list(ARUCO_DICTS.keys()),
        "device": str(orchestrator.skin_predictor.device) if orchestrator else "cpu",
    }
    return data


@router.post("/settings")
def api_admin_update_settings(payload: AdminSettingsPayload, aqualens_admin: str | None = Cookie(default=None)):
    sess = auth_service.verify_admin_session(aqualens_admin, db)
    if not sess:
        raise HTTPException(status_code=401, detail="Autentikasi admin diperlukan.")
    updates = payload.model_dump(exclude_none=True)
    if "skin_weight" in updates:
        updates["skin_weight"] = max(0.0, min(1.0, float(updates["skin_weight"])))
    if "aruco_size_cm" in updates:
        updates["aruco_size_cm"] = max(1.0, min(50.0, float(updates["aruco_size_cm"])))
    if "aruco_dict" in updates and updates["aruco_dict"] not in ARUCO_DICTS:
        raise HTTPException(status_code=400, detail="Dictionary ArUco tidak valid.")
    logger.info("Pengaturan diperbarui oleh %s: %s", sess["email"], list(updates.keys()))
    return {"status": "ok", "settings": db.update_settings(updates)}


@router.post("/users")
def api_admin_create_user(payload: CreateAdminPayload, aqualens_admin: str | None = Cookie(default=None)):
    sess = auth_service.verify_admin_session(aqualens_admin, db)
    if not sess:
        raise HTTPException(status_code=401, detail="Autentikasi admin diperlukan.")
    if sess["role"] != "super_admin":
        raise HTTPException(status_code=403, detail="Hanya Super Admin yang dapat menambahkan admin baru.")
    email = payload.email.strip().lower()
    if not EMAIL_RE.match(email) or len(payload.password) < 8:
        raise HTTPException(status_code=400, detail="Gunakan email yang valid dan kata sandi minimal 8 karakter.")
    created = db.create_admin_user(email, payload.password, payload.full_name or email)
    if not created:
        raise HTTPException(status_code=409, detail="Email tersebut sudah terdaftar.")
    logger.info("Admin baru dibuat oleh %s: %s", sess["email"], email)
    return {"status": "ok", "user": created}


@router.post("/users/{user_id}/role")
def api_admin_update_role(user_id: int, payload: RoleUpdatePayload, aqualens_admin: str | None = Cookie(default=None)):
    sess = auth_service.verify_admin_session(aqualens_admin, db)
    if not sess:
        raise HTTPException(status_code=401, detail="Autentikasi admin diperlukan.")
    if sess["role"] != "super_admin":
        raise HTTPException(status_code=403, detail="Hanya Super Admin yang dapat mengubah role akun.")
    if int(user_id) == int(sess["id"]):
        raise HTTPException(status_code=400, detail="Anda tidak dapat mengubah role akun Anda sendiri.")
    if payload.role not in ("admin", "user"):
        raise HTTPException(status_code=400, detail="Role harus 'admin' atau 'user'.")
    updated = db.update_user_role(user_id, payload.role)
    if not updated:
        raise HTTPException(status_code=404, detail="Akun tidak ditemukan atau merupakan Super Admin.")
    logger.info("Role user #%s diubah menjadi %s oleh %s", user_id, payload.role, sess["email"])
    return {"status": "ok", "user": updated}


@router.get("/export-csv")
def api_admin_export_csv(aqualens_admin: str | None = Cookie(default=None)):
    if not auth_service.verify_admin_session(aqualens_admin, db):
        raise HTTPException(status_code=401, detail="Autentikasi admin diperlukan.")
    items = db.get_history(limit=500)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "id", "created_at", "user_id", "user_name", "user_email", "mode", "filename",
        "overall_label", "overall_confidence",
        "skin_label", "skin_confidence",
        "eye_label", "eye_confidence",
        "length_cm", "width_cm", "est_weight_g", "size_category",
        "aruco_detected", "aruco_id", "segmentation_mode", "processing_ms",
    ])
    for r in items:
        writer.writerow([
            r.get("id"), r.get("created_at"),
            r.get("user_id") if r.get("user_id") is not None else "guest",
            r.get("user_full_name") or "Tamu",
            r.get("user_email") or r.get("user_username") or "-",
            r.get("mode"), r.get("filename"),
            r.get("overall_label"), r.get("overall_confidence"),
            r.get("skin_label"), r.get("skin_confidence"),
            r.get("eye_label"), r.get("eye_confidence"),
            r.get("length_cm"), r.get("width_cm"), r.get("est_weight_g"), r.get("size_category"),
            r.get("aruco_detected"), r.get("aruco_id"), r.get("segmentation_mode"), r.get("processing_ms"),
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=aqualens_inspections.csv"},
    )
