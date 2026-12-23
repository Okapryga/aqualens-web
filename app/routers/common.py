"""Utilitas bersama untuk FastAPI routers (cookie sesi, client IP, rate limiter, validasi email)."""

from __future__ import annotations

import logging
import re

from fastapi import Request, Response

from app.config import CONFIG
from app.core.security import RateLimiter
from app.services.auth_service import auth_service

logger = logging.getLogger("aqualens")
rate_limiter = RateLimiter()

ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/bmp"}
NO_CACHE_HEADERS = {"Cache-Control": "no-store, no-cache, must-revalidate"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def set_auth_cookies(response: Response, user: dict) -> None:
    user_cookie = auth_service.sign_user_cookie(int(user["id"]), user["username"])
    response.set_cookie(
        key=CONFIG.user_cookie_name,
        value=user_cookie,
        httponly=True,
        secure=CONFIG.cookie_secure,
        samesite=CONFIG.cookie_samesite,
        max_age=auth_service.USER_TTL_SECONDS,
    )
    if user.get("role") in ("admin", "super_admin"):
        admin_cookie = auth_service.sign_admin_cookie(user["username"], user["role"])
        response.set_cookie(
            key=CONFIG.admin_cookie_name,
            value=admin_cookie,
            httponly=True,
            secure=CONFIG.cookie_secure,
            samesite=CONFIG.cookie_samesite,
            max_age=auth_service.ADMIN_TTL_SECONDS,
        )
    else:
        response.delete_cookie(
            CONFIG.admin_cookie_name,
            secure=CONFIG.cookie_secure,
            samesite=CONFIG.cookie_samesite,
        )
