"""
FastAPI entrypoint untuk AquaLens AI — arsitektur OOP terstruktur dengan
proteksi keamanan produksi (security headers, CORS, rate limiting, validasi biner gambar,
live role verification, OAuth state, dan global JSON error handler).
"""

from __future__ import annotations

import csv
import io
import os
import re
from contextlib import asynccontextmanager

from fastapi import Cookie, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import CONFIG
from app.core.logging_config import setup_logging
from app.core.security import ImageValidator, RateLimiter
from app.database.repository import db
from app.eye_pipeline import EyeFreshnessPredictor
from app.pipeline import FishFreshnessPredictor
from app.services.auth_service import auth_service
from app.services.gatekeeper import FishGatekeeper
from app.services.inspection_service import InspectionOrchestrator
from app.services.size_service import FishSizeEstimator
from app.size_pipeline import ARUCO_DICTS

logger = setup_logging(CONFIG.logs_dir)
rate_limiter = RateLimiter()

ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp", "image/bmp"}
NO_CACHE = {"Cache-Control": "no-store, no-cache, must-revalidate"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

orchestrator: InspectionOrchestrator | None = None


class AdminSettingsPayload(BaseModel):
    skin_weight: float | None = None
    aruco_size_cm: float | None = None
    aruco_dict: str | None = None
    default_skin_engine: str | None = None
    default_eye_engine: str | None = None


class LoginPayload(BaseModel):
    username: str
    password: str


class RegisterPayload(BaseModel):
    email: str
    full_name: str
    password: str


class ProfileUpdatePayload(BaseModel):
    full_name: str
    email: str | None = None


class CreateAdminPayload(BaseModel):
    email: str
    full_name: str
    password: str


class RoleUpdatePayload(BaseModel):
    role: str


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _set_auth_cookies(response: Response, user: dict) -> None:
    user_cookie = auth_service.sign_user_cookie(int(user["id"]), user["username"])
    response.set_cookie(
        key=CONFIG.user_cookie_name,
        value=user_cookie,
        httponly=True,
        secure=CONFIG.cookie_secure,
        samesite="lax",
        max_age=auth_service.USER_TTL_SECONDS,
    )
    if user.get("role") in ("admin", "super_admin"):
        admin_cookie = auth_service.sign_admin_cookie(user["username"], user["role"])
        response.set_cookie(
            key=CONFIG.admin_cookie_name,
            value=admin_cookie,
            httponly=True,
            secure=CONFIG.cookie_secure,
            samesite="lax",
            max_age=auth_service.ADMIN_TTL_SECONDS,
        )
    else:
        response.delete_cookie(CONFIG.admin_cookie_name)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global orchestrator
    CONFIG.avatar_dir.mkdir(parents=True, exist_ok=True)
    db.init_db()
    logger.info("Database aktif: %s", db.active_backend)
    logger.info("Memuat model AquaLens AI (Kulit Hybrid v2 + Mata)...")

    skin_pred = FishFreshnessPredictor(
        CONFIG.skin_hybrid_v1_path,
        CONFIG.skin_finetune_dir,
        hybrid_v2_dir=CONFIG.skin_hybrid_v2_dir,
    )
    eye_pred = EyeFreshnessPredictor(CONFIG.eye_models_dir)
    size_est = FishSizeEstimator()
    gatekeeper = FishGatekeeper()
    orchestrator = InspectionOrchestrator(skin_pred, eye_pred, size_est, db, gatekeeper=gatekeeper)

    logger.info(
        "Model siap di %s | Skin default: %s | Eye models: %s",
        skin_pred.device,
        skin_pred.default_engine,
        list(eye_pred.models_map.keys()),
    )
    yield


app = FastAPI(title="AquaLens AI — Inspeksi Kesegaran & Ukuran Ikan", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(CONFIG.allowed_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    if os.environ.get("SPACE_ID"):
        response.headers.setdefault(
            "Content-Security-Policy",
            "frame-ancestors 'self' https://huggingface.co https://*.hf.space",
        )
    else:
        response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
    if CONFIG.is_production:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error pada %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "Terjadi kesalahan internal pada server. Silakan coba lagi."},
    )


@app.get("/api/health")
def health():
    ready = orchestrator is not None
    cfg = db.get_settings()
    return {
        "status": "ok" if ready else "loading",
        "device": str(orchestrator.skin_predictor.device) if ready else None,
        "skin_engines": orchestrator.skin_predictor.available_engines if ready else [],
        "default_skin_engine": cfg.get("default_skin_engine"),
        "eye_engines": orchestrator.eye_predictor.available_engines if ready else [],
        "default_eye_engine": cfg.get("default_eye_engine", "ensemble"),
        "aruco_dicts": list(ARUCO_DICTS.keys()),
        "settings": cfg,
    }


@app.post("/api/predict")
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
    aqualens_user: str | None = Cookie(default=None),
):
    if not rate_limiter.allow(f"predict:{_client_ip(request)}", max_requests=30, window_seconds=60):
        raise HTTPException(status_code=429, detail="Terlalu banyak permintaan deteksi. Coba lagi dalam 1 menit.")

    if orchestrator is None:
        raise HTTPException(status_code=503, detail="Model masih dimuat, coba beberapa saat lagi.")

    content_type = (file.content_type or "").lower()
    if content_type and content_type not in ALLOWED_TYPES:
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

    try:
        uid = auth_service.verify_user_cookie(aqualens_user)
        return orchestrator.run(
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


@app.get("/api/history")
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


@app.post("/api/auth/register")
def api_register(request: Request, payload: RegisterPayload, response: Response):
    if not rate_limiter.allow(f"register:{_client_ip(request)}", max_requests=5, window_seconds=600):
        raise HTTPException(status_code=429, detail="Terlalu banyak percobaan pendaftaran. Coba beberapa saat lagi.")

    email = payload.email.strip().lower()
    full_name = payload.full_name.strip()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Format email tidak valid.")
    if len(full_name) < 2 or len(full_name) > 100:
        raise HTTPException(status_code=400, detail="Nama lengkap harus 2 sampai 100 karakter.")
    if len(payload.password) < 8:
        raise HTTPException(status_code=400, detail="Kata sandi minimal 8 karakter.")

    existing = db.get_user_by_identifier(email)
    if existing:
        raise HTTPException(status_code=409, detail="Email tersebut sudah terdaftar. Silakan masuk.")

    created = db.register_user(username=email, password=payload.password, full_name=full_name, email=email)
    if not created:
        raise HTTPException(status_code=409, detail="Gagal mendaftarkan akun. Email mungkin sudah digunakan.")

    _set_auth_cookies(response, created)
    logger.info("Akun baru terdaftar: %s", email)
    return {"status": "ok", "username": created["username"], "role": created.get("role", "user"), "redirect_to": "/app"}


@app.post("/api/auth/login")
def api_login(request: Request, payload: LoginPayload, response: Response):
    if not rate_limiter.allow(f"login:{_client_ip(request)}", max_requests=10, window_seconds=300):
        raise HTTPException(status_code=429, detail="Terlalu banyak percobaan masuk. Coba lagi dalam 5 menit.")

    ident = payload.username.strip().lower()
    if not EMAIL_RE.match(ident):
        raise HTTPException(status_code=400, detail="Gunakan alamat email yang valid (contoh: nama@gmail.com).")
    user = db.authenticate_user(ident, payload.password)
    if not user:
        logger.warning("Login gagal untuk email: %s dari IP: %s", ident, _client_ip(request))
        raise HTTPException(status_code=401, detail="Email atau kata sandi salah.")

    _set_auth_cookies(response, user)
    logger.info("Login berhasil: %s (role=%s)", user["username"], user.get("role"))
    redirect_to = "/admin" if user.get("role") in ("admin", "super_admin") else "/app"
    return {"status": "ok", "username": user["username"], "role": user.get("role", "user"), "redirect_to": redirect_to}


@app.post("/api/auth/logout")
def api_logout(response: Response):
    response.delete_cookie(CONFIG.admin_cookie_name)
    response.delete_cookie(CONFIG.user_cookie_name)
    response.delete_cookie(CONFIG.oauth_state_cookie_name)
    return {"status": "ok"}


@app.get("/api/auth/me")
def api_auth_me(response: Response, aqualens_user: str | None = Cookie(default=None)):
    response.headers["Cache-Control"] = "no-store"
    uid = auth_service.verify_user_cookie(aqualens_user)
    user = db.get_user_by_id(uid) if uid is not None else None
    return {
        "authenticated": user is not None,
        "user": user,
        "google_enabled": auth_service.google_enabled,
    }


@app.post("/api/profile")
def api_update_profile(payload: ProfileUpdatePayload, aqualens_user: str | None = Cookie(default=None)):
    uid = auth_service.verify_user_cookie(aqualens_user)
    if uid is None:
        raise HTTPException(status_code=401, detail="Silakan login terlebih dahulu.")
    full_name = payload.full_name.strip()
    if len(full_name) < 2 or len(full_name) > 100:
        raise HTTPException(status_code=400, detail="Nama lengkap harus 2 sampai 100 karakter.")
    if payload.email and payload.email.strip() and not EMAIL_RE.match(payload.email.strip()):
        raise HTTPException(status_code=400, detail="Format email tidak valid.")
    try:
        updated = db.update_user_profile(uid, full_name, email=payload.email)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"status": "ok", "user": updated}


@app.post("/api/profile/avatar")
async def api_upload_avatar(file: UploadFile = File(...), aqualens_user: str | None = Cookie(default=None)):
    uid = auth_service.verify_user_cookie(aqualens_user)
    if uid is None:
        raise HTTPException(status_code=401, detail="Silakan login terlebih dahulu.")

    raw = await file.read()
    try:
        clean_jpeg = ImageValidator.sanitize_avatar(raw, max_bytes=CONFIG.max_avatar_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    CONFIG.avatar_dir.mkdir(parents=True, exist_ok=True)
    fname = f"user_{uid}.jpg"
    target = CONFIG.avatar_dir / fname
    target.write_bytes(clean_jpeg)

    user = db.get_user_by_id(uid)
    avatar_url = f"/uploads/avatars/{fname}?v={int(os.path.getmtime(target))}"
    return {
        "status": "ok",
        "user": db.update_user_profile(uid, user["full_name"] if user else "User", avatar_url=avatar_url),
    }


@app.get("/api/auth/google/start")
def api_google_start(request: Request):
    if not auth_service.google_enabled:
        return RedirectResponse(url="/login?google_setup=1", status_code=302)
    callback_url = str(request.base_url).rstrip("/") + "/api/auth/google/callback"
    state = auth_service.generate_oauth_state()
    resp = RedirectResponse(url=auth_service.build_google_auth_url(callback_url, state=state), status_code=302)
    resp.set_cookie(
        key=CONFIG.oauth_state_cookie_name,
        value=state,
        httponly=True,
        secure=CONFIG.cookie_secure,
        samesite="lax",
        max_age=300,
    )
    return resp


@app.get("/api/auth/google/callback")
def api_google_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    aqualens_oauth_state: str | None = Cookie(default=None),
):
    if error or not code or not auth_service.verify_oauth_state(state, aqualens_oauth_state):
        resp_err = RedirectResponse(url="/login?google_error=1", status_code=302)
        resp_err.delete_cookie(CONFIG.oauth_state_cookie_name)
        return resp_err

    callback_url = str(request.base_url).rstrip("/") + "/api/auth/google/callback"
    try:
        info = auth_service.exchange_google_code(code, callback_url)
        user = db.upsert_google_user(
            google_id=str(info["id"]),
            email=str(info["email"]),
            full_name=str(info.get("name") or info["email"]),
            avatar_url=info.get("picture"),
        )
        if not user:
            return RedirectResponse(url="/login?google_error=1", status_code=302)

        target_url = "/admin" if user.get("role") in ("admin", "super_admin") else "/profile"
        resp_out = RedirectResponse(url=target_url, status_code=302)
        resp_out.delete_cookie(CONFIG.oauth_state_cookie_name)
        _set_auth_cookies(resp_out, user)
        return resp_out
    except Exception as exc:
        logger.warning("Google OAuth callback gagal: %s", exc)
        resp_err = RedirectResponse(url="/login?google_error=1", status_code=302)
        resp_err.delete_cookie(CONFIG.oauth_state_cookie_name)
        return resp_err


@app.get("/api/admin/analytics")
def api_admin_analytics(
    response: Response,
    days: int = 7,
    aqualens_admin: str | None = Cookie(default=None),
):
    response.headers["Cache-Control"] = "no-store"
    sess = auth_service.verify_admin_session(aqualens_admin, db)
    if not sess:
        raise HTTPException(status_code=401, detail="Autentikasi admin diperlukan.")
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
        "aruco_dicts": list(ARUCO_DICTS.keys()),
        "device": str(orchestrator.skin_predictor.device) if orchestrator else "cpu",
    }
    return data


@app.post("/api/admin/settings")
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


@app.post("/api/admin/users")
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


@app.post("/api/admin/users/{user_id}/role")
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


@app.get("/api/admin/export-csv")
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


CONFIG.avatar_dir.mkdir(parents=True, exist_ok=True)
app.mount("/uploads/avatars", StaticFiles(directory=CONFIG.avatar_dir), name="avatars")
app.mount("/static", StaticFiles(directory=CONFIG.static_dir), name="static")


@app.get("/")
def landing_page():
    return FileResponse(CONFIG.static_dir / "landing.html", headers=NO_CACHE)


@app.get("/app")
def user_app_page():
    return FileResponse(CONFIG.static_dir / "app.html", headers=NO_CACHE)


@app.get("/size")
def size_page():
    return FileResponse(CONFIG.static_dir / "size.html", headers=NO_CACHE)


@app.get("/history")
def history_page():
    return FileResponse(CONFIG.static_dir / "history.html", headers=NO_CACHE)


@app.get("/admin")
def admin_page(aqualens_admin: str | None = Cookie(default=None)):
    if not auth_service.verify_admin_session(aqualens_admin, db):
        return RedirectResponse(url="/login", status_code=302)
    return FileResponse(CONFIG.static_dir / "admin.html", headers=NO_CACHE)


@app.get("/login")
def login_page():
    return FileResponse(CONFIG.static_dir / "login.html", headers=NO_CACHE)


@app.get("/profile")
def profile_page(aqualens_user: str | None = Cookie(default=None)):
    if auth_service.verify_user_cookie(aqualens_user) is None:
        return RedirectResponse(url="/login", status_code=302)
    return FileResponse(CONFIG.static_dir / "profile.html", headers=NO_CACHE)
