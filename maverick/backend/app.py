"""
Maverick Backend — Main FastAPI Application
==========================================
Entry point for all backend services:
- Chat / LLM endpoint
- Command parsing & routing
- ADS-B radar proxy
- Image generation
- Web search
- Clipping tool API
- YouTube upload OAuth
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from routers import chat, radar, images, search, clipping, youtube_upload

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("maverick")

# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------

def create_app() -> FastAPI:
    app = FastAPI(
        title="Maverick AI",
        description="CIA-style AI assistant with radar, image gen, clipping & more.",
        version="1.0.0",
    )

    # Allow the frontend (any origin in dev; restrict in production)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register all feature routers
    app.include_router(chat.router,           prefix="/api/chat",     tags=["chat"])
    app.include_router(radar.router,          prefix="/api/radar",    tags=["radar"])
    app.include_router(images.router,         prefix="/api/images",   tags=["images"])
    app.include_router(search.router,         prefix="/api/search",   tags=["search"])
    app.include_router(clipping.router,       prefix="/api/clipping", tags=["clipping"])
    app.include_router(youtube_upload.router, prefix="/api/youtube",  tags=["youtube"])

    # Serve the built frontend from /frontend/dist
    frontend_dist = Path(__file__).parent.parent / "frontend" / "dist"
    if frontend_dist.exists():
        app.mount("/assets", StaticFiles(directory=str(frontend_dist / "assets")), name="assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            return FileResponse(str(frontend_dist / "index.html"))

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("app:app", host="0.0.0.0", port=port, reload=True)
