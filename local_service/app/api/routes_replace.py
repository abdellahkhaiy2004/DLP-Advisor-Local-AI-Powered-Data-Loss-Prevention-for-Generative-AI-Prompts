"""Replace route — returns format-preserving synthetic values.

Owner: YSN + ILY.
Per ARCH-MST-014 / DOC-MST-20260418-002, each finding gets a synthetic
replacement that keeps the same shape as the original.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.generators.synthetic import generate
from app.models.contracts import ReplaceEntry, ReplaceRequest, ReplaceResponse

router = APIRouter()


@router.post("/replace", response_model=ReplaceResponse)
def replace_route(req: ReplaceRequest) -> ReplaceResponse:
    replacements = []
    for f in req.findings:
        matched = f.matched_text or req.prompt_text[f.start:f.end]
        synthetic = generate(f.label, matched)
        replacements.append(
            ReplaceEntry(
                finding_id=f.finding_id,
                start=f.start,
                end=f.end,
                label=f.label,
                synthetic_value=synthetic,
            )
        )
    return ReplaceResponse(
        request_id=req.request_id,
        replacements=replacements,
    )
