"""Smoke tests — boot + detect + replace path.

Owner: YSN (health/analyze), ILY (replace).
"""

from __future__ import annotations

import os

os.environ.setdefault("DLP_EXTENSION_TOKEN", "test-token")
# Keep tests offline: no Ollama probe, no spaCy model load.
os.environ.setdefault("DLP_AI_BACKEND", "none")

from fastapi.testclient import TestClient  # noqa: E402

from app.detectors.ai.adapter import reset_adapter_for_tests  # noqa: E402
from app.main import app  # noqa: E402

reset_adapter_for_tests()
client = TestClient(app)
HEADERS = {"x-dlp-extension-token": "test-token"}


def test_health_is_public():
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert "regex.pii" in body["detectors_loaded"]


def test_analyze_requires_token():
    r = client.post(
        "/analyze",
        json={
            "source": {"site": "test", "page_url": "http://x"},
            "prompt_text": "hello",
        },
    )
    assert r.status_code == 401


def test_analyze_detects_email():
    r = client.post(
        "/analyze",
        headers=HEADERS,
        json={
            "source": {"site": "test", "page_url": "http://x"},
            "prompt_text": "contact me at alice@example.com please",
        },
    )
    assert r.status_code == 200
    body = r.json()
    labels = [f["label"] for f in body["findings"]]
    assert "EMAIL" in labels
    assert body["risk_score"] > 0


def test_replace_preserves_email_shape():
    analyze = client.post(
        "/analyze",
        headers=HEADERS,
        json={
            "source": {"site": "test", "page_url": "http://x"},
            "prompt_text": "my mail is bob@corp.example",
        },
    ).json()
    r = client.post(
        "/replace",
        headers=HEADERS,
        json={
            "prompt_text": "my mail is bob@corp.example",
            "findings": analyze["findings"],
        },
    )
    assert r.status_code == 200
    replacements = r.json()["replacements"]
    assert replacements
    assert "@" in replacements[0]["synthetic_value"]
