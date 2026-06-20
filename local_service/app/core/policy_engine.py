"""Policy engine — scores findings and emits a Decision.

Owner: YSN. Note: per ARCH-MST-013, the extension treats the decision as advisory.
"""

from __future__ import annotations

from typing import List

from app.models.contracts import Decision, Finding, Severity

_SEVERITY_SCORE = {
    Severity.LOW: 2,
    Severity.MEDIUM: 8,
    Severity.HIGH: 20,
    Severity.CRITICAL: 40,
}

SANITIZE_THRESHOLD = 20
BLOCK_THRESHOLD = 80


def risk_score(findings: List[Finding]) -> int:
    total = 0
    for f in findings:
        total += int(_SEVERITY_SCORE[f.severity] * f.confidence)
    return min(total, 100)


def decide(findings: List[Finding]) -> tuple[Decision, int]:
    score = risk_score(findings)
    critical = sum(1 for f in findings if f.severity == Severity.CRITICAL)
    high = sum(1 for f in findings if f.severity == Severity.HIGH)

    if critical >= 1 or score >= BLOCK_THRESHOLD or high >= 2:
        return Decision.BLOCK, score
    if score >= SANITIZE_THRESHOLD:
        return Decision.SANITIZE_AND_ALLOW, score
    return Decision.ALLOW, score
