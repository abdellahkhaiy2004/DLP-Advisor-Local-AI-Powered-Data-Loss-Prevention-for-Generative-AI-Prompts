"""Code/infrastructure detector — regex + heuristics.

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

DETECTOR_ID = "heuristic.code"

_PRIVATE_IP = re.compile(
    r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
    r"172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|"
    r"192\.168\.\d{1,3}\.\d{1,3})\b"
)
_INTERNAL_HOSTNAME = re.compile(
    r"\b[a-zA-Z0-9-]+\.(?:internal|local|corp|intra|lan)\b"
)
_CONNECTION_STRING = re.compile(
    r"\b(?:postgres|mysql|mongodb|redis)(?:\+\w+)?://[^\s\"']+"
)


def detect(text: str) -> List[Finding]:
    findings: List[Finding] = []

    for m in _PRIVATE_IP.finditer(text):
        findings.append(
            Finding(
                category=SensitiveCategory.SOURCE_CODE_SENSITIVE,
                label="PRIVATE_IP_ADDRESS",
                severity=Severity.HIGH,
                start=m.start(),
                end=m.end(),
                detector=DETECTOR_ID,
                confidence=0.9,
                action_hint=ActionHint.MASK,
                matched_text=m.group(0),
            )
        )

    for m in _INTERNAL_HOSTNAME.finditer(text):
        findings.append(
            Finding(
                category=SensitiveCategory.INTERNAL_PROJECT_REFERENCE,
                label="INTERNAL_HOSTNAME",
                severity=Severity.HIGH,
                start=m.start(),
                end=m.end(),
                detector=DETECTOR_ID,
                confidence=0.85,
                action_hint=ActionHint.MASK,
                matched_text=m.group(0),
            )
        )

    for m in _CONNECTION_STRING.finditer(text):
        findings.append(
            Finding(
                category=SensitiveCategory.SOURCE_CODE_SENSITIVE,
                label="CONNECTION_STRING",
                severity=Severity.CRITICAL,
                start=m.start(),
                end=m.end(),
                detector=DETECTOR_ID,
                confidence=0.95,
                action_hint=ActionHint.BLOCK,
                matched_text=m.group(0),
            )
        )

    return findings
