"""
AuthService (OOP) untuk manajemen sesi cookie bertanda tangan HMAC (dengan expiry),
validasi role live terhadap database, dan Google OAuth 2.0 dengan proteksi CSRF `state`.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
import urllib.parse
import urllib.request
from typing import Any

from app.config import AppConfig, CONFIG


class AuthService:
    """Mengelola tanda tangan cookie sesi, verifikasi role live, dan alur login Google OAuth."""

    ADMIN_TTL_SECONDS = 86400        # 24 jam
    USER_TTL_SECONDS = 86400 * 7     # 7 hari

    def __init__(self, config: AppConfig = CONFIG):
        self.config = config

    def _sign(self, payload: str) -> str:
        return hmac.new(self.config.session_secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()

    def sign_admin_cookie(self, username: str, role: str) -> str:
        exp = int(time.time()) + self.ADMIN_TTL_SECONDS
        payload = f"{username}:{role}:{exp}"
        return f"{payload}:{self._sign(payload)}"

    def verify_admin_cookie(self, token: str | None) -> dict[str, str] | None:
        if not token:
            return None
        parts = token.split(":")
        if len(parts) != 4:
            return None
        username, role, exp_str, sig = parts
        if role not in ("admin", "super_admin"):
            return None
        try:
            exp = int(exp_str)
        except ValueError:
            return None
        if exp < int(time.time()):
            return None
        expected = self._sign(f"{username}:{role}:{exp_str}")
        if hmac.compare_digest(sig, expected):
            return {"username": username, "role": role}
        return None

    def verify_admin_session(self, token: str | None, db_manager: Any) -> dict[str, Any] | None:
        """
        Verifikasi cookie admin sekaligus mencocokkan role terbaru di database.
        Mencegah admin yang sudah diturunkan ke 'user' tetap bisa mengakses panel admin.
        """
        sess = self.verify_admin_cookie(token)
        if not sess:
            return None
        user = db_manager.get_user_by_identifier(sess["username"])
        if not user or user.get("role") not in ("admin", "super_admin"):
            return None
        return {
            "id": int(user["id"]),
            "username": user["username"],
            "email": user.get("email") or user["username"],
            "full_name": user.get("full_name") or user["username"],
            "role": user["role"],
        }

    def sign_user_cookie(self, user_id: int, username: str) -> str:
        exp = int(time.time()) + self.USER_TTL_SECONDS
        payload = f"{user_id}:{username}:user:{exp}"
        return f"{payload}:{self._sign(payload)}"

    def verify_user_cookie(self, token: str | None) -> int | None:
        if not token:
            return None
        parts = token.split(":")
        if len(parts) != 5:
            return None
        uid_str, username, role, exp_str, sig = parts
        if role != "user":
            return None
        try:
            exp = int(exp_str)
            uid = int(uid_str)
        except ValueError:
            return None
        if exp < int(time.time()):
            return None
        expected = self._sign(f"{uid_str}:{username}:{role}:{exp_str}")
        if hmac.compare_digest(sig, expected):
            return uid
        return None

    @staticmethod
    def generate_oauth_state() -> str:
        return secrets.token_urlsafe(24)

    @staticmethod
    def verify_oauth_state(received_state: str | None, cookie_state: str | None) -> bool:
        if not received_state or not cookie_state:
            return False
        return hmac.compare_digest(received_state, cookie_state)

    @property
    def google_enabled(self) -> bool:
        return bool(self.config.google_client_id and self.config.google_client_secret)

    def build_google_auth_url(self, callback_url: str, state: str) -> str:
        params = urllib.parse.urlencode({
            "client_id": self.config.google_client_id,
            "redirect_uri": callback_url,
            "response_type": "code",
            "scope": "openid email profile",
            "prompt": "select_account",
            "state": state,
        })
        return f"https://accounts.google.com/o/oauth2/v2/auth?{params}"

    def exchange_google_code(self, code: str, callback_url: str) -> dict[str, Any]:
        token_data = urllib.parse.urlencode({
            "code": code,
            "client_id": self.config.google_client_id,
            "client_secret": self.config.google_client_secret,
            "redirect_uri": callback_url,
            "grant_type": "authorization_code",
        }).encode("utf-8")
        req = urllib.request.Request("https://oauth2.googleapis.com/token", data=token_data, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            tok = json.loads(resp.read().decode("utf-8"))
        access_token = tok.get("access_token")
        if not access_token:
            raise ValueError("Token akses Google tidak diterima.")
        ureq = urllib.request.Request(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        with urllib.request.urlopen(ureq, timeout=10) as uresp:
            return json.loads(uresp.read().decode("utf-8"))


auth_service = AuthService()
