"""LLM-based full-prompt reformulator.

Owner: ILY (runtime) + ABD (triggered from extension UX).

Unlike `synthetic.py` which returns a format-preserving replacement for a
single matched value (Bob -> John, sk_live_... -> sk_live_FAKE), this module
rewrites the entire prompt. Intent and context are preserved; every concrete
personal / confidential / identifying detail is replaced with neutral or
clearly-fictional equivalents. For code, variables, identifiers, string
literals, URLs and keys are all regenerated while the function is kept.

Backed by the same OpenRouter endpoint used by `openrouter_adapter.py`
(ARCH-MST-018). Returns (text, error) — on any failure the caller should
degrade gracefully.
"""

from __future__ import annotations

import logging
import os
from typing import Optional, Tuple

import httpx

logger = logging.getLogger(__name__)

_DEFAULT_BASE = "https://openrouter.ai/api/v1"
_DEFAULT_MODEL = "meta-llama/llama-3.3-70b-instruct:free"
_DEFAULT_TIMEOUT = float(os.environ.get("DLP_LLM_TIMEOUT", "45"))

_SYSTEM_PROMPT = (
    "You are a privacy-preserving prompt reformulator. Rewrite the user's "
    "prompt so that NO personal, identifying, confidential, proprietary, or "
    "otherwise sensitive data remains, while preserving the original INTENT "
    "and CONTEXT as faithfully as possible. "
    "Rules: "
    "(1) Keep the user's goal, task, question, tone and language intact "
    "(French stays French, English stays English). "
    "(2) Replace every concrete personal detail (names, emails, phones, "
    "addresses, ages, demographics, health, feelings tied to specific "
    "people) with generic or clearly-fictional neutral equivalents. "
    "(3) Replace every secret (API keys, passwords, tokens, OAuth/JWT, "
    "private keys, connection strings, SSH keys) with clearly-fake "
    "placeholders of the same kind (e.g. sk_live_EXAMPLEFAKEKEY123). "
    "(4) Replace every real-world identifier (company names, client names, "
    "internal project/product code names, hostnames, internal URLs, IPs) "
    "with generic equivalents (example.com, AcmeCorp, ProjectX, 10.0.0.1). "
    "(5) If the prompt contains CODE: rewrite the code so it still performs "
    "the SAME function with the SAME public signature, but change every "
    "variable name, helper name, string literal, URL, endpoint, and key. "
    "Use placeholders like API_KEY, https://api.example.com. The rewritten "
    "code must stay syntactically valid in the same language. "
    "(6) Replace financial numbers with neutral round figures of the same "
    "order of magnitude. "
    "(7) Preserve approximate length and structure — do not collapse a long "
    "prompt into one sentence. "
    "(8) Do NOT add a preamble like 'Here is the rewritten prompt'. Do NOT "
    "wrap the answer in quotes or in ```markdown``` fences. Do NOT add an "
    "explanation. Output ONLY the rewritten prompt text, exactly as the "
    "user should send it."
)


def is_available() -> bool:
    return bool(os.environ.get("OPENROUTER_API_KEY"))


def _strip_fences(s: str) -> str:
    s = s.strip()
    if s.startswith("```"):
        # remove opening fence line
        nl = s.find("\n")
        if nl != -1:
            s = s[nl + 1 :]
        if s.endswith("```"):
            s = s[:-3]
    return s.strip()


def reformulate(prompt_text: str) -> Tuple[Optional[str], Optional[str]]:
    """Return (reformulated_text, error). Exactly one is None on success/failure."""
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        return None, "LLM backend unavailable (OPENROUTER_API_KEY not set)"

    base_url = (
        os.environ.get("DLP_OPENROUTER_BASE_URL") or _DEFAULT_BASE
    ).rstrip("/")
    model = os.environ.get("DLP_OPENROUTER_MODEL") or _DEFAULT_MODEL

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    referer = os.environ.get("DLP_OPENROUTER_REFERER")
    if referer:
        headers["HTTP-Referer"] = referer
    title = os.environ.get("DLP_OPENROUTER_TITLE")
    if title:
        headers["X-Title"] = title

    payload = {
        "model": model,
        "temperature": 0.4,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": prompt_text},
        ],
    }
    try:
        r = httpx.post(
            f"{base_url}/chat/completions",
            json=payload,
            headers=headers,
            timeout=_DEFAULT_TIMEOUT,
        )
        if r.status_code >= 400:
            logger.warning(
                "Reformulator OpenRouter HTTP %s: %s", r.status_code, r.text[:300]
            )
            return None, f"LLM HTTP {r.status_code}"
        data = r.json()
        content = (
            data.get("choices", [{}])[0].get("message", {}).get("content", "")
        )
        if not content:
            return None, "LLM returned empty content"
        cleaned = _strip_fences(content)
        if not cleaned:
            return None, "LLM returned only whitespace"
        return cleaned, None
    except httpx.TimeoutException:
        return None, "LLM timeout"
    except Exception as exc:
        logger.warning("Reformulator error: %s", exc)
        return None, f"LLM error: {exc}"
