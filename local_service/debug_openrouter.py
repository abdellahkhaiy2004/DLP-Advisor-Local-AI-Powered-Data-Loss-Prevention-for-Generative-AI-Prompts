#!/usr/bin/env python3
"""Live-probe OpenRouter to see exactly what the model is returning.

Why this exists: when the adapter silently returns [], the user has no way
to tell whether (a) the model rejected response_format, (b) wrapped its
JSON in markdown fences, (c) narrated instead of emitting JSON, or (d) the
API key / slug is wrong. This script prints every layer: HTTP status,
headers, raw content, parsed JSON, and recovered spans.

Usage:
    export OPENROUTER_API_KEY=sk-or-v1-...
    python3 debug_openrouter.py
    python3 debug_openrouter.py "My name is Alice and my email is a@b.com"
"""
from __future__ import annotations

import json
import os
import sys

import httpx

from app.detectors.ai.openrouter_adapter import OpenRouterLLMAdapter, _SYSTEM_PROMPT

DEFAULT_PROMPT = (
    "hi i am maxwell and I work on Project Sparrow, "
    "email alice@example.com, card 4111 1111 1111 1111"
)


def main() -> int:
    prompt = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PROMPT
    adapter = OpenRouterLLMAdapter()

    if not adapter.is_available():
        print("ERROR: OPENROUTER_API_KEY is not set in env")
        return 1

    print(f"Model       : {adapter.model}")
    print(f"Base URL    : {adapter.base_url}")
    print(f"Prompt      : {prompt!r}")
    print("-" * 72)

    payload = {
        "model": adapter.model,
        "temperature": 0.0,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "response_format": {"type": "json_object"},
    }

    try:
        r = httpx.post(
            f"{adapter.base_url}/chat/completions",
            json=payload,
            headers=adapter._headers(),
            timeout=30,
        )
    except Exception as exc:
        print(f"HTTP ERROR: {exc}")
        return 2

    print(f"HTTP {r.status_code}")

    if r.status_code == 400:
        print("-> model rejected response_format; retrying without it")
        payload.pop("response_format")
        r = httpx.post(
            f"{adapter.base_url}/chat/completions",
            json=payload,
            headers=adapter._headers(),
            timeout=30,
        )
        print(f"Retry HTTP {r.status_code}")

    if r.status_code >= 400:
        print("BODY:")
        print(r.text[:1000])
        return 3

    data = r.json()
    content = (
        data.get("choices", [{}])[0].get("message", {}).get("content", "")
    )
    print("-" * 72)
    print("RAW MODEL CONTENT:")
    print(content or "(empty)")
    print("-" * 72)

    extracted = OpenRouterLLMAdapter._extract_json_object(content)
    print(f"EXTRACTED JSON OBJECT: {extracted[:400] if extracted else '(none found)'}")
    print("-" * 72)

    try:
        parsed = json.loads(content)
        print("Direct json.loads: OK")
    except json.JSONDecodeError as e:
        print(f"Direct json.loads: FAIL ({e})")
        if extracted:
            try:
                parsed = json.loads(extracted)
                print("Extracted json.loads: OK")
            except json.JSONDecodeError as e2:
                print(f"Extracted json.loads: FAIL ({e2})")
                return 4
        else:
            return 4

    print("-" * 72)
    print("PARSED JSON:")
    print(json.dumps(parsed, indent=2)[:2000])
    print("-" * 72)

    findings = adapter._parse(prompt, content)
    print(f"RECOVERED FINDINGS: {len(findings)}")
    for f in findings:
        print(
            f"  [{f.start}:{f.end}] {f.label} "
            f"({f.severity.name}) -> {prompt[f.start:f.end]!r}"
        )
    return 0 if findings else 5


if __name__ == "__main__":
    sys.exit(main())
