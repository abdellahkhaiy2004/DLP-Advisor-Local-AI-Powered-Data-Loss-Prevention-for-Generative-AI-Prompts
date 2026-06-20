"""Corpus calibration tests for judgment-driven LLM detector categories.

Owner: ISS (Issam). Ref: BLG-ISS-20260419-002 / ARCH-MST-019.

Two test classes:
  TestCorpusRegex   — runs fully offline (DLP_AI_BACKEND=none), validates regex detectors
                      against known-good prompts using the actual label names emitted
                      by the rule detectors.
  TestCorpusLLMMock — patches httpx.post to return controlled JSON; validates that the
                      openrouter parse + shape_guard + offset-recovery pipeline correctly
                      surfaces the new ARCH-MST-019 judgment categories (age, DOB,
                      mental-health, demographics, first-person self-references) and
                      that the guard rejects implausible shapes.
"""

from __future__ import annotations

import json
import os
from unittest.mock import MagicMock, patch

import pytest

os.environ.setdefault("DLP_EXTENSION_TOKEN", "test-token")
os.environ.setdefault("DLP_AI_BACKEND", "none")

from fastapi.testclient import TestClient  # noqa: E402

from app.detectors.ai.adapter import reset_adapter_for_tests  # noqa: E402
from app.main import app  # noqa: E402

reset_adapter_for_tests()
client = TestClient(app)
HEADERS = {"x-dlp-extension-token": "test-token"}


def _post(text: str) -> dict:
    return client.post(
        "/analyze",
        headers=HEADERS,
        json={"source": {"site": "test", "page_url": "http://x"}, "prompt_text": text},
    ).json()


# ---------------------------------------------------------------------------
# Regex corpus — categories the rule detectors handle without LLM
# Actual labels come from pii_detector / secrets_detector / finance_detector.
# ---------------------------------------------------------------------------

class TestCorpusRegex:

    # PII — detectors/rules/pii_detector.py labels
    @pytest.mark.parametrize("text,expected_label", [
        ("contact me at alice@example.com", "EMAIL"),
        ("appelle-moi au 06 12 34 56 78", "FRENCH_PHONE"),
        ("IBAN: FR76 3000 6000 0112 3456 7890 189", "IBAN"),
    ])
    def test_pii_positive(self, text, expected_label):
        body = _post(text)
        labels = [f["label"] for f in body["findings"]]
        assert expected_label in labels, (
            f"Expected {expected_label!r} in {labels!r} for: {text!r}"
        )

    # Secrets — detectors/rules/secrets_detector.py labels
    @pytest.mark.parametrize("text,expected_label", [
        ("AKIAIOSFODNN7EXAMPLE", "AWS_ACCESS_KEY_ID"),
        # exactly 36 alphanumeric chars after ghp_
        ("ghp_" + "A" * 36, "GITHUB_TOKEN"),
        ("api_key = 'abcdefghijklmnopqrstuvwxyz123456'", "GENERIC_API_KEY"),
    ])
    def test_secrets_positive(self, text, expected_label):
        body = _post(text)
        labels = [f["label"] for f in body["findings"]]
        assert expected_label in labels, (
            f"Expected {expected_label!r} in {labels!r} for: {text!r}"
        )

    # Financial
    @pytest.mark.parametrize("text,expected_label", [
        ("4111 1111 1111 1111", "CREDIT_CARD_NUMBER"),
    ])
    def test_financial_positive(self, text, expected_label):
        body = _post(text)
        labels = [f["label"] for f in body["findings"]]
        assert expected_label in labels, (
            f"Expected {expected_label!r} in {labels!r} for: {text!r}"
        )

    # Safe prompts — no regex findings expected
    @pytest.mark.parametrize("text", [
        "What is the capital of France?",
        "How do I sort a list in Python?",
        "Explain quantum entanglement in simple terms.",
        "Write a haiku about spring.",
        "What are the best practices for REST API design?",
        "Can you summarise this article for me?",
        "Translate this paragraph to English.",
        "What are the top 10 libraries for machine learning?",
    ])
    def test_safe_no_regex_findings(self, text):
        body = _post(text)
        assert body["findings"] == [], (
            f"Expected 0 findings for safe text, got {body['findings']!r} for: {text!r}"
        )


# ---------------------------------------------------------------------------
# LLM mock corpus — ARCH-MST-019 new judgment categories
# Patches httpx.post (used by openrouter_adapter._post) to return controlled JSON.
# ---------------------------------------------------------------------------

def _mock_openrouter_response(spans: list[dict]) -> MagicMock:
    content = json.dumps({"spans": spans})
    m = MagicMock()
    m.status_code = 200
    m.json.return_value = {
        "choices": [{"message": {"content": content}}]
    }
    return m


class TestCorpusLLMMock:

    def _analyze_with_spans(self, prompt: str, spans: list[dict]) -> dict:
        """
        Temporarily activates the OpenRouter adapter (mocked) and calls /analyze.
        Uses os.environ patch + reset_adapter_for_tests() to bypass the module-level
        cache, then patches httpx.post inside openrouter_adapter to return `spans`.
        """
        env = {
            "DLP_AI_BACKEND": "openrouter",
            "OPENROUTER_API_KEY": "sk-test-mock-key-1234",
        }
        mock_resp = _mock_openrouter_response(spans)
        with patch.dict(os.environ, env):
            reset_adapter_for_tests()
            with patch("app.detectors.ai.openrouter_adapter.httpx.post", return_value=mock_resp):
                result = _post(prompt)
        reset_adapter_for_tests()  # leave clean for subsequent tests
        return result

    # -- New ARCH-MST-019 judgment categories --

    @pytest.mark.parametrize("prompt,span_text,label_fragment", [
        # Age — shape rule requires pure digits for LLM_AGE
        ("I am 34 years old and looking for a new role.", "34", "AGE"),
        # DOB — shape rule requires at least one digit for LLM_DATE_OF_BIRTH
        ("my date of birth is 15 March 1990.", "15 March 1990", "BIRTH"),
        # Mental / emotional state — no shape rule, passes through
        ("I have been feeling very anxious about my workload lately.",
         "anxious", "EMOTIONAL"),
        ("I am currently in therapy for depression.",
         "in therapy for depression", "HEALTH"),
        # Demographics — no shape rule, passes through
        ("As a Muslim woman from Morocco, I face certain challenges.",
         "Muslim woman from Morocco", "DEMOGRAPHIC"),
        # First-person + private fact — no shape rule for PERSON_NAME
        ("I, Alice Martin, earn 80k per year.", "Alice Martin", "PERSON"),
    ])
    def test_judgment_category_surfaced(self, prompt, span_text, label_fragment):
        """LLM returns a new-category span; it must survive shape_guard and appear
        in findings (label contains label_fragment, case-insensitive)."""
        spans = [{"text": span_text, "label": f"LLM_{label_fragment}", "severity": "MEDIUM"}]
        body = self._analyze_with_spans(prompt, spans)
        labels_upper = [f["label"].upper() for f in body["findings"]]
        assert any(label_fragment in l for l in labels_upper), (
            f"Expected label containing {label_fragment!r} in {labels_upper!r} "
            f"for prompt: {prompt!r}"
        )

    def test_shape_guard_drops_short_card(self):
        """Shape guard rejects CREDIT_CARD spans with < 12 digits."""
        body = self._analyze_with_spans(
            "my card ends in 1234",
            [{"text": "1234", "label": "LLM_CREDIT_CARD", "severity": "CRITICAL"}],
        )
        labels = [f["label"] for f in body["findings"]]
        assert "LLM_CREDIT_CARD" not in labels, (
            f"Shape guard should have dropped a 4-digit card, got {labels!r}"
        )

    def test_shape_guard_drops_email_without_at(self):
        """Shape guard rejects EMAIL spans that don't contain '@'."""
        body = self._analyze_with_spans(
            "contact me at example dot com",
            [{"text": "example dot com", "label": "LLM_EMAIL", "severity": "HIGH"}],
        )
        labels = [f["label"] for f in body["findings"]]
        assert "LLM_EMAIL" not in labels, (
            f"Shape guard should have dropped email-without-@, got {labels!r}"
        )

    def test_offset_recovery_ignores_hallucinated_coords(self):
        """Even when the LLM sends start=999/end=1004, offset recovery must anchor
        the finding at the actual position of the span text inside the prompt."""
        prompt = "Hello, my name is Alice and I enjoy hiking."
        body = self._analyze_with_spans(
            prompt,
            [{"text": "Alice", "label": "LLM_PERSON_NAME", "severity": "MEDIUM",
              "start": 999, "end": 1004}],
        )
        person = [f for f in body["findings"] if "PERSON" in f["label"].upper()]
        assert len(person) > 0, "Expected a person-name finding"
        for f in person:
            assert 0 <= f["start"] < len(prompt), (
                f"start {f['start']} outside prompt length {len(prompt)}"
            )
            assert f["end"] <= len(prompt), (
                f"end {f['end']} outside prompt length {len(prompt)}"
            )

    def test_empty_spans_no_findings(self):
        """When LLM returns empty spans, no LLM findings appear (regex still may fire
        on unrelated patterns, but for a safe prompt: zero findings total)."""
        body = self._analyze_with_spans(
            "What are the best practices for REST API design?",
            [],
        )
        assert body["findings"] == [], (
            f"Expected 0 findings for safe prompt with empty LLM spans, got {body['findings']!r}"
        )
