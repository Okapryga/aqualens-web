"""
Konfigurasi terpusat untuk aplikasi AquaLens AI.
Memuat variabel lingkungan dari file `.env` (jika tersedia) dan memastikan
session secret selalu kuat secara kriptografis.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass


def _load_or_create_secret(data_dir: Path) -> bytes:
    """
    Ambil AQUALENS_SECRET dari environment. Jika kosong, buat secret acak 256-bit
    dan simpan di data/.secret_key agar sesi tidak rusak saat restart namun tetap aman.
    """
    env_secret = os.environ.get("AQUALENS_SECRET", "").strip()
    if env_secret:
        return env_secret.encode("utf-8")

    secret_file = data_dir / ".secret_key"
    data_dir.mkdir(parents=True, exist_ok=True)
    if secret_file.is_file():
        existing = secret_file.read_text(encoding="utf-8").strip()
        if len(existing) >= 32:
            return existing.encode("utf-8")

    generated = secrets.token_hex(32)
    secret_file.write_text(generated, encoding="utf-8")
    return generated.encode("utf-8")


def _parse_bool(val: str | None, default: bool = False) -> bool:
    if val is None or val == "":
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _parse_csv(val: str | None, default: tuple[str, ...]) -> tuple[str, ...]:
    if not val or not val.strip():
        return default
    return tuple(item.strip() for item in val.split(",") if item.strip())


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"


@dataclass(frozen=True)
class AppConfig:
    base_dir: Path = BASE_DIR
    static_dir: Path = BASE_DIR / "static"
    data_dir: Path = DATA_DIR
    logs_dir: Path = DATA_DIR / "logs"
    avatar_dir: Path = DATA_DIR / "uploads" / "avatars"
    sqlite_path: Path = DATA_DIR / "aqualens.db"

    skin_hybrid_v2_dir: Path = BASE_DIR / "models" / "skin" / "hybrid_v2"
    skin_finetune_dir: Path = BASE_DIR / "models" / "skin" / "densenet121_finetune"
    skin_hybrid_v1_path: Path = BASE_DIR / "models" / "skin" / "hybrid_svm" / "fish_hybrid_densenet121.joblib"
    eye_models_dir: Path = BASE_DIR / "models" / "eye"
    size_yolo_model_path: Path = BASE_DIR / "models" / "size" / "best.pt"

    env: str = os.environ.get("AQUALENS_ENV", "development").strip().lower()
    is_hf_space: bool = bool(os.environ.get("SPACE_ID", "").strip())
    cookie_secure: bool = _parse_bool(
        os.environ.get("AQUALENS_COOKIE_SECURE"),
        default=(
            os.environ.get("AQUALENS_ENV", "").strip().lower() == "production"
            or bool(os.environ.get("SPACE_ID", "").strip())
        ),
    )
    cookie_samesite: str = (
        os.environ.get("AQUALENS_COOKIE_SAMESITE", "").strip().lower()
        or ("none" if os.environ.get("SPACE_ID", "").strip() else "lax")
    )
    allowed_origins: tuple[str, ...] = field(
        default_factory=lambda: _parse_csv(
            os.environ.get("AQUALENS_ALLOWED_ORIGINS"),
            ("http://127.0.0.1:8000", "http://localhost:8000"),
        )
    )

    database_url: str = (
        os.environ.get("AQUALENS_DATABASE_URL") or os.environ.get("DATABASE_URL") or ""
    ).strip()

    mysql_host: str = os.environ.get("AQUALENS_MYSQL_HOST", "127.0.0.1")
    mysql_port: int = int(os.environ.get("AQUALENS_MYSQL_PORT", "3306"))
    mysql_user: str = os.environ.get("AQUALENS_MYSQL_USER", "root")
    mysql_password: str = os.environ.get("AQUALENS_MYSQL_PASSWORD", "")
    mysql_database: str = os.environ.get("AQUALENS_MYSQL_DB", "aqualens")

    session_secret: bytes = field(default_factory=lambda: _load_or_create_secret(DATA_DIR))
    default_superadmin_password: str = os.environ.get("AQUALENS_DEFAULT_SUPERADMIN_PASSWORD", "admin123")
    google_client_id: str = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    google_client_secret: str = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()

    max_upload_bytes: int = 10 * 1024 * 1024
    max_avatar_bytes: int = 5 * 1024 * 1024
    admin_cookie_name: str = "aqualens_admin"
    user_cookie_name: str = "aqualens_user"
    oauth_state_cookie_name: str = "aqualens_oauth_state"

    @property
    def is_production(self) -> bool:
        return self.env == "production"


CONFIG = AppConfig()
