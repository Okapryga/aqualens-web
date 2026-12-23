"""Router halaman HTML antarmuka AquaLens AI."""

from __future__ import annotations

from fastapi import APIRouter, Cookie
from fastapi.responses import FileResponse, RedirectResponse

from app.config import CONFIG
from app.database.repository import db
from app.routers.common import NO_CACHE_HEADERS
from app.services.auth_service import auth_service

router = APIRouter(tags=["pages"])


@router.get("/")
def landing_page():
    return FileResponse(CONFIG.static_dir / "landing.html", headers=NO_CACHE_HEADERS)


@router.get("/app")
def user_app_page():
    return FileResponse(CONFIG.static_dir / "app.html", headers=NO_CACHE_HEADERS)


@router.get("/size")
def size_page():
    return FileResponse(CONFIG.static_dir / "size.html", headers=NO_CACHE_HEADERS)


@router.get("/history")
def history_page():
    return FileResponse(CONFIG.static_dir / "history.html", headers=NO_CACHE_HEADERS)


@router.get("/admin")
def admin_page(aqualens_admin: str | None = Cookie(default=None)):
    if not auth_service.verify_admin_session(aqualens_admin, db):
        return RedirectResponse(url="/login", status_code=302)
    return FileResponse(CONFIG.static_dir / "admin.html", headers=NO_CACHE_HEADERS)


@router.get("/login")
def login_page():
    return FileResponse(CONFIG.static_dir / "login.html", headers=NO_CACHE_HEADERS)


@router.get("/profile")
def profile_page(aqualens_user: str | None = Cookie(default=None)):
    if auth_service.verify_user_cookie(aqualens_user) is None:
        return RedirectResponse(url="/login", status_code=302)
    return FileResponse(CONFIG.static_dir / "profile.html", headers=NO_CACHE_HEADERS)


@router.get("/sw.js")
def service_worker():
    return FileResponse(
        CONFIG.static_dir / "sw.js",
        media_type="application/javascript",
        headers={
            "Cache-Control": "no-cache",
            "Service-Worker-Allowed": "/",
        },
    )
