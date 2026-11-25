"""FastAPI application entry point."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.router import api_router
from app.config import get_settings
from app.db import SessionLocal, engine
from app.models import Base
from app.services.bootstrap import bootstrap
from app.worker import InlineWorker

logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.auto_create_db:
        Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        state = bootstrap(db, settings)
    app.state.bootstrap = state
    logger.info("Bootstrap state: %s", state)

    if settings.is_network_exposed:
        logger.warning(
            "Listening on %s:%s: every device on this network can open the app. "
            "Profiles are a local convenience, not authentication. Use HOST=127.0.0.1 "
            "(CAMBRIDGE_HOST) to keep it on this machine only.",
            settings.host,
            settings.port,
        )

    # Local transcription queue. The model is heavy and CPU-bound, so the
    # thread only starts when the inline worker is enabled; otherwise run
    # `python -m app.worker` separately.
    worker: InlineWorker | None = None
    if settings.transcription_active:
        worker = InlineWorker()
        worker.start()
        app.state.transcription_worker = worker

    try:
        yield
    finally:
        if worker is not None:
            worker.stop()


app = FastAPI(
    title=settings.app_name,
    version=__version__,
    description="Adaptive Cambridge English exam preparation API.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    # Private LAN ranges, so a phone or tablet can use the app by IP.
    allow_origin_regex=settings.cors_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api")


@app.get("/")
def root() -> dict[str, str]:
    return {
        "name": settings.app_name,
        "version": __version__,
        "docs": "/docs",
        "health": "/api/health",
    }
