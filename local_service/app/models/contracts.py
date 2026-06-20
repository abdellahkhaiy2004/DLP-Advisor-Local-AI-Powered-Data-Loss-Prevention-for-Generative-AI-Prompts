"""Pydantic contracts for the DLP local service.

Document ID : DOC-MST-20260418-002 (v2 extension — ReplaceRequest/Response, UserActionEvent)
Owner       : YSN (base) + YSG (audit v2 additive fields)
"""

from __future__ import annotations

import uuid
from enum import Enum
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class Decision(str, Enum):
    ALLOW = "ALLOW"
    SANITIZE_AND_ALLOW = "SANITIZE_AND_ALLOW"
    BLOCK = "BLOCK"


class ServiceState(str, Enum):
    READY = "READY"
    DEGRADED = "DEGRADED"
    UNAVAILABLE = "UNAVAILABLE"


class SensitiveCategory(str, Enum):
    PII = "PII"
    SECRET = "SECRET"
    FINANCIAL = "FINANCIAL"
    SOURCE_CODE_SENSITIVE = "SOURCE_CODE_SENSITIVE"
    INTERNAL_PROJECT_REFERENCE = "INTERNAL_PROJECT_REFERENCE"


class Severity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ActionHint(str, Enum):
    ALLOW = "ALLOW"
    MASK = "MASK"
    REMOVE = "REMOVE"
    BLOCK = "BLOCK"


class PromptSource(BaseModel):
    site: str
    page_url: str
    client_type: str = "extension"


class ClientContext(BaseModel):
    locale: str = "fr-FR"
    ui_version: str = "0.2.0"


class AnalyzeRequest(BaseModel):
    request_id: str = Field(
        default_factory=lambda: f"REQ-LOCAL-{uuid.uuid4().hex[:8].upper()}"
    )
    source: PromptSource
    prompt_text: str = Field(..., min_length=1)
    client_context: ClientContext = Field(default_factory=ClientContext)


class Finding(BaseModel):
    finding_id: str = Field(default_factory=lambda: f"FND-{uuid.uuid4().hex[:8].upper()}")
    category: SensitiveCategory
    label: str
    severity: Severity
    start: int = Field(..., ge=0)
    end: int = Field(..., ge=0)
    detector: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    action_hint: ActionHint = ActionHint.MASK
    matched_text: Optional[str] = None


class AnalyzeResponse(BaseModel):
    request_id: str
    status: str = "OK"
    decision: Decision
    risk_score: int = Field(..., ge=0, le=100)
    service_state: ServiceState
    findings: List[Finding] = Field(default_factory=list)
    sanitized_prompt: Optional[str] = None
    user_message: str = ""
    audit_ref: Optional[str] = None


class ReplaceEntry(BaseModel):
    finding_id: str
    start: int = Field(..., ge=0)
    end: int = Field(..., ge=0)
    label: str
    synthetic_value: str


class ReplaceRequest(BaseModel):
    request_id: str = Field(
        default_factory=lambda: f"REQ-REPL-{uuid.uuid4().hex[:8].upper()}"
    )
    prompt_text: str = Field(..., min_length=1)
    findings: List[Finding]


class ReplaceResponse(BaseModel):
    request_id: str
    replacements: List[ReplaceEntry]


class ReformulateChange(BaseModel):
    kind: str
    note: str


class ReformulateRequest(BaseModel):
    request_id: str = Field(
        default_factory=lambda: f"REQ-REFR-{uuid.uuid4().hex[:8].upper()}"
    )
    source: PromptSource
    prompt_text: str = Field(..., min_length=1)


class ReformulateResponse(BaseModel):
    request_id: str
    status: str = "OK"
    service_state: ServiceState
    reformulated_text: Optional[str] = None
    changes: List[ReformulateChange] = Field(default_factory=list)
    error: Optional[str] = None


class UserActionEvent(BaseModel):
    finding_id: str
    action: Literal["APPLIED", "KEPT_ORIGINAL", "IGNORED"]
    replacement_hash: Optional[str] = None
    timestamp: str


class AuditEvent(BaseModel):
    audit_ref: str = Field(
        default_factory=lambda: f"AUD-LOCAL-{uuid.uuid4().hex[:8].upper()}"
    )
    request_id: str
    decision: Decision
    risk_score: int
    categories: List[str] = Field(default_factory=list)
    finding_count: int = 0
    raw_prompt_stored: bool = False
    timestamp: str
    user_actions: Optional[List[UserActionEvent]] = None


class HealthResponse(BaseModel):
    status: str = "ok"
    service_state: ServiceState
    version: str = "0.2.0"
    detectors_loaded: List[str]
    ai_available: bool
    ai_backend: Optional[str] = None
