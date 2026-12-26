"""
Rangkaian pengujian otomatis (Core-Dev Quality & Security Suite) untuk AquaLens AI.
Mencakup:
1. Core Security: PasswordHasher (scrypt + legacy SHA-256), RateLimiter, ImageValidator
2. Auth & Database: registrasi, login, duplikat email, live role revocation, OAuth state, JOIN log inspeksi
3. Router RBAC & Cookie Hygiene: Admin vs Super Admin, blokir self-demotion, hapus cookie admin saat login user
4. Eye Pipeline v3: pemuatan 3 arsitektur v3 + penolakan MobileNetV2 gatekeeper pada citra bukan mata ikan
"""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException, Response
from PIL import Image

from app.config import AppConfig, CONFIG
from app.core.security import ImageValidator, PasswordHasher, RateLimiter
from app.database.repository import DatabaseManager
from app.eye_pipeline import EyeFreshnessPredictor
from app.routers import admin as admin_router
from app.routers.common import set_auth_cookies
from app.schemas import AdminSettingsPayload, CreateAdminPayload, RoleUpdatePayload
from app.services.auth_service import AuthService


def _make_sample_png(width: int = 800, height: int = 600) -> bytes:
    img = Image.new("RGB", (width, height), color=(20, 120, 180))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class TestSecurityCore(unittest.TestCase):
    def test_scrypt_hash_and_verify(self):
        h1 = PasswordHasher.hash("rahasia123!")
        h2 = PasswordHasher.hash("rahasia123!")
        self.assertTrue(h1.startswith("scrypt$"))
        self.assertNotEqual(h1, h2, "Salt harus unik untuk setiap password.")
        ok, needs_rehash = PasswordHasher.verify("rahasia123!", h1)
        self.assertTrue(ok)
        self.assertFalse(needs_rehash)
        ok_bad, _ = PasswordHasher.verify("salah", h1)
        self.assertFalse(ok_bad)

    def test_legacy_sha256_compat_and_rehash_flag(self):
        legacy = PasswordHasher._legacy_hash("admin123")
        ok, needs_rehash = PasswordHasher.verify("admin123", legacy)
        self.assertTrue(ok)
        self.assertTrue(needs_rehash)

    def test_rate_limiter(self):
        rl = RateLimiter()
        self.assertTrue(rl.allow("ip1", max_requests=2, window_seconds=60))
        self.assertTrue(rl.allow("ip1", max_requests=2, window_seconds=60))
        self.assertFalse(rl.allow("ip1", max_requests=2, window_seconds=60))
        self.assertTrue(rl.allow("ip2", max_requests=2, window_seconds=60))

    def test_image_validator_rejects_non_image_and_sanitizes_avatar(self):
        with self.assertRaises(ValueError):
            ImageValidator.validate_image_bytes(b"<script>alert(1)</script>", max_bytes=1024 * 1024)
        with self.assertRaises(ValueError):
            ImageValidator.validate_image_bytes(b"", max_bytes=1024 * 1024)

        png_bytes = _make_sample_png(900, 700)
        fmt = ImageValidator.validate_image_bytes(png_bytes, max_bytes=5 * 1024 * 1024)
        self.assertEqual(fmt, "PNG")

        clean_jpg = ImageValidator.sanitize_avatar(png_bytes)
        with Image.open(io.BytesIO(clean_jpg)) as im:
            self.assertEqual(im.format, "JPEG")
            self.assertLessEqual(max(im.size), 512)


class TestAuthAndDatabase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp_path = Path(self.tmp.name)
        self.cfg = AppConfig(
            data_dir=tmp_path,
            sqlite_path=tmp_path / "test_aqualens.db",
            database_url="",
            mysql_host="127.0.0.1",
            mysql_port=1,  # paksa fallback ke SQLite terisolasi
            session_secret=b"test_secret_key_for_unit_tests_32bytes!",
        )
        self.db = DatabaseManager(self.cfg)
        self.db.init_db()
        self.auth = AuthService(self.cfg)

    def tearDown(self):
        self.tmp.cleanup()

    def test_register_login_and_duplicate_email_check(self):
        u1 = self.db.register_user("andi@gmail.com", "PasswordKuat123", "Andi Pratama", email="andi@gmail.com")
        u2 = self.db.register_user("budi@gmail.com", "PasswordKuat456", "Budi Santoso", email="budi@gmail.com")
        self.assertIsNotNone(u1)
        self.assertIsNotNone(u2)

        authed = self.db.authenticate_user("andi@gmail.com", "PasswordKuat123")
        self.assertIsNotNone(authed)
        self.assertEqual(authed["role"], "user")
        self.assertNotIn("password_hash", authed)

        with self.assertRaises(ValueError):
            self.db.update_user_profile(int(u2["id"]), "Budi", email="andi@gmail.com")

    def test_admin_cookie_live_role_revocation(self):
        admin = self.db.create_admin_user("staff@gmail.com", "AdminKuat123", "Staff Admin")
        self.assertIsNotNone(admin)

        token = self.auth.sign_admin_cookie(admin["username"], "admin")
        sess_before = self.auth.verify_admin_session(token, self.db)
        self.assertIsNotNone(sess_before)
        self.assertEqual(sess_before["role"], "admin")

        self.db.update_user_role(int(admin["id"]), "user")
        sess_after = self.auth.verify_admin_session(token, self.db)
        self.assertIsNone(sess_after)

    def test_oauth_state_verification(self):
        state = self.auth.generate_oauth_state()
        self.assertTrue(self.auth.verify_oauth_state(state, state))
        self.assertFalse(self.auth.verify_oauth_state(state, "tampered"))
        self.assertFalse(self.auth.verify_oauth_state(None, state))

    def test_history_joins_user_identity(self):
        user = self.db.register_user("nelayan@gmail.com", "PasswordKuat123", "Pak Nelayan", email="nelayan@gmail.com")
        self.db.log_inspection(
            {"mode": "freshness", "filename": "ikan_tongkol.jpg", "overall": {"label": "segar", "confidence": 92.5}, "total_processing_ms": 420},
            user_id=int(user["id"]),
        )
        self.db.log_inspection(
            {"mode": "freshness", "filename": "tamu_scan.jpg", "overall": {"label": "busuk", "confidence": 81.0}, "total_processing_ms": 390},
            user_id=None,
        )
        rows = self.db.get_history(limit=10)
        self.assertEqual(len(rows), 2)
        self.assertIsNone(rows[0]["user_id"])
        self.assertIsNone(rows[0]["user_email"])
        self.assertEqual(rows[1]["user_email"], "nelayan@gmail.com")
        self.assertEqual(rows[1]["user_full_name"], "Pak Nelayan")
        self.assertEqual(rows[1]["filename"], "ikan_tongkol.jpg")

    def test_router_rbac_admin_vs_superadmin_and_self_demotion(self):
        sa = self.db.get_user_by_identifier("superadmin@gmail.com")
        admin = self.db.create_admin_user("admin1@gmail.com", "AdminKuat123", "Admin 1")
        user = self.db.register_user("user1@gmail.com", "UserKuat123", "User 1", email="user1@gmail.com")
        self.assertIsNotNone(sa)
        self.assertIsNotNone(admin)
        self.assertIsNotNone(user)

        tok_sa = self.auth.sign_admin_cookie(sa["username"], "super_admin")
        tok_ad = self.auth.sign_admin_cookie(admin["username"], "admin")

        with patch.object(admin_router, "db", self.db), patch.object(admin_router, "auth_service", self.auth):
            # Admin boleh ubah pengaturan model
            res_set = admin_router.api_admin_update_settings(
                AdminSettingsPayload(default_eye_engine="efficientnet_b0"), aqualens_admin=tok_ad
            )
            self.assertEqual(res_set["settings"]["default_eye_engine"], "efficientnet_b0")

            # Admin TIDAK boleh menambah admin baru (403)
            with self.assertRaises(HTTPException) as ctx1:
                admin_router.api_admin_create_user(
                    CreateAdminPayload(email="admin2@gmail.com", full_name="Admin 2", password="Password123"),
                    aqualens_admin=tok_ad,
                )
            self.assertEqual(ctx1.exception.status_code, 403)

            # Admin TIDAK boleh mengubah role (403)
            with self.assertRaises(HTTPException) as ctx2:
                admin_router.api_admin_update_role(
                    int(user["id"]), RoleUpdatePayload(role="admin"), aqualens_admin=tok_ad
                )
            self.assertEqual(ctx2.exception.status_code, 403)

            # Super Admin TIDAK boleh mengubah role akunnya sendiri (400)
            with self.assertRaises(HTTPException) as ctx3:
                admin_router.api_admin_update_role(
                    int(sa["id"]), RoleUpdatePayload(role="user"), aqualens_admin=tok_sa
                )
            self.assertEqual(ctx3.exception.status_code, 400)

    def test_set_auth_cookies_clears_admin_cookie_for_regular_user(self):
        resp = Response()
        set_auth_cookies(resp, {"id": 9, "username": "user1@gmail.com", "role": "user"})
        set_cookies = [v.decode("latin1") for k, v in resp.raw_headers if k.lower() == b"set-cookie"]
        self.assertTrue(any("aqualens_user=" in c for c in set_cookies))
        self.assertTrue(any("aqualens_admin=" in c and "Max-Age=0" in c for c in set_cookies))

    def test_sql_adapter_conversion_for_all_backends(self):
        sample_sql = "SELECT `key`, `value` FROM settings WHERE `key` = ?"

        self.db.active_backend = "sqlite"
        self.assertEqual(self.db._adapt_sql(sample_sql), sample_sql)

        self.db.active_backend = "mysql_laragon"
        self.assertEqual(self.db._adapt_sql(sample_sql), "SELECT `key`, `value` FROM settings WHERE `key` = %s")

        self.db.active_backend = "postgres_supabase"
        self.assertEqual(self.db._adapt_sql(sample_sql), 'SELECT "key", "value" FROM settings WHERE "key" = %s')

        self.db.active_backend = "sqlite"


class TestEyeV3Pipeline(unittest.TestCase):
    def test_eye_v3_models_and_strict_gatekeeper(self):
        pred = EyeFreshnessPredictor(CONFIG.eye_models_dir)
        self.assertEqual(sorted(pred.models_map.keys()), ["efficientnet_b0", "mobilenet_v2", "resnet50"])
        self.assertTrue(pred.gate_ready)

        blank_jpg = io.BytesIO()
        Image.new("RGB", (300, 300), (220, 220, 220)).save(blank_jpg, format="JPEG")
        with self.assertRaises(ValueError):
            pred.predict(blank_jpg.getvalue(), strict_gate=True)

    def test_eye_gradcam_and_square_1x1_crop(self):
        pred = EyeFreshnessPredictor(CONFIG.eye_models_dir)
        buf = io.BytesIO()
        Image.new("RGB", (400, 200), (90, 110, 130)).save(buf, format="JPEG")

        # Uji ROI tidak persegi (20% x 40%) -> backend wajib mengunci rasio 1:1
        out = pred.predict(buf.getvalue(), roi_pct=(30.0, 20.0, 20.0, 40.0), engine="ensemble", strict_gate=False)
        self.assertEqual(out["crop_mode"], "manual_roi_1x1")
        box = out["eye_box"]
        px_w = round(box["w_pct"] / 100.0 * 400)
        px_h = round(box["h_pct"] / 100.0 * 200)
        self.assertAlmostEqual(px_w, px_h, delta=2)

        # Uji Grad-CAM real-time untuk seluruh 3 arsitektur
        self.assertTrue(out["gradcam_image"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(len(out["per_model"]), 3)
        for m in out["per_model"]:
            self.assertTrue(m["gradcam_image"].startswith("data:image/jpeg;base64,"))


if __name__ == "__main__":
    unittest.main()
