"""Semantic LLM adapter backed by OpenRouter (cloud, OpenAI-compatible API).

Owner: ILY. Referenced by ARCH-MST-018 / BLG-ILY-20260419-002.

Mirrors OllamaLLMAdapter: same system prompt, same JSON schema, same
server-side offset recovery via str.find (LLMs are unreliable at character
counting, so we never trust them for offsets).

Env vars:
- OPENROUTER_API_KEY      (required — adapter is unavailable without it)
- DLP_OPENROUTER_MODEL    (default: openai/gpt-4o-mini)
- DLP_OPENROUTER_BASE_URL (default: https://openrouter.ai/api/v1)
- DLP_LLM_TIMEOUT         (shared with Ollama adapter, default 30 s)
- DLP_OPENROUTER_REFERER  (optional, sent as HTTP-Referer for attribution)
- DLP_OPENROUTER_TITLE    (optional, sent as X-Title for attribution)

Trade-off (ARCH-MST-018): every analyze call ships the user's prompt to
openrouter.ai before masking. This weakens the local-first stance of
ARCH-MST-001; the decision record documents the acceptance.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import List, Optional

import httpx

from app.detectors.ai.adapter import BaseAIAdapter
from app.detectors.ai.shape_guard import is_shape_plausible
from app.models.contracts import ActionHint, Finding, SensitiveCategory, Severity

logger = logging.getLogger(__name__)

_DEFAULT_BASE = "https://openrouter.ai/api/v1"
_DEFAULT_MODEL = "meta-llama/llama-3.3-70b-instruct:free"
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


class OpenRouterLLMAdapter(BaseAIAdapter):
    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
    ) -> None:
        self.api_key = api_key or os.environ.get("OPENROUTER_API_KEY")
        self.base_url = (
            base_url or os.environ.get("DLP_OPENROUTER_BASE_URL") or _DEFAULT_BASE
        ).rstrip("/")
        self.model = model or os.environ.get("DLP_OPENROUTER_MODEL") or _DEFAULT_MODEL
        self._logged_ready = False

    def is_available(self) -> bool:
        available = bool(self.api_key)
        if available and not self._logged_ready:
            logger.info("OpenRouter LLM adapter ready (model=%s)", self.model)
            self._logged_ready = True
        return available

    def _headers(self) -> dict:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        referer = os.environ.get("DLP_OPENROUTER_REFERER")
        if referer:
            headers["HTTP-Referer"] = referer
        title = os.environ.get("DLP_OPENROUTER_TITLE")
        if title:
            headers["X-Title"] = title
        return headers

    def _post(self, payload: dict) -> httpx.Response:
        return httpx.post(
            f"{self.base_url}/chat/completions",
            json=payload,
            headers=self._headers(),
            timeout=_DEFAULT_TIMEOUT,
        )

    def detect(self, text: str) -> List[Finding]:
        if not self.is_available():
            return []
        base_payload = {
            "model": self.model,
            "temperature": 0.0,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": text},
            ],
        }
        try:
            r = self._post({**base_payload, "response_format": {"type": "json_object"}})
            if r.status_code == 400:
                logger.info(
                    "Model %s rejected response_format — retrying without it.",
                    self.model,
                )
                r = self._post(base_payload)
            if r.status_code >= 400:
                logger.warning(
                    "OpenRouter HTTP %s: %s", r.status_code, r.text[:400]
                )
                return []
            data = r.json()
            content = (
                data.get("choices", [{}])[0]
                .get("message", {})
                .get("content", "")
            )
            if not content:
                logger.warning(
                    "OpenRouter returned empty content. Full body: %s",
                    json.dumps(data)[:400],
                )
                return []
            return self._parse(text, content)
        except Exception as exc:
            logger.warning("OpenRouter inference error: %s", exc)
            return []

    @staticmethod
    def _extract_json_object(content: str) -> Optional[str]:
        """Pull a JSON object out of raw LLM content.

        Handles: bare JSON, JSON wrapped in ```json fences, JSON prefixed by
        narration like "Sure, here is the JSON:\n{...}".
        """
        fence = re.search(
            r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL | re.IGNORECASE
        )
        if fence:
            return fence.group(1)
        brace = re.search(r"\{.*\}", content, re.DOTALL)
        if brace:
            return brace.group(0)
        return None

    def _parse(self, original: str, content: str) -> List[Finding]:
        raw = content.strip()
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            extracted = self._extract_json_object(raw)
            if not extracted:
                logger.warning("LLM returned non-JSON: %s", raw[:200])
                return []
            try:
                data = json.loads(extracted)
            except json.JSONDecodeError:
                logger.warning(
                    "LLM JSON extraction failed. Raw: %s", raw[:200]
                )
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
                    detector="ai.llm.openrouter",
                    confidence=0.8,
                    action_hint=ActionHint.MASK,
                    matched_text=span_text,
                )
            )
        return findings
