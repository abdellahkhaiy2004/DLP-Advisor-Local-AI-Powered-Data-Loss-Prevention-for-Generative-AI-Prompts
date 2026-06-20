"""Semantic LLM adapter — reads the full prompt and decides which substrings
are sensitive.

Owner: ILY. Referenced by ARCH-MST-017 / DOC-MST-20260419-006.

Design:
- Talks to a local Ollama server (http://127.0.0.1:11434 by default).
- Uses Ollama's `format: "json"` to force valid JSON.
- The LLM returns a list of {text, label, severity, reason}. We locate each
  returned substring back in the original prompt to recover (start, end)
  offsets — LLMs are unreliable at character counting, so we don't trust
  them for that.
- No network traffic leaves the machine: the model runs locally via Ollama.
"""

from __future__ import annotations

import json
import logging
import os
from typing import List, Optional

import httpx

from app.detectors.ai.adapter import BaseAIAdapter
from app.detectors.ai.shape_guard import is_shape_plausible
from app.models.contracts import ActionHint, Finding, SensitiveCategory, Severity

logger = logging.getLogger(__name__)

_DEFAULT_BASE = "http://127.0.0.1:11434"
_DEFAULT_MODEL = "llama3.2:3b"
_DEFAULT_TIMEOUT = float(os.environ.get("DLP_LLM_TIMEOUT", "30"))

_SYSTEM_PROMPT = (
    "You are a data-loss-prevention analyst. Your job is to use JUDGMENT, "
    "not a fixed checklist, to find every substring in the user's prompt "
    "that a privacy-conscious person or compliance officer would not want "
    "sent to a third-party LLM provider. Flag it if it could: "
    "(a) identify or re-identify a specific person, "
    "(b) profile someone (demographics, health, beliefs, relationships, behaviour), "
    "(c) grant access to a system or account, "
    "(d) expose confidential business, financial, or technical information, "
    "(e) reveal internal names (projects, clients, systems, hostnames). "
    "Err on the side of flagging. Ambiguous items should be flagged with "
    "LOW severity rather than dropped. "
    "Examples (non-exhaustive): first-person self-references that reveal "
    "personal state (I, me, my, mine — flag when adjacent to a "
    "demographic, feeling, or private fact), emotional or mental state "
    "(sad, happy, depressed, anxious, stressed, burned out, lonely, angry, "
    "afraid, suicidal, in therapy), personal or family names, usernames, "
    "emails, phone numbers, postal or IP addresses, geolocation, "
    "age, date of birth, gender, ethnicity, nationality, religion, "
    "political views, sexual orientation, marital/family status, "
    "biometric data, physical descriptions, photos or avatars, "
    "health conditions, medications, disabilities, mental-health notes, "
    "immigration or visa status, employer, job title, salary, "
    "bank accounts, IBAN, credit cards, tax IDs, national IDs, driver "
    "licence, passport, insurance numbers, API keys, passwords, tokens, "
    "OAuth/JWT, private keys, certificates, connection strings, SSH keys, "
    "internal hostnames, internal URLs, internal project or product code "
    "names, client names, contract terms, unreleased strategy, source "
    "code containing proprietary logic, stack traces with internal paths. "
    "Return ONLY JSON of the exact form: "
    '{"spans":[{"text":"<exact substring from the prompt>",'
    '"label":"<SHORT_UPPERCASE_LABEL>","severity":"LOW|MEDIUM|HIGH|CRITICAL",'
    '"category":"PII|SECRET|FINANCIAL|SOURCE_CODE_SENSITIVE|INTERNAL_PROJECT_REFERENCE",'
    '"reason":"<one short sentence>"}]}. '
    'If nothing is sensitive return {"spans":[]}. '
    "Copy each `text` value VERBATIM from the prompt — no paraphrase, no "
    "added quotes. Pick the SHORTEST substring that captures the sensitive "
    "value (e.g. '18' for an age, not 'I am 18 years old'). "
    "NEVER flag descriptive labels, field names, or English words that "
    "describe the thing — flag ONLY the value itself. Example: in 'my card "
    "number is 4111 1111 1111 1111', flag '4111 1111 1111 1111' with label "
    "CREDIT_CARD; do NOT flag 'card number' or 'my card number'. Same rule "
    "for 'phone', 'email', 'address', 'age', 'password': these words alone "
    "are not sensitive — the following value is. "
    "Use the MOST SPECIFIC label per value: JOB_TITLE for a person's role or "
    "position, EMPLOYER for the company they work for, CLIENT for a customer "
    "company, INTERNAL_PROJECT for an internal codename. Never collapse roles, "
    "companies, and projects under a single label. "
    "When a credential is embedded INSIDE a URL or connection string (e.g. the "
    "user:password in postgres://user:password@host:5432/db), flag the ENTIRE "
    "connection string as one CONNECTION_STRING span — not just the host — so "
    "the password is never left in clear."
)

_CATEGORY_MAP = {
    "PII": SensitiveCategory.PII,
    "SECRET": SensitiveCategory.SECRET,
    "FINANCIAL": SensitiveCategory.FINANCIAL,
    "SOURCE_CODE_SENSITIVE": SensitiveCategory.SOURCE_CODE_SENSITIVE,
    "INTERNAL_PROJECT_REFERENCE": SensitiveCategory.INTERNAL_PROJECT_REFERENCE,
}

_SEVERITY_MAP = {
    "LOW": Severity.LOW,
    "MEDIUM": Severity.MEDIUM,
    "HIGH": Severity.HIGH,
    "CRITICAL": Severity.CRITICAL,
}


class OllamaLLMAdapter(BaseAIAdapter):
    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
    ) -> None:
        self.base_url = (base_url or os.environ.get("DLP_LLM_BASE_URL") or _DEFAULT_BASE).rstrip("/")
        self.model = model or os.environ.get("DLP_LLM_MODEL") or _DEFAULT_MODEL
        self._available: Optional[bool] = None

    def _probe(self) -> bool:
        try:
            r = httpx.get(f"{self.base_url}/api/tags", timeout=2.0)
            if r.status_code != 200:
                return False
            models = {m.get("name", "") for m in r.json().get("models", [])}
            base = self.model.split(":")[0]
            return any(m == self.model or m.startswith(base) for m in models)
        except Exception as exc:
            logger.warning("Ollama probe failed: %s", exc)
            return False

    def is_available(self) -> bool:
        if self._available is None:
            self._available = self._probe()
            if self._available:
                logger.info("Ollama LLM adapter ready (model=%s)", self.model)
        return self._available

    def detect(self, text: str) -> List[Finding]:
        if not self.is_available():
            return []
        try:
            payload = {
                "model": self.model,
                "format": "json",
                "stream": False,
                "options": {"temperature": 0.0},
                "messages": [
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": text},
                ],
            }
            r = httpx.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=_DEFAULT_TIMEOUT,
            )
            r.raise_for_status()
            content = r.json().get("message", {}).get("content", "")
            return self._parse(text, content)
        except Exception as exc:
            logger.warning("Ollama inference error: %s", exc)
            return []

    def _parse(self, original: str, content: str) -> List[Finding]:
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            logger.warning("LLM returned non-JSON: %s", content[:200])
            return []
        spans = data.get("spans") or []
        if not isinstance(spans, list):
            return []
        findings: List[Finding] = []
        search_cursor = 0
        for span in spans:
            if not isinstance(span, dict):
                continue
            span_text = span.get("text") or ""
            if not span_text or span_text not in original:
                continue
            start = original.find(span_text, search_cursor)
            if start == -1:
                start = original.find(span_text)
            if start == -1:
                continue
            end = start + len(span_text)
            search_cursor = max(search_cursor, end)
            label = (span.get("label") or "SENSITIVE").strip().upper().replace(" ", "_")
            if not is_shape_plausible(label, span_text):
                logger.debug(
                    "shape_guard dropped label=%s text=%r", label, span_text
                )
                continue
            severity = _SEVERITY_MAP.get(
                (span.get("severity") or "MEDIUM").upper(), Severity.MEDIUM
            )
            category = _CATEGORY_MAP.get(
                (span.get("category") or "PII").upper(), SensitiveCategory.PII
            )
            findings.append(
                Finding(
                    category=category,
                    label=f"LLM_{label}",
                    severity=severity,
                    start=start,
                    end=end,
                    detector="ai.llm.ollama",
                    confidence=0.8,
                    action_hint=ActionHint.MASK,
                    matched_text=span_text,
                )
            )
        return findings
