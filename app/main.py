"""
FastAPI entrypoint ramping untuk AquaLens AI (Clean Architecture).
Mengatur lifecycle model AI, middleware keamanan, exception handler global,
serta registrasi modular routers (`auth`, `admin`, `inspection`, `pages`).
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import CONFIG
from app.core.logging_config import setup_logging
from app.database.repository import db
from app.eye_pipeline import EyeFreshnessPredictor
from app.pipeline import FishFreshnessPredictor
from app.routers import admin as admin_router
from app.routers import auth as auth_router
from app.routers import inspection as inspection_router
from app.routers import pages as pages_router
from app.services.gatekeeper import FishGatekeeper
from app.services.inspection_service import InspectionOrchestrator
from app.services.size_service import FishSizeEstimator

logger = setup_logging(CONFIG.logs_dir)


@asynccontextmanager
async def lifespan(app: FastAPI):
    CONFIG.avatar_dir.mkdir(parents=True, exist_ok=True)
    db.init_db()
    logger.info("Database aktif: %s", db.active_backend)
    logger.info("Memuat model AquaLens AI (Kulit Hybrid v2 + Mata v3 + Gatekeeper)...")

    skin_pred = FishFreshnessPredictor(
        CONFIG.skin_hybrid_v1_path,
        CONFIG.skin_finetune_dir,
        hybrid_v2_dir=CONFIG.skin_hybrid_v2_dir,
    )
    eye_pred = EyeFreshnessPredictor(CONFIG.eye_models_dir)
    size_est = FishSizeEstimator()
    gatekeeper = FishGatekeeper()
    orchestrator = InspectionOrchestrator(skin_pred, eye_pred, size_est, db, gatekeeper=gatekeeper)
    app.state.orchestrator = orchestrator

    logger.info(
        "Model siap di %s | Skin default: %s | Eye v3: %s | Eye Gate: %s",
        skin_pred.device,
        skin_pred.default_engine,
        list(eye_pred.models_map.keys()),
        eye_pred.gate_ready,
    )
    yield
    db.close()


app = FastAPI(title="AquaLens AI — Inspeksi Kesegaran & Ukuran Ikan", lifespan=lifespan)
app.state.orchestrator = None

app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(CONFIG.allowed_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    if os.environ.get("SPACE_ID"):
        response.headers.setdefault(
            "Content-Security-Policy",
            "frame-ancestors 'self' https://huggingface.co https://*.hf.space",
        )
    else:
        response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
    if CONFIG.is_production:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error pada %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "Terjadi kesalahan internal pada server. Silakan coba lagi."},
    )


app.include_router(inspection_router.router)
app.include_router(auth_router.router)
app.include_router(admin_router.router)
app.include_router(pages_router.router)

CONFIG.avatar_dir.mkdir(parents=True, exist_ok=True)
app.mount("/uploads/avatars", StaticFiles(directory=CONFIG.avatar_dir), name="avatars")
app.mount("/static", StaticFiles(directory=CONFIG.static_dir), name="static")
