"""Unit tests for the OpenRouter LLM adapter parse path.

Owner: ILY. We never call the live OpenRouter API in CI — tests exercise
the parse logic against synthetic chat-completion payloads and verify
`is_available()` gating on the API key env var.
"""

from __future__ import annotations

import json

import pytest

from app.detectors.ai.openrouter_adapter import OpenRouterLLMAdapter
from app.models.contracts import SensitiveCategory, Severity


def _adapter_with_key(monkeypatch: pytest.MonkeyPatch) -> OpenRouterLLMAdapter:
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    return OpenRouterLLMAdapter()


def test_parse_maps_substrings_to_offsets(monkeypatch: pytest.MonkeyPatch):
    adapter = _adapter_with_key(monkeypatch)
    prompt = "Hi, my name is Maxwell and I work on Project Sparrow."
    llm_output = json.dumps(
        {
            "spans": [
                {
                    "text": "Maxwell",
                    "label": "PERSON",
                    "severity": "MEDIUM",
                    "category": "PII",
                    "reason": "personal name",
                },
                {
                    "text": "Project Sparrow",
                    "label": "INTERNAL_PROJECT",
                    "severity": "HIGH",
                    "category": "INTERNAL_PROJECT_REFERENCE",
                    "reason": "internal codename",
                },
            ]
        }
    )
    findings = adapter._parse(prompt, llm_output)
    assert len(findings) == 2
    assert findings[0].matched_text == "Maxwell"
    assert prompt[findings[0].start : findings[0].end] == "Maxwell"
    assert findings[0].severity == Severity.MEDIUM
    assert findings[0].detector == "ai.llm.openrouter"
    assert findings[1].matched_text == "Project Sparrow"
    assert findings[1].category == SensitiveCategory.INTERNAL_PROJECT_REFERENCE
    assert findings[1].label == "LLM_INTERNAL_PROJECT"


def test_parse_drops_hallucinated_spans(monkeypatch: pytest.MonkeyPatch):
    adapter = _adapter_with_key(monkeypatch)
    prompt = "nothing sensitive here"
    llm_output = json.dumps(
        {"spans": [{"text": "totally-invented-string", "label": "X"}]}
    )
    assert adapter._parse(prompt, llm_output) == []


def test_parse_handles_non_json(monkeypatch: pytest.MonkeyPatch):
    adapter = _adapter_with_key(monkeypatch)
    assert adapter._parse("x", "not json at all") == []


def test_parse_empty_spans(monkeypatch: pytest.MonkeyPatch):
    adapter = _adapter_with_key(monkeypatch)
    assert adapter._parse("x", '{"spans": []}') == []


def test_is_available_requires_api_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert OpenRouterLLMAdapter().is_available() is False

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    assert OpenRouterLLMAdapter().is_available() is True
