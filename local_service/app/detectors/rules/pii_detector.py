"""PII detector — regex-based.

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

DETECTOR_ID = "regex.pii"

_PATTERNS: list[tuple[str, re.Pattern[str], Severity, ActionHint, float]] = [
    (
        "EMAIL",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        Severity.HIGH,
        ActionHint.MASK,
        0.98,
    ),
    (
        "FRENCH_PHONE",
        re.compile(r"(?<!\d)(?:\+33\s?|0)[1-9](?:[ .-]?\d{2}){4}(?!\d)"),
        Severity.HIGH,
        ActionHint.MASK,
        0.92,
    ),
    (
        "IBAN",
        re.compile(r"\bFR\d{2}(?:\s?\d{4}){5}\s?\d{3}\b"),
        Severity.HIGH,
        ActionHint.MASK,
        0.96,
    ),
    (
        "FRENCH_NIR",
        re.compile(r"\b[12]\s?\d{2}\s?\d{2}\s?\d{2}\s?\d{3}\s?\d{3}\s?\d{2}\b"),
        Severity.HIGH,
        ActionHint.MASK,
        0.9,
    ),
]


def detect(text: str) -> List[Finding]:
    findings: List[Finding] = []
    for label, pattern, severity, action, confidence in _PATTERNS:
        for m in pattern.finditer(text):
            findings.append(
                Finding(
                    category=SensitiveCategory.PII,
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
