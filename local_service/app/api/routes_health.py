"""Health probe route.

Owner: YSN.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.core.orchestrator import loaded_detectors
from app.detectors.ai.adapter import get_adapter
from app.models.contracts import HealthResponse, ServiceState

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    adapter = get_adapter()
    ai_available = adapter.is_available()
    state = ServiceState.READY if ai_available else ServiceState.DEGRADED
    backend = type(adapter).__name__ if ai_available else None
    return HealthResponse(
        service_state=state,
        detectors_loaded=loaded_detectors(),
        ai_available=ai_available,
        ai_backend=backend,
    )
