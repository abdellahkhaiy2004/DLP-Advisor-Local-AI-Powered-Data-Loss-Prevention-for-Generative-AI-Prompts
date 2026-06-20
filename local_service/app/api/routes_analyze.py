"""Analyze route — returns advisory findings.

Owner: YSN. Per ARCH-MST-013, the decision is advisory; the extension
treats BLOCK as a warning only.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.audit.logger import log_analyze
from app.core.orchestrator import analyze
from app.models.contracts import AnalyzeRequest, AnalyzeResponse

router = APIRouter()


@router.post("/analyze", response_model=AnalyzeResponse)
def analyze_route(req: AnalyzeRequest) -> AnalyzeResponse:
    response = analyze(req)
    event = log_analyze(response)
    response.audit_ref = event.audit_ref
    return response
