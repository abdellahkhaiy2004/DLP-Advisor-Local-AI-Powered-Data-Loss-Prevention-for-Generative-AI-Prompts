"""Detection orchestrator — runs rule detectors + AI adapter, applies policy.

Owner: YSN (wiring) + ISS (detector fan-out) + ILY (AI adapter).
"""

from __future__ import annotations

from typing import List

from app.core.policy_engine import decide
from app.core.sanitizer import sanitize
from app.detectors.ai.adapter import get_adapter
from app.detectors.rules import (
    code_detector,
    finance_detector,
    pii_detector,
    secrets_detector,
)
from app.models.contracts import (
    AnalyzeRequest,
    AnalyzeResponse,
    Decision,
    Finding,
    ServiceState,
    Severity,
)

_RULE_DETECTORS = (
    pii_detector,
    secrets_detector,
    finance_detector,
    code_detector,
)

_SEVERITY_RANK = {
    Severity.LOW: 1,
    Severity.MEDIUM: 2,
    Severity.HIGH: 3,
    Severity.CRITICAL: 4,
}


def _dedupe_overlaps(findings: List[Finding]) -> List[Finding]:
    """Collapse overlapping spans so each text region is covered once.

    Detectors run independently, so the same region can be flagged twice — e.g.
    a CONNECTION_STRING (whole `postgres://user:pass@host/db`) and an
    INTERNAL_HOSTNAME (just `host`) inside it. If both survive, the replacement
    step may swap only the inner span and leave the embedded credentials in
    clear.

    Resolution priority, highest first: severity, then width, then position.
    Severity comes first so a precise CRITICAL regex span (e.g. the bare
    `AKIA...` key) wins over a sloppier, wider lower-severity LLM span that
    swallowed the surrounding words ("AWS key AKIA...") — keeping replacements
    format-preserving. Width breaks ties so a whole CONNECTION_STRING still wins
    over the host it contains, masking the embedded password.
    """
    def _overlaps(a: Finding, b: Finding) -> bool:
        return a.start < b.end and b.start < a.end

    prioritized = sorted(
        findings,
        key=lambda f: (-_SEVERITY_RANK[f.severity], -(f.end - f.start), f.start),
    )
    kept: List[Finding] = []
    for f in prioritized:
        if any(_overlaps(f, k) for k in kept):
            continue
        kept.append(f)
    kept.sort(key=lambda f: f.start)
    return kept


def _service_state(ai_available: bool) -> ServiceState:
    return ServiceState.READY if ai_available else ServiceState.DEGRADED


def loaded_detectors() -> List[str]:
    names = [d.DETECTOR_ID for d in _RULE_DETECTORS]
    adapter = get_adapter()
    if adapter.is_available():
        cls = type(adapter).__name__
        if cls == "OllamaLLMAdapter":
            names.append("ai.llm.ollama")
        elif cls == "SpacyNERAdapter":
            names.append("ai.spacy_ner")
        else:
            names.append("ai.custom")
    return names


def run_detection(text: str) -> List[Finding]:
    findings: List[Finding] = []
    for detector in _RULE_DETECTORS:
        findings.extend(detector.detect(text))
    findings.extend(get_adapter().detect(text))
    return _dedupe_overlaps(findings)


def analyze(req: AnalyzeRequest) -> AnalyzeResponse:
    findings = run_detection(req.prompt_text)
    decision, score = decide(findings)
    sanitized: str | None = None
    if decision == Decision.SANITIZE_AND_ALLOW:
        sanitized = sanitize(req.prompt_text, findings)
    return AnalyzeResponse(
        request_id=req.request_id,
        decision=decision,
        risk_score=score,
        service_state=_service_state(get_adapter().is_available()),
        findings=findings,
        sanitized_prompt=sanitized,
        user_message="",
    )
