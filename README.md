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

Aplikasi web berbasis FastAPI + PyTorch + OpenCV untuk:
- Analisis kesegaran ikan gabungan (Patch Kulit `Hybrid SVM + DenseNet121` & Mata `Ensemble CNN`)
- Estimasi ukuran ikan (ArUco & kontur otomatis)
- Manajemen pengguna, riwayat inspeksi, dan Dashboard Admin / Super Admin
