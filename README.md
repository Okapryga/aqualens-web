---
title: AquaLens AI
emoji: 🐟
colorFrom: blue
colorTo: green
sdk: gradio
sdk_version: 5.12.0
app_file: run_hf.py
pinned: false
---

# AquaLens AI — Inspeksi Kesegaran & Ukuran Ikan

Aplikasi web berbasis **FastAPI + PyTorch + OpenCV + YOLOv8-Seg** dengan arsitektur Clean Architecture (OOP) untuk:
- Analisis kesegaran ikan gabungan (Patch Kulit `Hybrid v2 SVM/RF + DenseNet121` & Mata `Ensemble CNN v3 + Gatekeeper`)
- Estimasi ukuran ikan (YOLOv8s-Seg + kalibrasi ArUco / kontur nampan otomatis)
- Manajemen pengguna, riwayat inspeksi, dan Dashboard Admin / Super Admin

---

## Panduan Menjalankan Lokal (Quick Start)

1. **Clone repository**
   ```powershell
   git clone https://github.com/Okapryga/aqualens-web.git
   cd aqualens-web
   ```
2. **Buat virtual environment & install dependensi**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\pip install -r requirements.txt
   ```
3. **Konfigurasi file `.env`**
   - Salin `.env.example` menjadi `.env`.
   - Untuk memakai database **Supabase** bareng tim, isi `AQUALENS_DATABASE_URL` menggunakan URI **Session Pooler** (IPv4) dari dashboard Supabase.
   - Jika `AQUALENS_DATABASE_URL` dikosongkan, aplikasi otomatis mencoba **MySQL Laragon**, lalu fallback ke **SQLite lokal** (`data/aqualens.db`).
4. **Jalankan aplikasi**
   - Mode browser: klik dua kali `run.bat` (buka `http://127.0.0.1:8000`)
   - Mode jendela desktop: klik dua kali `run_app.bat`

---

## Menjalankan Unit Test

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

---

## Catatan Penting (Tim & Keamanan)

- **Jangan pernah commit file `.env`**: File `.env` sudah masuk di `.gitignore`. Bagikan kredensial `AQUALENS_DATABASE_URL` hanya lewat chat pribadi antar anggota tim.
- **Ganti password Super Admin bawaan**: Saat inisialisasi pertama tanpa `AQUALENS_DEFAULT_SUPERADMIN_PASSWORD`, akun `superadmin@gmail.com` memakai password default `admin123`. Segera ubah sebelum deployment publik.
- **Database Supabase**: Koneksi menggunakan `ThreadedConnectionPool` (`psycopg2-binary`) dengan SSL aktif, dan tabel `users`, `inspections`, `settings` dilindungi *Row Level Security (RLS)*.
- **Alur Git Tim**: Biasakan jalankan `git pull` sebelum mulai mengedit, dan `git add .` → `git commit -m "pesan"` → `git push` setelah selesai.
