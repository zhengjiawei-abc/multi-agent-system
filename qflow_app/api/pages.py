from __future__ import annotations

from typing import Any, Dict

from fastapi import FastAPI
from fastapi.responses import FileResponse


def register(app: FastAPI, *, ROOT, WEB_ROOT, no_cache_file) -> None:
    @app.get("/")
    async def index() -> FileResponse:
        return no_cache_file(WEB_ROOT / "index.html")

    @app.get("/war-room")
    async def war_room() -> FileResponse:
        return no_cache_file(WEB_ROOT / "index.html")

    @app.get("/platform")
    async def platform() -> FileResponse:
        return no_cache_file(WEB_ROOT / "index.html")

    @app.get("/open-source")
    async def open_source() -> FileResponse:
        return no_cache_file(WEB_ROOT / "index.html")

    @app.get("/admin")
    async def admin() -> FileResponse:
        return no_cache_file(WEB_ROOT / "index.html")

    @app.get("/admin/{subpage}")
    async def admin_subpage(subpage: str) -> FileResponse:
        return no_cache_file(WEB_ROOT / "index.html")

    @app.get("/login")
    async def login_page() -> FileResponse:
        return no_cache_file(WEB_ROOT / "index.html")

    @app.get("/register")
    async def register_page() -> FileResponse:
        return no_cache_file(WEB_ROOT / "index.html")

    @app.get("/forgot-password")
    async def forgot_password_page() -> FileResponse:
        return no_cache_file(WEB_ROOT / "index.html")

    @app.get("/profile")
    async def profile_page() -> FileResponse:
        return no_cache_file(WEB_ROOT / "index.html")

    @app.get("/styles.css")
    async def styles() -> FileResponse:
        return no_cache_file(WEB_ROOT / "styles.css")

    @app.get("/app.js")
    async def app_js() -> FileResponse:
        return no_cache_file(WEB_ROOT / "app.js")

    @app.get("/api/app-version")
    async def app_version() -> Dict[str, Any]:
        watched = [
            WEB_ROOT / "index.html",
            WEB_ROOT / "app.js",
            WEB_ROOT / "styles.css",
            ROOT / "server.py",
            ROOT / "Agent.py",
            ROOT / "connectors.py",
            ROOT / "connector_sender.py",
            ROOT / "storage.py",
            ROOT / "patch_service.py",
        ]
        watched.extend((ROOT / "qflow_app").rglob("*.py"))
        watched.extend((ROOT / "quantumflow_core").rglob("*.py"))
        watched.extend((WEB_ROOT / "features").glob("*.js"))
        watched.extend((WEB_ROOT / "styles").glob("*.css"))
        files = {
            (path.name if path.parent in {WEB_ROOT, ROOT} else path.relative_to(ROOT).as_posix()): int(
                path.stat().st_mtime * 1000
            )
            for path in watched
            if path.exists()
        }
        return {"version": str(max(files.values()) if files else 0), "files": files}
