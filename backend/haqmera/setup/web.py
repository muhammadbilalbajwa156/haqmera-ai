"""First-party console pages and the request-scoped feature overrides."""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from haqmera.runtime.errors import Unavailable
from haqmera.setup.flags import overrides
from haqmera.setup.service import Installation

router = APIRouter(include_in_schema=False)
_STATIC = Path(__file__).with_name("static")
_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
        "img-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
    ),
}


@router.get("/setup")
async def setup_page() -> FileResponse:
    return FileResponse(_STATIC / "setup.html", headers=_HEADERS)


@router.get("/admin")
async def admin_page() -> FileResponse:
    return FileResponse(_STATIC / "admin.html", headers=_HEADERS)


@router.get("/manage-assets/{asset}")
async def asset_file(asset: str) -> FileResponse:
    from fastapi import HTTPException

    if asset not in {
        "console.css",
        "setup.js",
        "admin.js",
        "common.js",
        "inter-regular.ttf",
        "inter-bold.ttf",
        "Inter-LICENSE.txt",
    }:
        raise HTTPException(status_code=404)
    return FileResponse(_STATIC / asset, headers=_HEADERS)


class RuntimeFlagsMiddleware:
    def __init__(self, app: ASGIApp, installation: Installation) -> None:
        self.app = app
        self.installation = installation

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        use_flags = (
            scope["type"] == "http"
            and path.startswith(("/api/", "/internal/"))
            and not path.startswith(("/api/v1/setup/", "/api/v1/admin/"))
        ) or (scope["type"] == "websocket" and path == "/api/v1/voice/live")
        if not use_flags:
            await self.app(scope, receive, send)
            return
        try:
            flags = await self.installation.flags()
        except Unavailable:
            if scope["type"] != "websocket":
                raise
            await send({"type": "websocket.close", "code": 1013})
            return
        token = overrides.set(flags)
        try:
            await self.app(scope, receive, send)
        finally:
            overrides.reset(token)
