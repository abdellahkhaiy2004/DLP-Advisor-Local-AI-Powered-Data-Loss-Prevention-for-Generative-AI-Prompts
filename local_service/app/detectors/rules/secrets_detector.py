"""Secrets detector — regex-based.

Owner: ISS
"""

from __future__ import annotations

import re
from typing import List

from app.models.contracts import (
    ActionHint,
    Finding,
    SensitiveCategory,
    Severity,
)

DETECTOR_ID = "regex.secrets"

_PATTERNS: list[tuple[str, re.Pattern[str], Severity, ActionHint, float]] = [
    (
        "AWS_ACCESS_KEY_ID",
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        Severity.CRITICAL,
        ActionHint.BLOCK,
        0.99,
    ),
    (
        "AWS_SECRET_ACCESS_KEY",
        re.compile(r"(?<![A-Za-z0-9/+=])[A-Za-z0-9/+=]{40}(?![A-Za-z0-9/+=])"),
        Severity.CRITICAL,
        ActionHint.BLOCK,
        0.6,
    ),
    (
        "JWT_TOKEN",
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
        Severity.CRITICAL,
        ActionHint.BLOCK,
        0.97,
    ),
    (
        "GITHUB_TOKEN",
        re.compile(r"\bghp_[A-Za-z0-9]{36}\b"),
        Severity.CRITICAL,
        ActionHint.BLOCK,
        0.99,
    ),
    (
        "STRIPE_SECRET_KEY",
        re.compile(r"\bsk_(?:live|test)_[A-Za-z0-9]{24,}\b"),
        Severity.CRITICAL,
        ActionHint.BLOCK,
        0.99,
    ),
    (
        "SLACK_TOKEN",
        re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
        Severity.CRITICAL,
        ActionHint.BLOCK,
        0.97,
    ),
    (
        "PRIVATE_KEY_PEM",
        re.compile(
            r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----[\s\S]*?-----END (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"
        ),
        Severity.CRITICAL,
        ActionHint.BLOCK,
        0.99,
    ),
    (
        "GENERIC_API_KEY",
        re.compile(
            r"(?i)(?:api[_-]?key|apikey|secret|token)\s*[:=]\s*['\"]?([A-Za-z0-9_\-]{16,})['\"]?"
        ),
        Severity.HIGH,
        ActionHint.MASK,
        0.7,
    ),
]


def detect(text: str) -> List[Finding]:
    findings: List[Finding] = []
    for label, pattern, severity, action, confidence in _PATTERNS:
        for m in pattern.finditer(text):
            findings.append(
                Finding(
                    category=SensitiveCategory.SECRET,
                    label=label,
                    severity=severity,
                    start=m.start(),
                    end=m.end(),
                    detector=DETECTOR_ID,
                    confidence=confidence,
                    action_hint=action,
                    matched_text=m.group(0),
                )
            )
    return findings
