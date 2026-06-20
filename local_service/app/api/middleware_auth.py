"""Token auth middleware for the DLP service.

Owner: YSG. Constant-time compare, header `x-dlp-extension-token`.
Loopback routes (/health, /docs, /openapi.json) are unauthenticated.
"""

from __future__ import annotations

import hmac
import os
from typing import Iterable

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

_HEADER = "x-dlp-extension-token"
_PUBLIC_PATHS: Iterable[str] = ("/health", "/docs", "/openapi.json", "/redoc")


def _expected_token() -> str:
    return os.environ.get("DLP_EXTENSION_TOKEN", "dev-local-token")


class TokenAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # CORS preflight never carries custom headers — let it through so the
        # CORS middleware can answer it.
        if request.method == "OPTIONS":
            return await call_next(request)
        path = request.url.path
        if any(path == p or path.startswith(p + "/") for p in _PUBLIC_PATHS):
            return await call_next(request)
        provided = request.headers.get(_HEADER, "")
        if not hmac.compare_digest(provided, _expected_token()):
            return JSONResponse({"detail": "Unauthorized"}, status_code=401)
        return await call_next(request)
