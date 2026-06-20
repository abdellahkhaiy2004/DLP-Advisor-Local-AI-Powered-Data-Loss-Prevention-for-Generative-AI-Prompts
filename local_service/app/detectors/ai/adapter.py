"""AI adapter — NullAdapter (default) + optional spaCy NER if installed.

Owner: ILY
Degrades gracefully when spaCy is missing: service reports state=DEGRADED.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import List, Optional

from app.models.contracts import ActionHint, Finding, SensitiveCategory, Severity

logger = logging.getLogger(__name__)


class BaseAIAdapter(ABC):
    @abstractmethod
    def is_available(self) -> bool: ...

    @abstractmethod
    def detect(self, text: str) -> List[Finding]: ...


class NullAIAdapter(BaseAIAdapter):
    def is_available(self) -> bool:
        return False

    def detect(self, text: str) -> List[Finding]:
        return []


class SpacyNERAdapter(BaseAIAdapter):
    _ENTITY_MAP = {
        "PERSON": (SensitiveCategory.PII, Severity.MEDIUM, ActionHint.MASK),
        "GPE": (SensitiveCategory.PII, Severity.LOW, ActionHint.MASK),
        "LOC": (SensitiveCategory.PII, Severity.LOW, ActionHint.MASK),
        "ORG": (SensitiveCategory.INTERNAL_PROJECT_REFERENCE, Severity.LOW, ActionHint.MASK),
        "MONEY": (SensitiveCategory.FINANCIAL, Severity.MEDIUM, ActionHint.MASK),
    }

    def __init__(self) -> None:
        self._nlp = None
        try:
            import spacy  # type: ignore

            self._nlp = spacy.load("en_core_web_sm")
            logger.info("spaCy en_core_web_sm loaded.")
        except Exception as exc:
            logger.warning("spaCy unavailable: %s", exc)
            self._nlp = None

    def is_available(self) -> bool:
        return self._nlp is not None

    def detect(self, text: str) -> List[Finding]:
        if self._nlp is None:
            return []
        findings: List[Finding] = []
        try:
            doc = self._nlp(text)
        except Exception as exc:
            logger.warning("spaCy inference error: %s", exc)
            return []
        for ent in doc.ents:
            mapping = self._ENTITY_MAP.get(ent.label_)
            if mapping is None:
                continue
            category, severity, action = mapping
            findings.append(
                Finding(
                    category=category,
                    label=f"NER_{ent.label_}",
                    severity=severity,
                    start=ent.start_char,
                    end=ent.end_char,
                    detector="ai.spacy_ner",
                    confidence=0.75,
                    action_hint=action,
                    matched_text=ent.text,
                )
            )
        return findings


_adapter: Optional[BaseAIAdapter] = None


def get_adapter() -> BaseAIAdapter:
    """Resolve the active AI backend.

    Priority under `auto`: OpenRouter (cloud) > Ollama (local) > spaCy NER > Null.
    OpenRouter is tried first per ARCH-MST-018; it silently falls through to
    Ollama when `OPENROUTER_API_KEY` is unset, preserving the local-first path
    from ARCH-MST-017.

    Controlled by env var `DLP_AI_BACKEND` (auto|openrouter|ollama|spacy|none).
    """
    global _adapter
    if _adapter is not None:
        return _adapter

    import os

    preference = os.environ.get("DLP_AI_BACKEND", "auto").lower()

    def try_openrouter() -> Optional[BaseAIAdapter]:
        try:
            from app.detectors.ai.openrouter_adapter import OpenRouterLLMAdapter

            cand = OpenRouterLLMAdapter()
            return cand if cand.is_available() else None
        except Exception as exc:
            logger.warning("OpenRouter adapter unavailable: %s", exc)
            return None

    def try_ollama() -> Optional[BaseAIAdapter]:
        try:
            from app.detectors.ai.llm_adapter import OllamaLLMAdapter

            cand = OllamaLLMAdapter()
            return cand if cand.is_available() else None
        except Exception as exc:
            logger.warning("Ollama adapter unavailable: %s", exc)
            return None

    def try_spacy() -> Optional[BaseAIAdapter]:
        cand = SpacyNERAdapter()
        return cand if cand.is_available() else None

    if preference == "none":
        _adapter = NullAIAdapter()
    elif preference == "openrouter":
        _adapter = try_openrouter() or NullAIAdapter()
    elif preference == "ollama":
        _adapter = try_ollama() or NullAIAdapter()
    elif preference == "spacy":
        _adapter = try_spacy() or NullAIAdapter()
    else:  # auto
        _adapter = try_openrouter() or try_ollama() or try_spacy() or NullAIAdapter()

    return _adapter


def reset_adapter_for_tests() -> None:
    global _adapter
    _adapter = None
