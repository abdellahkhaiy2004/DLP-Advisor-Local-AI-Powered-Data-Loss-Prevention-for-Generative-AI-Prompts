"""Span-level sanitizer with static placeholders (legacy fallback).

Owner: YSN. Used as the legacy fallback when the extension cannot reach /replace.
The user-facing UX (v2) drives regeneration via POST /replace instead.
"""

from __future__ import annotations

from typing import List

from app.models.contracts import Finding, Severity

_TOKENS = {
    "EMAIL": "[EMAIL]",
    "FRENCH_PHONE": "[TELEPHONE]",
    "IBAN": "[IBAN]",
    "FRENCH_NIR": "[NIR]",
    "AWS_ACCESS_KEY_ID": "[AWS_KEY_ID]",
    "AWS_SECRET_ACCESS_KEY": "[AWS_SECRET]",
    "JWT_TOKEN": "[JWT]",
    "GITHUB_TOKEN": "[GITHUB_TOKEN]",
    "STRIPE_SECRET_KEY": "[STRIPE_KEY]",
    "SLACK_TOKEN": "[SLACK_TOKEN]",
    "PRIVATE_KEY_PEM": "[PRIVATE_KEY]",
    "GENERIC_API_KEY": "[API_KEY]",
    "CREDIT_CARD_NUMBER": "[CREDIT_CARD]",
    "SIRET": "[SIRET]",
    "TVA_INTRACOM": "[TVA]",
    "PRIVATE_IP_ADDRESS": "[PRIVATE_IP]",
    "INTERNAL_HOSTNAME": "[INTERNAL_HOST]",
    "CONNECTION_STRING": "[CONNECTION_STRING]",
}

_SEVERITY_RANK = {
    Severity.LOW: 1,
    Severity.MEDIUM: 2,
    Severity.HIGH: 3,
    Severity.CRITICAL: 4,
}


def _resolve_overlaps(findings: List[Finding]) -> List[Finding]:
    ordered = sorted(findings, key=lambda f: (f.start, -_SEVERITY_RANK[f.severity]))
    kept: List[Finding] = []
    last_end = -1
    for f in ordered:
        if f.start >= last_end:
            kept.append(f)
            last_end = f.end
    return kept


def _token_for(f: Finding) -> str:
    return _TOKENS.get(f.label, f"[{f.category.value}]")


def sanitize(text: str, findings: List[Finding]) -> str:
    if not findings:
        return text
    active = _resolve_overlaps(findings)
    out: List[str] = []
    cursor = 0
    for f in active:
        if f.start > cursor:
            out.append(text[cursor:f.start])
        out.append(_token_for(f))
        cursor = f.end
    out.append(text[cursor:])
    return "".join(out)
