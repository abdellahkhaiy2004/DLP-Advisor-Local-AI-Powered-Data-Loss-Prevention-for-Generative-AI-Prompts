"""Reformulate route — full-prompt rewrite via LLM.

Owner: YSN (wiring) + ILY (generator) + ABD (consumer).

Contract: POST /reformulate with {prompt_text, source} → returns the LLM's
sanitized rewrite of the whole prompt. Differs from /replace: /replace
swaps individual detected substrings format-preservingly, /reformulate asks
the LLM to regenerate the entire prompt, keeping intent + context while
stripping every concrete personal/confidential detail.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.generators import llm_reformulator
from app.models.contracts import (
    ReformulateChange,
    ReformulateRequest,
    ReformulateResponse,
    ServiceState,
)

router = APIRouter()


@router.post("/reformulate", response_model=ReformulateResponse)
def reformulate_route(req: ReformulateRequest) -> ReformulateResponse:
    if not llm_reformulator.is_available():
        return ReformulateResponse(
            request_id=req.request_id,
            status="DEGRADED",
            service_state=ServiceState.DEGRADED,
            reformulated_text=None,
            changes=[],
            error="LLM backend unavailable — set OPENROUTER_API_KEY",
        )
    text, err = llm_reformulator.reformulate(req.prompt_text)
    if err or not text:
        return ReformulateResponse(
            request_id=req.request_id,
            status="ERROR",
            service_state=ServiceState.DEGRADED,
            reformulated_text=None,
            changes=[],
            error=err or "empty reformulation",
        )
    return ReformulateResponse(
        request_id=req.request_id,
        status="OK",
        service_state=ServiceState.READY,
        reformulated_text=text,
        changes=[
            ReformulateChange(
                kind="full_rewrite",
                note="LLM regenerated the entire prompt preserving intent.",
            )
        ],
        error=None,
    )
