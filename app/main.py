"""FastAPI application entry point.

Run with::

    uv run uvicorn app.main:app --host 127.0.0.1 --port 8000

The same process serves:
* ``/api/*``      REST helpers
* ``/ws``         streaming chat/audio WebSocket
* ``/models/*``   user-supplied VRM files
* ``/``           the built Vite frontend (when ``web/dist`` exists)
"""

from __future__ import annotations

import logging
import mimetypes
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.api import rest, ws
from app.config import Settings, load_settings
from app.services import SessionManager
from app.storage.db import Database

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

# GLTFLoader fetches the file as an ArrayBuffer; this MIME type also makes
# browser devtools/network panels show the correct type.
mimetypes.add_type("model/gltf-binary", ".vrm")
mimetypes.add_type("model/gltf-binary", ".glb")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings(os.environ.get("COMPANION_CONFIG", "config/config.yaml"))
    settings.ensure_dirs()
    db = Database(settings.db_path)
    manager = SessionManager(settings, db)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info(
            "AI Companion ready | provider=%s model=%s characters=%s tts=%s",
            settings.active_provider_name,
            settings.provider.model,
            list(manager.cards),
            settings.voice.tts,
        )
        yield
        await manager.close()

    app = FastAPI(
        title="AI Companion",
        version="0.1.0",
        description="Lightweight VRM AI companion with ST-style cards, lorebook and memory.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.manager = manager
    app.state.db = db

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            f"http://{settings.app.host}:{settings.app.port}",
            f"http://localhost:{settings.app.port}",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(rest.router)
    app.include_router(ws.router)

    if settings.models_dir.is_dir():
        app.mount(
            "/models",
            StaticFiles(directory=str(settings.models_dir)),
            name="models",
        )

    if settings.web_dist.is_dir():
        app.mount(
            "/",
            StaticFiles(directory=str(settings.web_dist), html=True),
            name="web",
        )
    else:
        @app.get("/", response_class=HTMLResponse)
        async def missing_web() -> str:
            return (
                "<html><body style='font-family:system-ui;background:#111;color:#eee;padding:40px'>"
                "<h1>AI Companion</h1>"
                "<p>前端尚未构建。请运行：</p>"
                "<pre>cd web && npm install && npm run build</pre>"
                "<p>或开发模式：<code>cd web && npm run dev</code>（端口 5173）。</p>"
                "<p>API 文档：<a style='color:#8cf' href='/docs'>/docs</a></p>"
                "</body></html>"
            )

    return app


app = create_app()
