"""FastAPI app wiring.

Owner: YSN. Auth via `x-dlp-extension-token` header (YSG).
CORS allows the extension origin (chrome-extension://*).
"""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv

load_dotenv(dotenv_path=Path(__file__).resolve().parent.parent / ".env", override=False)

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.middleware_auth import TokenAuthMiddleware
from app.api.routes_analyze import router as analyze_router
from app.api.routes_health import router as health_router
from app.api.routes_reformulate import router as reformulate_router
from app.api.routes_replace import router as replace_router

app = FastAPI(
    title="DLP Local Service",
    version="0.2.0",
    description=(
        "Local-only DLP analyzer. Advisory findings + format-preserving "
        "synthetic replacements. See ARCH-MST-013..016."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

app.add_middleware(TokenAuthMiddleware)

app.include_router(health_router)
app.include_router(analyze_router)
app.include_router(replace_router)
app.include_router(reformulate_router)
