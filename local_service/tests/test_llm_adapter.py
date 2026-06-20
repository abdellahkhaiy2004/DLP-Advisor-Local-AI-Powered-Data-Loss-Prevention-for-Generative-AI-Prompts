"""Unit tests for the LLM adapter parse path.

Owner: ILY. We don't spin up Ollama in CI — we only check that a synthetic
LLM response is mapped back to proper `Finding` objects with correct offsets.
"""

from __future__ import annotations

import json

from app.detectors.ai.llm_adapter import OllamaLLMAdapter
from app.models.contracts import SensitiveCategory, Severity


def test_parse_maps_substrings_to_offsets():
    adapter = OllamaLLMAdapter()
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
    assert findings[1].matched_text == "Project Sparrow"
    assert findings[1].category == SensitiveCategory.INTERNAL_PROJECT_REFERENCE
    assert findings[1].label == "LLM_INTERNAL_PROJECT"


def test_parse_drops_hallucinated_spans():
    adapter = OllamaLLMAdapter()
    prompt = "nothing sensitive here"
    llm_output = json.dumps(
        {"spans": [{"text": "totally-invented-string", "label": "X"}]}
    )
    assert adapter._parse(prompt, llm_output) == []


def test_parse_handles_non_json():
    adapter = OllamaLLMAdapter()
    assert adapter._parse("x", "not json at all") == []


def test_parse_empty_spans():
    adapter = OllamaLLMAdapter()
    assert adapter._parse("x", '{"spans": []}') == []
