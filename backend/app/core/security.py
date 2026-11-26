"""Local-mode protections.

The app has no login (single local user), so we defend against the realistic threats for a
localhost service: cross-site requests from other websites (CSRF) and DNS rebinding.
* State-changing requests carrying an ``Origin`` header must come from the app's own origins.
* The ``Host`` header must be a local name (TrustedHostMiddleware, configured in main.py).
* Destructive operations (restore) additionally require an explicit confirmation header.
"""

from __future__ import annotations

from fastapi import Header, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import get_settings
from app.core.errors import AppError


def allowed_origins() -> set[str]:
    s = get_settings()
    ports = {s.frontend_port, s.backend_port, 3000, 8000}
    origins = {f"http://{host}:{p}" for host in ("localhost", "127.0.0.1") for p in ports}
    origins |= {o.strip() for o in s.extra_allowed_origins.split(",") if o.strip()}
    return origins


ALLOWED_ORIGINS = allowed_origins()
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "backend", "testserver", "[::1]"]
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class OriginGuardMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.method not in SAFE_METHODS:
            origin = request.headers.get("origin")
            if origin and origin not in ALLOWED_ORIGINS:
                return JSONResponse(
                    {"error": {"code": "forbidden", "message": "origem não permitida", "details": None}}, status_code=403
                )
        return await call_next(request)


def require_confirmation(x_forge_confirm: str | None = Header(default=None)) -> None:
    if x_forge_confirm != "yes":
        raise AppError("operação destrutiva requer o cabeçalho X-Forge-Confirm: yes", 428, "confirmation_required")
