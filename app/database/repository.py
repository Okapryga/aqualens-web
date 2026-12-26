"""
DatabaseManager (OOP) untuk AquaLens AI.
Mengelola koneksi PostgreSQL/Supabase (prioritas 1), MySQL Laragon (prioritas 2),
dan SQLite lokal (fallback saat startup), menggunakan satu adapter query terpadu
tanpa duplikasi SQL dan tanpa risiko split-brain.
"""

from __future__ import annotations

from contextlib import contextmanager
import logging
import sqlite3
from datetime import datetime, timezone
from typing import Any, Sequence

from app.config import AppConfig, CONFIG
from app.core.security import PasswordHasher

logger = logging.getLogger("aqualens.db")

_integrity_errors: list[type[Exception]] = [sqlite3.IntegrityError]

try:
    import pymysql
    import pymysql.cursors

    HAS_PYMYSQL = True
    _integrity_errors.append(pymysql.IntegrityError)
except ImportError:
    pymysql = None  # type: ignore[assignment]
    HAS_PYMYSQL = False

try:
    import psycopg2
    import psycopg2.extras
    import psycopg2.pool

    HAS_PSYCOPG2 = True
    _integrity_errors.append(psycopg2.IntegrityError)
except ImportError:
    psycopg2 = None  # type: ignore[assignment]
    HAS_PSYCOPG2 = False

INTEGRITY_ERRORS: tuple[type[Exception], ...] = tuple(_integrity_errors)


class DatabaseManager:
    """Repositori data terpadu dengan dukungan PostgreSQL/Supabase, MySQL Laragon, dan fallback SQLite."""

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
        self._pg_pool: Any = None

    @staticmethod
    def hash_password(raw: str) -> str:
        return PasswordHasher.hash(raw)

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    def _pg_connect_kwargs(self) -> dict[str, Any] | None:
        dsn = (self.config.database_url or "").strip()
        if not dsn or not dsn.startswith(("postgres://", "postgresql://")):
            return None
        if not HAS_PSYCOPG2:
            logger.warning("AQUALENS_DATABASE_URL terdeteksi, tetapi psycopg2-binary belum terpasang.")
            return None
        kwargs: dict[str, Any] = {
            "dsn": dsn,
            "cursor_factory": psycopg2.extras.RealDictCursor,
            "connect_timeout": 5,
        }
        if "sslmode=" not in dsn.lower():
            kwargs["sslmode"] = "require"
        return kwargs

    def _get_pg_pool(self):
        if self._pg_pool is not None:
            return self._pg_pool
        kwargs = self._pg_connect_kwargs()
        if kwargs is None:
            return None
        try:
            self._pg_pool = psycopg2.pool.ThreadedConnectionPool(minconn=1, maxconn=5, **kwargs)
            return self._pg_pool
        except Exception as exc:
            logger.warning("Gagal membuat connection pool PostgreSQL/Supabase: %s", exc)
            return None

    def _try_postgres(self):
        kwargs = self._pg_connect_kwargs()
        if kwargs is None:
            return None
        try:
            return psycopg2.connect(**kwargs)
        except Exception as exc:
            logger.warning("Gagal terhubung ke PostgreSQL/Supabase: %s", exc)
            return None

    def close(self) -> None:
        """Menutup connection pool PostgreSQL secara bersih saat aplikasi berhenti."""
        if self._pg_pool is not None:
            try:
                self._pg_pool.closeall()
            except Exception:
                pass
            self._pg_pool = None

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

    @contextmanager
    def _connect(self):
        """Context manager koneksi terpadu sesuai backend aktif (Supabase Pool / MySQL / SQLite)."""
        if self.active_backend == "postgres_supabase":
            pool = self._get_pg_pool()
            if pool is None:
                raise RuntimeError("Koneksi PostgreSQL/Supabase terputus.")
            conn = pool.getconn()
            if conn.closed:
                pool.putconn(conn, close=True)
                conn = pool.getconn()
            broken = False
            try:
                yield conn
            except psycopg2.OperationalError:
                broken = True
                raise
            finally:
                pool.putconn(conn, close=bool(broken or conn.closed))
            return

        if self.active_backend == "mysql_laragon":
            conn = self._try_mysql(with_db=True)
            if conn is None:
                raise RuntimeError("Koneksi MySQL terputus.")
            try:
                yield conn
            finally:
                conn.close()
            return

        with self._sqlite_connect() as conn:
            yield conn

    def _adapt_sql(self, sql: str) -> str:
        if self.active_backend == "postgres_supabase":
            return sql.replace("`", '"').replace("?", "%s")
        if self.active_backend == "mysql_laragon":
            return sql.replace("?", "%s")
        return sql

    def _fetchone(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        with self._connect() as conn:
            if self.active_backend == "sqlite":
                row = conn.execute(sql, tuple(params)).fetchone()
            else:
                with conn.cursor() as cur:
                    cur.execute(self._adapt_sql(sql), tuple(params))
                    row = cur.fetchone()
            return dict(row) if row else None

    def _fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if self.active_backend == "sqlite":
                rows = conn.execute(sql, tuple(params)).fetchall()
            else:
                with conn.cursor() as cur:
                    cur.execute(self._adapt_sql(sql), tuple(params))
                    rows = cur.fetchall()
            return [dict(r) for r in rows]

    def _execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        with self._connect() as conn:
            if self.active_backend == "sqlite":
                cur = conn.execute(sql, tuple(params))
                conn.commit()
                return int(cur.lastrowid or 0)

            adapted = self._adapt_sql(sql).strip()
            wants_pg_id = False
            if self.active_backend == "postgres_supabase":
                upper = adapted.upper()
                wants_pg_id = (
                    upper.startswith("INSERT INTO USERS") or upper.startswith("INSERT INTO INSPECTIONS")
                ) and "RETURNING" not in upper
                if wants_pg_id:
                    adapted = adapted.rstrip(";") + " RETURNING id"

            try:
                with conn.cursor() as cur:
                    cur.execute(adapted, tuple(params))
                    if wants_pg_id:
                        row = cur.fetchone()
                        last_id = int(row["id"]) if row and "id" in row else 0
                    else:
                        last_id = int(getattr(cur, "lastrowid", 0) or 0)
                conn.commit()
                return last_id
            except Exception:
                conn.rollback()
                raise

    def init_db(self) -> None:
        pgconn = self._try_postgres()
        if pgconn is not None:
            try:
                with pgconn.cursor() as cur:
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS users (
                            id SERIAL PRIMARY KEY,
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
                            id SERIAL PRIMARY KEY,
                            user_id INTEGER NULL,
                            created_at VARCHAR(40) NOT NULL,
                            mode VARCHAR(32) NOT NULL,
                            filename VARCHAR(255),
                            overall_label VARCHAR(32),
                            overall_confidence DOUBLE PRECISION,
                            skin_label VARCHAR(32),
                            skin_confidence DOUBLE PRECISION,
                            eye_label VARCHAR(32),
                            eye_confidence DOUBLE PRECISION,
                            length_cm DOUBLE PRECISION,
                            width_cm DOUBLE PRECISION,
                            est_weight_g INTEGER,
                            size_category VARCHAR(32),
                            aruco_detected INTEGER DEFAULT 0,
                            aruco_id INTEGER,
                            segmentation_mode VARCHAR(64),
                            processing_ms INTEGER DEFAULT 0
                        )
                        """
                    )
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS settings (
                            "key" VARCHAR(64) PRIMARY KEY,
                            "value" VARCHAR(255) NOT NULL
                        )
                        """
                    )
                    now_iso = self._now_iso()
                    cur.execute(
                        "INSERT INTO users (username, password_hash, role, full_name, email, auth_provider, created_at) "
                        "VALUES (%s, %s, %s, %s, %s, 'local', %s) ON CONFLICT (username) DO NOTHING",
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
                            'INSERT INTO settings ("key", "value") VALUES (%s, %s) ON CONFLICT ("key") DO NOTHING',
                            (k, v),
                        )
                    cur.execute(
                        'UPDATE settings SET "value" = \'hybrid_v2\' '
                        'WHERE "key" = \'default_skin_engine\' AND "value" IN (\'finetune\', \'hybrid\')'
                    )
                pgconn.commit()
                self.active_backend = "postgres_supabase"
                return
            finally:
                pgconn.close()

        mconn = self._try_mysql(with_db=False)
        if mconn is not None:
            try:
                with mconn.cursor() as cur:
                    cur.execute(
                        f"CREATE DATABASE IF NOT EXISTS `{self.config.mysql_database}` "
                        "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                    )
                mconn.commit()
            finally:
                mconn.close()

            mconn2 = self._try_mysql(with_db=True)
            if mconn2 is not None:
                try:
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
                        now_iso = self._now_iso()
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
                            "UPDATE settings SET `value` = 'hybrid_v2' "
                            "WHERE `key` = 'default_skin_engine' AND `value` IN ('finetune', 'hybrid')"
                        )
                    mconn2.commit()
                    self.active_backend = "mysql_laragon"
                    return
                finally:
                    mconn2.close()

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
            conn.execute("CREATE TABLE IF NOT EXISTS settings (`key` TEXT PRIMARY KEY, `value` TEXT NOT NULL)")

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

            now_iso = self._now_iso()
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
                conn.execute("INSERT OR IGNORE INTO settings (`key`, `value`) VALUES (?, ?)", (k, v))
            conn.execute(
                "UPDATE settings SET `value` = 'hybrid_v2' "
                "WHERE `key` = 'default_skin_engine' AND `value` IN ('finetune', 'hybrid')"
            )
            conn.commit()

    # ── User & Auth Queries ──────────────────────────────────────────────────

    def authenticate_user(self, identifier: str, password: str) -> dict[str, Any] | None:
        ident = identifier.strip().lower()
        row = self._fetchone(
            "SELECT id, username, password_hash, role, full_name, email, avatar_url, auth_provider "
            "FROM users WHERE LOWER(username) = ? OR LOWER(email) = ? LIMIT 1",
            (ident, ident),
        )
        if not row:
            return None

        valid, needs_rehash = PasswordHasher.verify(password, str(row.get("password_hash") or ""))
        if not valid:
            return None

        if needs_rehash:
            self._execute("UPDATE users SET password_hash = ? WHERE id = ?", (PasswordHasher.hash(password), int(row["id"])))

        row.pop("password_hash", None)
        return row

    def register_user(self, username: str, password: str, full_name: str, email: str | None = None) -> dict[str, Any] | None:
        clean_user = username.strip().lower()
        try:
            uid = self._execute(
                "INSERT INTO users (username, password_hash, role, full_name, email, auth_provider, created_at) "
                "VALUES (?, ?, 'user', ?, ?, 'local', ?)",
                (clean_user, self.hash_password(password), full_name.strip(), email, self._now_iso()),
            )
            return self.get_user_by_id(uid)
        except INTEGRITY_ERRORS:
            return None

    def upsert_google_user(self, google_id: str, email: str, full_name: str, avatar_url: str | None = None) -> dict[str, Any] | None:
        uname = email.split("@")[0].lower() + "_" + google_id[-4:]
        pw_hash = self.hash_password(f"google_oauth_{google_id}")
        existing = self._fetchone("SELECT id FROM users WHERE google_id = ? OR LOWER(email) = ? LIMIT 1", (google_id, email.lower()))
        if existing:
            uid = int(existing["id"])
            self._execute(
                "UPDATE users SET full_name = ?, avatar_url = ?, google_id = ?, auth_provider = 'google' WHERE id = ?",
                (full_name, avatar_url, google_id, uid),
            )
        else:
            uid = self._execute(
                "INSERT INTO users (username, password_hash, role, full_name, email, google_id, avatar_url, auth_provider, created_at) "
                "VALUES (?, ?, 'user', ?, ?, ?, ?, 'google', ?)",
                (uname, pw_hash, full_name, email.lower(), google_id, avatar_url, self._now_iso()),
            )
        return self.get_user_by_id(uid)

    def get_user_by_id(self, user_id: int) -> dict[str, Any] | None:
        return self._fetchone(
            "SELECT id, username, role, full_name, email, avatar_url, auth_provider, created_at "
            "FROM users WHERE id = ?",
            (user_id,),
        )

    def get_user_by_identifier(self, identifier: str) -> dict[str, Any] | None:
        ident = identifier.strip().lower()
        return self._fetchone(
            "SELECT id, username, role, full_name, email, avatar_url, auth_provider, created_at "
            "FROM users WHERE LOWER(username) = ? OR LOWER(email) = ? LIMIT 1",
            (ident, ident),
        )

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

        if avatar_url is not None:
            self._execute(
                "UPDATE users SET full_name = ?, email = COALESCE(?, email), avatar_url = ? WHERE id = ?",
                (clean_name, clean_email, avatar_url, user_id),
            )
        else:
            self._execute(
                "UPDATE users SET full_name = ?, email = COALESCE(?, email) WHERE id = ?",
                (clean_name, clean_email, user_id),
            )
        return self.get_user_by_id(user_id)

    def get_all_users(self, limit: int = 100) -> list[dict[str, Any]]:
        lim = max(1, min(500, limit))
        return self._fetchall(
            """
            SELECT u.id, u.username, u.role, u.full_name, u.email, u.auth_provider, u.created_at,
                   COUNT(i.id) AS total_scans
            FROM users u
            LEFT JOIN inspections i ON i.user_id = u.id
            GROUP BY u.id, u.username, u.role, u.full_name, u.email, u.auth_provider, u.created_at
            ORDER BY u.id ASC
            LIMIT ?
            """,
            (lim,),
        )

    def create_admin_user(self, email: str, password: str, full_name: str) -> dict[str, Any] | None:
        clean_email = email.strip().lower()
        try:
            uid = self._execute(
                "INSERT INTO users (username, password_hash, role, full_name, email, auth_provider, created_at) "
                "VALUES (?, ?, 'admin', ?, ?, 'local', ?)",
                (clean_email, self.hash_password(password), full_name.strip() or clean_email, clean_email, self._now_iso()),
            )
            return self.get_user_by_id(uid)
        except INTEGRITY_ERRORS:
            return None

    def update_user_role(self, user_id: int, role: str) -> dict[str, Any] | None:
        if role not in ("admin", "user"):
            return None
        target = self.get_user_by_id(user_id)
        if not target or target.get("role") == "super_admin":
            return None
        self._execute("UPDATE users SET role = ? WHERE id = ? AND role != 'super_admin'", (role, user_id))
        return self.get_user_by_id(user_id)

    # ── Settings Queries ─────────────────────────────────────────────────────

    def get_settings(self) -> dict[str, Any]:
        cfg = dict(self.DEFAULT_SETTINGS)
        for row in self._fetchall("SELECT `key`, `value` FROM settings"):
            cfg[str(row["key"])] = str(row["value"])
        return {
            "skin_weight": float(cfg.get("skin_weight", 0.60)),
            "aruco_size_cm": float(cfg.get("aruco_size_cm", 5.0)),
            "aruco_dict": str(cfg.get("aruco_dict", "DICT_4X4_50")),
            "default_skin_engine": str(cfg.get("default_skin_engine", "hybrid_v2")),
            "default_eye_engine": str(cfg.get("default_eye_engine", "ensemble")),
        }

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        allowed = {k: str(v) for k, v in updates.items() if k in self.DEFAULT_SETTINGS and v is not None}
        if not allowed:
            return self.get_settings()

        if self.active_backend == "mysql_laragon":
            for k, v in allowed.items():
                self._execute(
                    "INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value` = VALUES(`value`)",
                    (k, v),
                )
        else:
            for k, v in allowed.items():
                self._execute(
                    "INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON CONFLICT(`key`) DO UPDATE SET `value` = excluded.`value`",
                    (k, v),
                )
        return self.get_settings()

    # ── Inspection & Analytics Queries ───────────────────────────────────────

    def log_inspection(self, payload: dict[str, Any], user_id: int | None = None) -> int:
        overall = payload.get("overall") or {}
        skin = payload.get("skin") or {}
        eye = payload.get("eye") or {}
        size = payload.get("size") or {}
        seg_mode = skin.get("segmentation_mode") or eye.get("crop_mode") or size.get("calibration_mode")

        vals = (
            user_id,
            self._now_iso(),
            payload.get("mode", "all"),
            payload.get("filename"),
            overall.get("label"),
            overall.get("confidence"),
            skin.get("label"),
            skin.get("confidence"),
            eye.get("label"),
            eye.get("confidence"),
            size.get("length_cm"),
            size.get("width_cm"),
            size.get("est_weight_g"),
            size.get("category"),
            1 if size.get("aruco_detected") else 0,
            size.get("aruco_id"),
            seg_mode,
            int(payload.get("total_processing_ms") or 0),
        )
        return self._execute(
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

    def get_history(
        self,
        limit: int = 50,
        status: str | None = None,
        mode: str | None = None,
        user_id: int | None = None,
    ) -> list[dict[str, Any]]:
        lim = max(1, min(500, limit))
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
        return self._fetchall(query, params)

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
