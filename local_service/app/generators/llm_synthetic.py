"""LLM-backed synthetic value generator.

When `synthetic.generate()` has no deterministic generator for a label, this
module asks the active LLM adapter (OpenRouter or Ollama) to produce a fake,
format-preserving replacement.

Returns None on any failure so the caller can fall back to `[REDACTED_*]`.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Optional

import httpx

from app.detectors.ai.adapter import get_adapter

logger = logging.getLogger(__name__)

_TIMEOUT = float(os.environ.get("DLP_LLM_TIMEOUT", "30"))

_SYSTEM_PROMPT = (
    "You generate fake replacement values for a data-loss-prevention tool. "
    "Given a sensitive token the user typed and its label, return ONE "
    "realistic-looking but completely FAKE substitute that preserves the "
    "original's shape, length, character classes, and format. "
    "The output must be safe to paste in place of the original. "
    'Return ONLY JSON of this exact shape: {"value":"<fake>"}. '
    "No explanation, no markdown fences."
)


def generate_via_llm(label: str, matched: str) -> Optional[str]:
    adapter = get_adapter()
    cls_name = type(adapter).__name__
    if cls_name == "OpenRouterLLMAdapter":
        return _via_openrouter(adapter, label, matched)
    if cls_name == "OllamaLLMAdapter":
        return _via_ollama(adapter, label, matched)
    return None


def _user_msg(label: str, matched: str) -> str:
    return f'label="{label}"; original="{matched}"'


def _via_openrouter(adapter, label: str, matched: str) -> Optional[str]:
    payload = {
        "model": adapter.model,
        "temperature": 0.8,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": _user_msg(label, matched)},
        ],
    }
    try:
        r = adapter._post({**payload, "response_format": {"type": "json_object"}})
        if r.status_code == 400:
            r = adapter._post(payload)
        if r.status_code >= 400:
            logger.warning(
                "LLM-synth HTTP %s: %s", r.status_code, r.text[:200]
            )
            return None
        data = r.json()
        content = (
            data.get("choices", [{}])[0].get("message", {}).get("content", "")
        )
        return _extract_value(content)
    except Exception as exc:
        logger.warning("LLM-synth (OpenRouter) error: %s", exc)
        return None


def _via_ollama(adapter, label: str, matched: str) -> Optional[str]:
    payload = {
        "model": adapter.model,
        "format": "json",
        "stream": False,
        "options": {"temperature": 0.8},
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": _user_msg(label, matched)},
        ],
    }
    try:
        r = httpx.post(
            f"{adapter.base_url}/api/chat", json=payload, timeout=_TIMEOUT
        )
        r.raise_for_status()
        content = r.json().get("message", {}).get("content", "")
        return _extract_value(content)
    except Exception as exc:
        logger.warning("LLM-synth (Ollama) error: %s", exc)
        return None


def _extract_value(content: str) -> Optional[str]:
    raw = (content or "").strip()
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        fence = re.search(
            r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.DOTALL | re.IGNORECASE
        )
        brace = re.search(r"\{.*\}", raw, re.DOTALL)
        snippet = (fence.group(1) if fence else (brace.group(0) if brace else None))
        if not snippet:
            return None
        try:
            data = json.loads(snippet)
        except json.JSONDecodeError:
            return None
    value = data.get("value") if isinstance(data, dict) else None
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None
