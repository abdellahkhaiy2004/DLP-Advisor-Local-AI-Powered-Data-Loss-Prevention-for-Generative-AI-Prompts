"""Finance detector — regex + Luhn-validated.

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

DETECTOR_ID = "regex.finance"

_CREDIT_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_SIREN = re.compile(r"\b\d{3}\s?\d{3}\s?\d{3}\b")
_SIRET = re.compile(r"\b\d{3}\s?\d{3}\s?\d{3}\s?\d{5}\b")
_TVA = re.compile(r"\bFR\d{2}\s?\d{9}\b")


def _luhn_valid(digits: str) -> bool:
    total = 0
    alt = False
    for ch in reversed(digits):
        if not ch.isdigit():
            return False
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0 and len(digits) >= 13


def detect(text: str) -> List[Finding]:
    findings: List[Finding] = []

    for m in _CREDIT_CARD.finditer(text):
        raw = re.sub(r"[ -]", "", m.group(0))
        if 13 <= len(raw) <= 19 and _luhn_valid(raw):
            findings.append(
                Finding(
                    category=SensitiveCategory.FINANCIAL,
                    label="CREDIT_CARD_NUMBER",
                    severity=Severity.CRITICAL,
                    start=m.start(),
                    end=m.end(),
                    detector=DETECTOR_ID,
                    confidence=0.95,
                    action_hint=ActionHint.BLOCK,
                    matched_text=m.group(0),
                )
            )

    for m in _SIRET.finditer(text):
        findings.append(
            Finding(
                category=SensitiveCategory.FINANCIAL,
                label="SIRET",
                severity=Severity.HIGH,
                start=m.start(),
                end=m.end(),
                detector=DETECTOR_ID,
                confidence=0.85,
                action_hint=ActionHint.MASK,
                matched_text=m.group(0),
            )
        )

    for m in _TVA.finditer(text):
        findings.append(
            Finding(
                category=SensitiveCategory.FINANCIAL,
                label="TVA_INTRACOM",
                severity=Severity.HIGH,
                start=m.start(),
                end=m.end(),
                detector=DETECTOR_ID,
                confidence=0.9,
                action_hint=ActionHint.MASK,
                matched_text=m.group(0),
            )
        )

    return findings
