"""
Pengujian otomatis UI/UX dari sisi pengguna (test-automator) untuk AquaLens AI.
Memverifikasi:
1. Urutan seksi Landing Page (Hero -> Cara Kerja -> Fitur -> Panduan Foto)
2. Perilaku Auth-Aware (tombol Masuk/Daftar disembunyikan saat login, Dashboard Admin khusus admin, auto-redirect /login)
3. 3 Mode Deteksi Kesegaran (Gabungan, Khusus Kulit, Khusus Mata) + tombol Arahkan Area Kulit & Arahkan Bulatan Mata
4. Navigasi mobile & integritas aset gambar statis di seluruh halaman HTML
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


class TestUserExperienceFlows(unittest.TestCase):
    def test_landing_page_section_order_and_auth_aware_ctas(self):
        html = (STATIC_DIR / "landing.html").read_text(encoding="utf-8")
        idx_hero = html.find('id="hero"')
        idx_steps = html.find('id="cara-kerja"')
        idx_feat = html.find('id="fitur"')
        idx_guide = html.find('id="panduan-foto"')

        self.assertGreater(idx_hero, -1)
        self.assertLess(idx_hero, idx_steps, "Cara Kerja harus setelah Hero.")
        self.assertLess(idx_steps, idx_feat, "Tiga Kemampuan Utama harus setelah Cara Kerja.")
        self.assertLess(idx_feat, idx_guide, "Panduan Foto harus sebelum footer sebagai persiapan deteksi.")

        # Auth-aware attributes
        self.assertIn('href="/login" data-auth-guest-only', html)
        self.assertIn('href="/history" data-auth-user-only', html)
        self.assertIn('href="/admin" data-auth-admin-only', html)
        self.assertIn('aria-label="Navigasi Mobile"', html)

    def test_nav_auth_handles_guest_user_and_admin_visibility(self):
        js = (STATIC_DIR / "js" / "nav-auth.js").read_text(encoding="utf-8")
        self.assertIn("[data-auth-guest-only]", js)
        self.assertIn("[data-auth-user-only]", js)
        self.assertIn("[data-auth-admin-only]", js)

    def test_login_page_redirects_already_authenticated_user(self):
        html = (STATIC_DIR / "login.html").read_text(encoding="utf-8")
        self.assertIn("redirectIfLoggedIn", html)
        self.assertIn("/api/auth/me", html)

    def test_app_page_exposes_three_modes_and_eye_skin_controls(self):
        html = (STATIC_DIR / "app.html").read_text(encoding="utf-8")
        self.assertIn('data-fresh-mode="freshness"', html)
        self.assertIn('data-fresh-mode="skin"', html)
        self.assertIn('data-fresh-mode="eye"', html)
        self.assertIn('id="btnToggleRoi"', html)
        self.assertIn("Arahkan Area Kulit", html)
        self.assertIn('id="btnPlaceEye"', html)
        self.assertIn("Arahkan Bulatan Mata", html)
        self.assertIn('id="eyeBbox"', html)
        self.assertIn('aria-label="Navigasi Mobile"', html)

        js = (STATIC_DIR / "js" / "user-app.js").read_text(encoding="utf-8")
        self.assertIn("syncModeControls", js)
        self.assertIn("btnPlaceEye", js)

    def test_all_html_pages_load_utils_and_valid_static_assets(self):
        for html_file in sorted(STATIC_DIR.glob("*.html")):
            content = html_file.read_text(encoding="utf-8")
            self.assertIn("/static/js/utils.js", content, f"{html_file.name} wajib memuat utils.js")
            for match in re.findall(r'src="(/static/[^"?]+)', content):
                rel = match.removeprefix("/static/")
                asset_path = STATIC_DIR / rel
                self.assertTrue(asset_path.is_file(), f"Aset hilang di {html_file.name}: {match}")

    def test_pwa_stepper_low_confidence_and_card_export_present(self):
        self.assertTrue((STATIC_DIR / "sw.js").is_file(), "Service Worker sw.js wajib tersedia.")
        nav_js = (STATIC_DIR / "js" / "nav-auth.js").read_text(encoding="utf-8")
        self.assertIn("serviceWorker", nav_js)
        self.assertIn("mobileNavToggleBtn", nav_js)

        utils_js = (STATIC_DIR / "js" / "utils.js").read_text(encoding="utf-8")
        self.assertIn("startStepper", utils_js)
        self.assertIn("downloadResultCard", utils_js)

        app_html = (STATIC_DIR / "app.html").read_text(encoding="utf-8")
        self.assertIn('id="lowConfidenceAlert"', app_html)
        self.assertIn('id="btnDownloadCard"', app_html)
        self.assertIn('id="loadingStep1"', app_html)

        size_html = (STATIC_DIR / "size.html").read_text(encoding="utf-8")
        self.assertIn('id="btnDownloadSizeCard"', size_html)
        self.assertIn('id="sizeStep1"', size_html)
        self.assertNotIn("estimasi bobot", size_html.lower())


if __name__ == "__main__":
    unittest.main()
