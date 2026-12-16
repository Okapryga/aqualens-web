"""Router autentikasi, profil pengguna, avatar, dan Google OAuth 2.0."""

from __future__ import annotations

import os

from fastapi import APIRouter, Cookie, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import RedirectResponse

from app.config import CONFIG
from app.core.security import ImageValidator
from app.database.repository import db
from app.routers.common import EMAIL_RE, client_ip, logger, rate_limiter, set_auth_cookies
from app.schemas import LoginPayload, ProfileUpdatePayload, RegisterPayload
from app.services.auth_service import auth_service

router = APIRouter(tags=["auth"])


@router.post("/api/auth/register")
def api_register(request: Request, payload: RegisterPayload, response: Response):
    if not rate_limiter.allow(f"register:{client_ip(request)}", max_requests=5, window_seconds=600):
        raise HTTPException(status_code=429, detail="Terlalu banyak percobaan pendaftaran. Coba beberapa saat lagi.")

    email = payload.email.strip().lower()
    full_name = payload.full_name.strip()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Format email tidak valid.")
    if len(full_name) < 2 or len(full_name) > 100:
        raise HTTPException(status_code=400, detail="Nama lengkap harus 2 sampai 100 karakter.")
    if len(payload.password) < 8:
        raise HTTPException(status_code=400, detail="Kata sandi minimal 8 karakter.")

    if db.get_user_by_identifier(email):
        raise HTTPException(status_code=409, detail="Email tersebut sudah terdaftar. Silakan masuk.")

    created = db.register_user(username=email, password=payload.password, full_name=full_name, email=email)
    if not created:
        raise HTTPException(status_code=409, detail="Gagal mendaftarkan akun. Email mungkin sudah digunakan.")

    set_auth_cookies(response, created)
    logger.info("Akun baru terdaftar: %s", email)
    return {"status": "ok", "username": created["username"], "role": created.get("role", "user"), "redirect_to": "/app"}


@router.post("/api/auth/login")
def api_login(request: Request, payload: LoginPayload, response: Response):
    if not rate_limiter.allow(f"login:{client_ip(request)}", max_requests=10, window_seconds=300):
        raise HTTPException(status_code=429, detail="Terlalu banyak percobaan masuk. Coba lagi dalam 5 menit.")

    ident = payload.username.strip().lower()
    if not EMAIL_RE.match(ident):
        raise HTTPException(status_code=400, detail="Gunakan alamat email yang valid (contoh: nama@gmail.com).")
    user = db.authenticate_user(ident, payload.password)
    if not user:
        logger.warning("Login gagal untuk email: %s dari IP: %s", ident, client_ip(request))
        raise HTTPException(status_code=401, detail="Email atau kata sandi salah.")

    set_auth_cookies(response, user)
    logger.info("Login berhasil: %s (role=%s)", user["username"], user.get("role"))
    redirect_to = "/admin" if user.get("role") in ("admin", "super_admin") else "/app"
    return {"status": "ok", "username": user["username"], "role": user.get("role", "user"), "redirect_to": redirect_to}


@router.post("/api/auth/logout")
def api_logout(response: Response):
    response.delete_cookie(CONFIG.admin_cookie_name)
    response.delete_cookie(CONFIG.user_cookie_name)
    response.delete_cookie(CONFIG.oauth_state_cookie_name)
    return {"status": "ok"}


@router.get("/api/auth/me")
def api_auth_me(response: Response, aqualens_user: str | None = Cookie(default=None)):
    response.headers["Cache-Control"] = "no-store"
    uid = auth_service.verify_user_cookie(aqualens_user)
    user = db.get_user_by_id(uid) if uid is not None else None
    return {
        "authenticated": user is not None,
        "user": user,
        "google_enabled": auth_service.google_enabled,
    }


@router.post("/api/profile")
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


@router.post("/api/profile/avatar")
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


@router.get("/api/auth/google/start")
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


@router.get("/api/auth/google/callback")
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
        set_auth_cookies(resp_out, user)
        return resp_out
    except Exception as exc:
        logger.warning("Google OAuth callback gagal: %s", exc)
        resp_err = RedirectResponse(url="/login?google_error=1", status_code=302)
        resp_err.delete_cookie(CONFIG.oauth_state_cookie_name)
        return resp_err
