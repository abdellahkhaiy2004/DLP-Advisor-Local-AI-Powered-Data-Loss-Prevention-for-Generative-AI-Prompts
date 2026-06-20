"""Append-only JSONL audit logger.

Owner: YSG. Schema v2: optional `user_actions` field (backwards-compatible).
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from app.models.contracts import (
    AnalyzeResponse,
    AuditEvent,
    UserActionEvent,
)

_DEFAULT_PATH = Path(os.environ.get("DLP_AUDIT_PATH", "audit.log.jsonl"))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _categories(response: AnalyzeResponse) -> List[str]:
    return sorted({f.category.value for f in response.findings})


def log_analyze(
    response: AnalyzeResponse,
    user_actions: Optional[List[UserActionEvent]] = None,
    path: Path = _DEFAULT_PATH,
) -> AuditEvent:
    event = AuditEvent(
        request_id=response.request_id,
        decision=response.decision,
        risk_score=response.risk_score,
        categories=_categories(response),
        finding_count=len(response.findings),
        raw_prompt_stored=False,
        timestamp=_now_iso(),
        user_actions=user_actions,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(event.model_dump_json() + "\n")
    return event
