"""
DatabaseManager (OOP) untuk AquaLens AI.
Mengelola koneksi MySQL Laragon (utama) dan SQLite lokal (fallback),
serta operasi CRUD untuk tabel users, inspections, dan settings.
"""

from __future__ import annotations

from contextlib import contextmanager
import logging
import sqlite3
from datetime import datetime, timezone
from typing import Any

from app.config import AppConfig, CONFIG
from app.core.security import PasswordHasher

logger = logging.getLogger("aqualens.db")

try:
    import pymysql
    import pymysql.cursors
    HAS_PYMYSQL = True
except ImportError:
    HAS_PYMYSQL = False


class DatabaseManager:
    """Repositori data terpadu dengan dukungan MySQL Laragon dan fallback SQLite."""

    DEFAULT_SETTINGS: dict[str, str] = {
        "skin_weight": "0.60",
        "aruco_size_cm": "5.0",
        "aruco_dict": "DICT_4X4_50",
        "default_skin_engine": "hybrid_v2",
        "default_eye_engine": "ensemble",
    }

    def __init__(self, config: AppConfig = CONFIG):
        self.config = config
        self.active_backend: str = "sqlite"

    @staticmethod
    def hash_password(raw: str) -> str:
        return PasswordHasher.hash(raw)

    def _try_mysql(self, with_db: bool = True):
        if not HAS_PYMYSQL:
            return None
        try:
            kwargs: dict[str, Any] = {
                "host": self.config.mysql_host,
                "port": self.config.mysql_port,
                "user": self.config.mysql_user,
                "password": self.config.mysql_password,
                "charset": "utf8mb4",
                "cursorclass": pymysql.cursors.DictCursor,
                "connect_timeout": 2,
            }
            if with_db:
                kwargs["database"] = self.config.mysql_database
            return pymysql.connect(**kwargs)
        except Exception:
            return None

    @contextmanager
    def _sqlite_connect(self):
        self.config.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.config.sqlite_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def init_db(self) -> None:
        mconn = self._try_mysql(with_db=False)
        if mconn is not None:
            try:
                with mconn.cursor() as cur:
                    cur.execute(
                        f"CREATE DATABASE IF NOT EXISTS `{self.config.mysql_database}` "
                        "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                    )
                mconn.commit()
                mconn.close()

                mconn2 = self._try_mysql(with_db=True)
                if mconn2 is not None:
                    with mconn2.cursor() as cur:
                        cur.execute(
                            """
                            CREATE TABLE IF NOT EXISTS users (
                                id INT AUTO_INCREMENT PRIMARY KEY,
                                username VARCHAR(64) NOT NULL UNIQUE,
                                password_hash VARCHAR(128) NOT NULL,
                                role VARCHAR(20) NOT NULL DEFAULT 'user',
                                full_name VARCHAR(120),
                                email VARCHAR(160),
                                google_id VARCHAR(128),
                                avatar_url TEXT,
                                auth_provider VARCHAR(32) DEFAULT 'local',
                                created_at VARCHAR(40) NOT NULL
                            )
                            """
                        )
                        cur.execute(
                            """
                            CREATE TABLE IF NOT EXISTS inspections (
                                id INT AUTO_INCREMENT PRIMARY KEY,
                                user_id INT NULL,
                                created_at VARCHAR(40) NOT NULL,
                                mode VARCHAR(32) NOT NULL,
                                filename VARCHAR(255),
                                overall_label VARCHAR(32),
                                overall_confidence DOUBLE,
                                skin_label VARCHAR(32),
                                skin_confidence DOUBLE,
                                eye_label VARCHAR(32),
                                eye_confidence DOUBLE,
                                length_cm DOUBLE,
                                width_cm DOUBLE,
                                est_weight_g INT,
                                size_category VARCHAR(32),
                                aruco_detected TINYINT DEFAULT 0,
                                aruco_id INT,
                                segmentation_mode VARCHAR(64),
                                processing_ms INT DEFAULT 0
                            )
                            """
                        )
                        cur.execute(
                            """
                            CREATE TABLE IF NOT EXISTS settings (
                                `key` VARCHAR(64) PRIMARY KEY,
                                `value` VARCHAR(255) NOT NULL
                            )
                            """
                        )
                        now_iso = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
                        cur.execute(
                            "INSERT IGNORE INTO users (username, password_hash, role, full_name, email, auth_provider, created_at) "
                            "VALUES (%s, %s, %s, %s, %s, 'local', %s)",
                            (
                                "superadmin@gmail.com",
                                self.hash_password(self.config.default_superadmin_password),
                                "super_admin",
                                "Super Admin AquaLens",
                                "superadmin@gmail.com",
                                now_iso,
                            ),
                        )
                        for k, v in self.DEFAULT_SETTINGS.items():
                            cur.execute(
                                "INSERT IGNORE INTO settings (`key`, `value`) VALUES (%s, %s)",
                                (k, v),
                            )
                        cur.execute(
                            "UPDATE settings SET `value` = 'hybrid_v2' WHERE `key` = 'default_skin_engine' AND `value` IN ('finetune', 'hybrid')"
                        )
                    mconn2.commit()
                    mconn2.close()
                    self.active_backend = "mysql_laragon"
                    return
            except Exception:
                pass

        self.active_backend = "sqlite"
        with self._sqlite_connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user',
                    full_name TEXT,
                    email TEXT,
                    google_id TEXT,
                    avatar_url TEXT,
                    auth_provider TEXT DEFAULT 'local',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS inspections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    created_at TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    filename TEXT,
                    overall_label TEXT,
                    overall_confidence REAL,
                    skin_label TEXT,
                    skin_confidence REAL,
                    eye_label TEXT,
                    eye_confidence REAL,
                    length_cm REAL,
                    width_cm REAL,
                    est_weight_g INTEGER,
                    size_category TEXT,
                    aruco_detected INTEGER DEFAULT 0,
                    aruco_id INTEGER,
                    segmentation_mode TEXT,
                    processing_ms INTEGER DEFAULT 0
                )
                """
            )
            conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            user_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
            for col, ddl in [
                ("email", "ALTER TABLE users ADD COLUMN email TEXT"),
                ("google_id", "ALTER TABLE users ADD COLUMN google_id TEXT"),
                ("avatar_url", "ALTER TABLE users ADD COLUMN avatar_url TEXT"),
                ("auth_provider", "ALTER TABLE users ADD COLUMN auth_provider TEXT DEFAULT 'local'"),
            ]:
                if col not in user_cols:
                    conn.execute(ddl)
            insp_cols = {r["name"] for r in conn.execute("PRAGMA table_info(inspections)").fetchall()}
            if "user_id" not in insp_cols:
                conn.execute("ALTER TABLE inspections ADD COLUMN user_id INTEGER")

            now_iso = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
            conn.execute(
                "INSERT OR IGNORE INTO users (username, password_hash, role, full_name, email, auth_provider, created_at) "
                "VALUES (?, ?, ?, ?, ?, 'local', ?)",
                (
                    "superadmin@gmail.com",
                    self.hash_password(self.config.default_superadmin_password),
                    "super_admin",
                    "Super Admin AquaLens",
                    "superadmin@gmail.com",
                    now_iso,
                ),
            )
            for k, v in self.DEFAULT_SETTINGS.items():
                conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))
            conn.execute(
                "UPDATE settings SET value = 'hybrid_v2' WHERE key = 'default_skin_engine' AND value IN ('finetune', 'hybrid')"
            )
            conn.commit()

    def _upgrade_password_hash(self, user_id: int, new_hash: str) -> None:
        """Upgrade otomatis hash SHA-256 lama ke scrypt saat user berhasil login."""
        if self.active_backend == "mysql_laragon":
            conn = self._try_mysql(with_db=True)
            if conn is not None:
                try:
                    with conn.cursor() as cur:
                        cur.execute("UPDATE users SET password_hash = %s WHERE id = %s", (new_hash, user_id))
                    conn.commit()
                    conn.close()
                    return
                except Exception as exc:
                    logger.warning("Gagal upgrade password hash MySQL untuk user %s: %s", user_id, exc)
                    conn.close()
        with self._sqlite_connect() as conn:
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, user_id))
            conn.commit()

    def authenticate_user(self, identifier: str, password: str) -> dict[str, Any] | None:
        ident = identifier.strip().lower()
        row: dict[str, Any] | None = None

        if self.active_backend == "mysql_laragon":
            conn = self._try_mysql(with_db=True)
            if conn is not None:
                try:
                    with conn.cursor() as cur:
                        cur.execute(
                            "SELECT id, username, password_hash, role, full_name, email, avatar_url, auth_provider "
                            "FROM users WHERE LOWER(username) = %s OR LOWER(email) = %s LIMIT 1",
                            (ident, ident),
                        )
                        found = cur.fetchone()
                        row = dict(found) if found else None
                    conn.close()
                except Exception as exc:
                    logger.error("Error authenticate_user MySQL: %s", exc)
                    conn.close()
                    row = None
        else:
            with self._sqlite_connect() as conn:
                found = conn.execute(
                    "SELECT id, username, password_hash, role, full_name, email, avatar_url, auth_provider "
                    "FROM users WHERE LOWER(username) = ? OR LOWER(email) = ? LIMIT 1",
                    (ident, ident),
                ).fetchone()
                row = dict(found) if found else None

        if not row:
            return None

        valid, needs_rehash = PasswordHasher.verify(password, str(row.get("password_hash") or ""))
        if not valid:
            return None

        if needs_rehash:
            self._upgrade_password_hash(int(row["id"]), PasswordHasher.hash(password))

        row.pop("password_hash", None)
        return row

    def register_user(self, username: str, password: str, full_name: str, email: str | None = None) -> dict[str, Any] | None:
        now_iso = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        pw_hash = self.hash_password(password)
        clean_user = username.strip().lower()
        if self.active_backend == "mysql_laragon":
            conn = self._try_mysql(with_db=True)
            if conn is not None:
                try:
                    with conn.cursor() as cur:
                        cur.execute(
                            "INSERT INTO users (username, password_hash, role, full_name, email, auth_provider, created_at) "
                            "VALUES (%s, %s, 'user', %s, %s, 'local', %s)",
                            (clean_user, pw_hash, full_name.strip(), email, now_iso),
                        )
                        uid = int(cur.lastrowid)
                    conn.commit()
                    conn.close()
                    return self.get_user_by_id(uid)
                except Exception:
                    conn.close()
                    return None
        with self._sqlite_connect() as conn:
            try:
                cur = conn.execute(
                    "INSERT INTO users (username, password_hash, role, full_name, email, auth_provider, created_at) "
                    "VALUES (?, ?, 'user', ?, ?, 'local', ?)",
                    (clean_user, pw_hash, full_name.strip(), email, now_iso),
                )
                conn.commit()
                return self.get_user_by_id(int(cur.lastrowid))
            except sqlite3.IntegrityError:
                return None

    def upsert_google_user(self, google_id: str, email: str, full_name: str, avatar_url: str | None = None) -> dict[str, Any] | None:
        now_iso = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        uname = email.split("@")[0].lower() + "_" + google_id[-4:]
        pw_hash = self.hash_password(f"google_oauth_{google_id}")

        if self.active_backend == "mysql_laragon":
            conn = self._try_mysql(with_db=True)
            if conn is not None:
                try:
                    with conn.cursor() as cur:
                        cur.execute("SELECT id FROM users WHERE google_id = %s OR email = %s", (google_id, email))
                        row = cur.fetchone()
                        if row:
                            uid = int(row["id"])
                            cur.execute(
                                "UPDATE users SET full_name = %s, avatar_url = %s, google_id = %s, auth_provider = 'google' WHERE id = %s",
                                (full_name, avatar_url, google_id, uid),
                            )
                        else:
                            cur.execute(
                                "INSERT INTO users (username, password_hash, role, full_name, email, google_id, avatar_url, auth_provider, created_at) "
                                "VALUES (%s, %s, 'user', %s, %s, %s, %s, 'google', %s)",
                                (uname, pw_hash, full_name, email, google_id, avatar_url, now_iso),
                            )
                            uid = int(cur.lastrowid)
                    conn.commit()
                    conn.close()
                    return self.get_user_by_id(uid)
                except Exception:
                    conn.close()

        with self._sqlite_connect() as conn:
            row = conn.execute("SELECT id FROM users WHERE google_id = ? OR email = ?", (google_id, email)).fetchone()
            if row:
                uid = int(row["id"])
                conn.execute(
                    "UPDATE users SET full_name = ?, avatar_url = ?, google_id = ?, auth_provider = 'google' WHERE id = ?",
                    (full_name, avatar_url, google_id, uid),
                )
            else:
                cur = conn.execute(
                    "INSERT INTO users (username, password_hash, role, full_name, email, google_id, avatar_url, auth_provider, created_at) "
                    "VALUES (?, ?, 'user', ?, ?, ?, ?, 'google', ?)",
                    (uname, pw_hash, full_name, email, google_id, avatar_url, now_iso),
                )
                uid = int(cur.lastrowid)
            conn.commit()
        return self.get_user_by_id(uid)

    def get_user_by_id(self, user_id: int) -> dict[str, Any] | None:
        if self.active_backend == "mysql_laragon":
            conn = self._try_mysql(with_db=True)
            if conn is not None:
                try:
                    with conn.cursor() as cur:
                        cur.execute(
                            "SELECT id, username, role, full_name, email, avatar_url, auth_provider, created_at "
                            "FROM users WHERE id = %s",
                            (user_id,),
                        )
                        row = cur.fetchone()
                    conn.close()
                    return dict(row) if row else None
                except Exception:
                    conn.close()
        with self._sqlite_connect() as conn:
            row = conn.execute(
                "SELECT id, username, role, full_name, email, avatar_url, auth_provider, created_at "
                "FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        return dict(row) if row else None

    def get_user_by_identifier(self, identifier: str) -> dict[str, Any] | None:
        """Ambil user terbaru dari database berdasarkan username atau email (untuk validasi role live)."""
        ident = identifier.strip().lower()
        if self.active_backend == "mysql_laragon":
            conn = self._try_mysql(with_db=True)
            if conn is not None:
                try:
                    with conn.cursor() as cur:
                        cur.execute(
                            "SELECT id, username, role, full_name, email, avatar_url, auth_provider, created_at "
                            "FROM users WHERE LOWER(username) = %s OR LOWER(email) = %s LIMIT 1",
                            (ident, ident),
                        )
                        row = cur.fetchone()
                    conn.close()
                    return dict(row) if row else None
                except Exception as exc:
                    logger.error("Error get_user_by_identifier MySQL: %s", exc)
                    conn.close()
        with self._sqlite_connect() as conn:
            row = conn.execute(
                "SELECT id, username, role, full_name, email, avatar_url, auth_provider, created_at "
                "FROM users WHERE LOWER(username) = ? OR LOWER(email) = ? LIMIT 1",
                (ident, ident),
            ).fetchone()
        return dict(row) if row else None

    def update_user_profile(
        self,
        user_id: int,
        full_name: str,
        email: str | None = None,
        avatar_url: str | None = None,
    ) -> dict[str, Any] | None:
        clean_name = full_name.strip()
        clean_email = email.strip().lower() if email and email.strip() else None

        if clean_email:
            existing = self.get_user_by_identifier(clean_email)
            if existing and int(existing["id"]) != int(user_id):
                raise ValueError("Email tersebut sudah digunakan oleh akun lain.")

        if self.active_backend == "mysql_laragon":
            conn = self._try_mysql(with_db=True)
            if conn is not None:
                try:
                    with conn.cursor() as cur:
                        if avatar_url is not None:
                            cur.execute(
                                "UPDATE users SET full_name = %s, email = COALESCE(%s, email), avatar_url = %s WHERE id = %s",
                                (clean_name, clean_email, avatar_url, user_id),
                            )
                        else:
                            cur.execute(
                                "UPDATE users SET full_name = %s, email = COALESCE(%s, email) WHERE id = %s",
                                (clean_name, clean_email, user_id),
                            )
                    conn.commit()
                    conn.close()
                    return self.get_user_by_id(user_id)
                except Exception as exc:
                    logger.error("Error update_user_profile MySQL: %s", exc)
                    conn.close()
        with self._sqlite_connect() as conn:
            if avatar_url is not None:
                conn.execute(
                    "UPDATE users SET full_name = ?, email = COALESCE(?, email), avatar_url = ? WHERE id = ?",
                    (clean_name, clean_email, avatar_url, user_id),
                )
            else:
                conn.execute(
                    "UPDATE users SET full_name = ?, email = COALESCE(?, email) WHERE id = ?",
                    (clean_name, clean_email, user_id),
                )
            conn.commit()
        return self.get_user_by_id(user_id)

    def get_all_users(self, limit: int = 100) -> list[dict[str, Any]]:
        lim = max(1, min(500, limit))
        sql = """
            SELECT u.id, u.username, u.role, u.full_name, u.email, u.auth_provider, u.created_at,
                   COUNT(i.id) AS total_scans
            FROM users u
            LEFT JOIN inspections i ON i.user_id = u.id
            GROUP BY u.id, u.username, u.role, u.full_name, u.email, u.auth_provider, u.created_at
            ORDER BY u.id ASC
            LIMIT %s
        """
        if self.active_backend == "mysql_laragon":
            conn = self._try_mysql(with_db=True)
            if conn is not None:
                try:
                    with conn.cursor() as cur:
                        cur.execute(sql, (lim,))
                        rows = list(cur.fetchall())
                    conn.close()
                    return rows
                except Exception:
                    conn.close()
        with self._sqlite_connect() as conn:
            rows = conn.execute(sql.replace("%s", "?"), (lim,)).fetchall()
        return [dict(r) for r in rows]

    def create_admin_user(self, email: str, password: str, full_name: str) -> dict[str, Any] | None:
        now_iso = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        clean_email = email.strip().lower()
        pw_hash = self.hash_password(password)
        if self.active_backend == "mysql_laragon":
            conn = self._try_mysql(with_db=True)
            if conn is not None:
                try:
                    with conn.cursor() as cur:
                        cur.execute(
                            "INSERT INTO users (username, password_hash, role, full_name, email, auth_provider, created_at) "
                            "VALUES (%s, %s, 'admin', %s, %s, 'local', %s)",
                            (clean_email, pw_hash, full_name.strip(), clean_email, now_iso),
                        )
                        uid = int(cur.lastrowid)
                    conn.commit()
                    conn.close()
                    return self.get_user_by_id(uid)
                except Exception:
                    conn.close()
                    return None
        with self._sqlite_connect() as conn:
            try:
                cur = conn.execute(
                    "INSERT INTO users (username, password_hash, role, full_name, email, auth_provider, created_at) "
                    "VALUES (?, ?, 'admin', ?, ?, 'local', ?)",
                    (clean_email, pw_hash, full_name.strip(), clean_email, now_iso),
                )
                conn.commit()
                return self.get_user_by_id(int(cur.lastrowid))
            except sqlite3.IntegrityError:
                return None

    def update_user_role(self, user_id: int, role: str) -> dict[str, Any] | None:
        if role not in ("admin", "user"):
            return None
        target = self.get_user_by_id(user_id)
        if not target or target.get("role") == "super_admin":
            return None
        if self.active_backend == "mysql_laragon":
            conn = self._try_mysql(with_db=True)
            if conn is not None:
                try:
                    with conn.cursor() as cur:
                        cur.execute("UPDATE users SET role = %s WHERE id = %s AND role != 'super_admin'", (role, user_id))
                    conn.commit()
                    conn.close()
                    return self.get_user_by_id(user_id)
                except Exception:
                    conn.close()
        with self._sqlite_connect() as conn:
            conn.execute("UPDATE users SET role = ? WHERE id = ? AND role != 'super_admin'", (role, user_id))
            conn.commit()
        return self.get_user_by_id(user_id)

    def get_settings(self) -> dict[str, Any]:
        rows: list[dict[str, Any]] = []
        if self.active_backend == "mysql_laragon":
            conn = self._try_mysql(with_db=True)
            if conn is not None:
                try:
                    with conn.cursor() as cur:
                        cur.execute("SELECT `key`, `value` FROM settings")
                        rows = list(cur.fetchall())
                    conn.close()
                except Exception:
                    conn.close()
        if not rows:
            with self._sqlite_connect() as conn:
                rows = [dict(r) for r in conn.execute("SELECT key, value FROM settings").fetchall()]
        raw = {r["key"]: r["value"] for r in rows}
        merged = {**self.DEFAULT_SETTINGS, **raw}
        return {
            "skin_weight": float(merged["skin_weight"]),
            "aruco_size_cm": float(merged["aruco_size_cm"]),
            "aruco_dict": str(merged["aruco_dict"]),
            "default_skin_engine": str(merged["default_skin_engine"]),
            "default_eye_engine": str(merged["default_eye_engine"]),
        }

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        allowed = set(self.DEFAULT_SETTINGS.keys())
        if self.active_backend == "mysql_laragon":
            conn = self._try_mysql(with_db=True)
            if conn is not None:
                try:
                    with conn.cursor() as cur:
                        for k, v in updates.items():
                            if k in allowed and v is not None:
                                cur.execute(
                                    "INSERT INTO settings (`key`, `value`) VALUES (%s, %s) "
                                    "ON DUPLICATE KEY UPDATE `value` = VALUES(`value`)",
                                    (k, str(v)),
                                )
                    conn.commit()
                    conn.close()
                    return self.get_settings()
                except Exception:
                    conn.close()
        with self._sqlite_connect() as conn:
            for k, v in updates.items():
                if k in allowed and v is not None:
                    conn.execute(
                        "INSERT INTO settings (key, value) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        (k, str(v)),
                    )
            conn.commit()
        return self.get_settings()

    def log_inspection(self, payload: dict[str, Any], user_id: int | None = None) -> int:
        now_iso = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        overall = payload.get("overall") or {}
        skin = payload.get("skin") or {}
        eye = payload.get("eye") or {}
        size = payload.get("size") or {}
        seg_mode = skin.get("segmentation_mode") or size.get("segmentation_mode")

        vals = (
            user_id, now_iso, payload.get("mode", "all"), payload.get("filename"),
            overall.get("label"), overall.get("confidence"),
            skin.get("label"), skin.get("confidence"),
            eye.get("label"), eye.get("confidence"),
            size.get("length_cm"), size.get("width_cm"), size.get("est_weight_g"), size.get("category"),
            1 if size.get("aruco_detected") else 0, size.get("aruco_id"),
            seg_mode, int(payload.get("total_processing_ms") or 0),
        )
        if self.active_backend == "mysql_laragon":
            conn = self._try_mysql(with_db=True)
            if conn is not None:
                try:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            INSERT INTO inspections (
                                user_id, created_at, mode, filename,
                                overall_label, overall_confidence,
                                skin_label, skin_confidence,
                                eye_label, eye_confidence,
                                length_cm, width_cm, est_weight_g, size_category,
                                aruco_detected, aruco_id, segmentation_mode, processing_ms
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            vals,
                        )
                        last_id = int(cur.lastrowid)
                    conn.commit()
                    conn.close()
                    return last_id
                except Exception:
                    conn.close()
        with self._sqlite_connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO inspections (
                    user_id, created_at, mode, filename,
                    overall_label, overall_confidence,
                    skin_label, skin_confidence,
                    eye_label, eye_confidence,
                    length_cm, width_cm, est_weight_g, size_category,
                    aruco_detected, aruco_id, segmentation_mode, processing_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                vals,
            )
            conn.commit()
            return int(cur.lastrowid)

    def get_history(
        self,
        limit: int = 50,
        status: str | None = None,
        mode: str | None = None,
        user_id: int | None = None,
    ) -> list[dict[str, Any]]:
        lim = max(1, min(500, limit))
        if self.active_backend == "mysql_laragon":
            conn = self._try_mysql(with_db=True)
            if conn is not None:
                try:
                    q = """
                        SELECT i.*, u.full_name AS user_full_name, u.email AS user_email,
                               u.username AS user_username, u.role AS user_role
                        FROM inspections i
                        LEFT JOIN users u ON u.id = i.user_id
                        WHERE 1=1
                    """
                    p: list[Any] = []
                    if user_id is not None:
                        q += " AND i.user_id = %s"
                        p.append(user_id)
                    if status and status != "all":
                        q += " AND i.overall_label = %s"
                        p.append(status)
                    if mode and mode != "all_modes":
                        q += " AND i.mode = %s"
                        p.append(mode)
                    q += " ORDER BY i.id DESC LIMIT %s"
                    p.append(lim)
                    with conn.cursor() as cur:
                        cur.execute(q, p)
                        res = list(cur.fetchall())
                    conn.close()
                    return res
                except Exception as exc:
                    logger.error("Error get_history MySQL: %s", exc)
                    conn.close()

        query = """
            SELECT i.*, u.full_name AS user_full_name, u.email AS user_email,
                   u.username AS user_username, u.role AS user_role
            FROM inspections i
            LEFT JOIN users u ON u.id = i.user_id
            WHERE 1=1
        """
        params: list[Any] = []
        if user_id is not None:
            query += " AND i.user_id = ?"
            params.append(user_id)
        if status and status != "all":
            query += " AND i.overall_label = ?"
            params.append(status)
        if mode and mode != "all_modes":
            query += " AND i.mode = ?"
            params.append(mode)
        query += " ORDER BY i.id DESC LIMIT ?"
        params.append(lim)

        with self._sqlite_connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

    def get_admin_analytics(self, days: int = 7) -> dict[str, Any]:
        items = self.get_history(limit=500)
        total = len(items)
        fresh_counts = {"segar": 0, "kurang_segar": 0, "busuk": 0}
        size_cat_counts = {"Kecil": 0, "Sedang": 0, "Besar": 0}
        seg_counts: dict[str, int] = {}
        lengths: list[float] = []
        latencies: list[int] = []
        aruco_attempts = aruco_hits = both_fresh_agree = both_fresh_total = 0
        daily_map: dict[str, dict[str, int]] = {}

        for it in items:
            lbl = it.get("overall_label")
            if lbl in fresh_counts:
                fresh_counts[lbl] += 1
            cat = it.get("size_category")
            if cat in size_cat_counts:
                size_cat_counts[cat] += 1
            if it.get("length_cm") is not None:
                lengths.append(float(it["length_cm"]))
            if it.get("processing_ms") is not None and int(it["processing_ms"]) > 0:
                latencies.append(int(it["processing_ms"]))
            if it.get("mode") in ("all", "size"):
                aruco_attempts += 1
                if it.get("aruco_detected"):
                    aruco_hits += 1
            if it.get("skin_label") and it.get("eye_label"):
                both_fresh_total += 1
                if it["skin_label"] == it["eye_label"]:
                    both_fresh_agree += 1
            seg = it.get("segmentation_mode")
            if seg:
                seg_counts[seg] = seg_counts.get(seg, 0) + 1
            day_key = (it.get("created_at") or "")[:10]
            if day_key:
                if day_key not in daily_map:
                    daily_map[day_key] = {"date": day_key, "segar": 0, "kurang_segar": 0, "busuk": 0, "total": 0}
                daily_map[day_key]["total"] += 1
                if lbl in ("segar", "kurang_segar", "busuk"):
                    daily_map[day_key][lbl] += 1

        daily_trend = sorted(daily_map.values(), key=lambda x: x["date"])[-max(1, min(30, days)):]
        total_labeled = sum(fresh_counts.values())

        return {
            "db_backend": self.active_backend,
            "kpis": {
                "total_inspections": total,
                "fresh_rate_pct": round(fresh_counts["segar"] / total_labeled * 100, 1) if total_labeled else 0.0,
                "aruco_success_pct": round(aruco_hits / aruco_attempts * 100, 1) if aruco_attempts else 0.0,
                "avg_length_cm": round(sum(lengths) / len(lengths), 1) if lengths else 0.0,
                "avg_latency_ms": int(round(sum(latencies) / len(latencies))) if latencies else 0,
                "skin_eye_agreement_pct": round(both_fresh_agree / both_fresh_total * 100, 1) if both_fresh_total else 0.0,
                "skin_eye_pairs": both_fresh_total,
            },
            "freshness_distribution": fresh_counts,
            "size_distribution": size_cat_counts,
            "segmentation_modes": seg_counts,
            "daily_trend": daily_trend,
            "recent_logs": items[:25],
        }


db = DatabaseManager()
