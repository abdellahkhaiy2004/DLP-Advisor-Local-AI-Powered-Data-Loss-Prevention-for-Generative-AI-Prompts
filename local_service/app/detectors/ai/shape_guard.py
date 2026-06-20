"""Shape guard for LLM-emitted spans.

The model occasionally picks a descriptive English word ("card number", "the
email", "my password") instead of the actual value. The only job of this guard
is to stop those bare descriptor words from reaching the replacement generator,
where they would be turned into a random fake value.

It is deliberately RECALL-BIASED: the product is advisory and never blocks, so a
false positive is cheap (the user ignores it) while a missed sensitive value is
a real data-loss risk. We therefore let the LLM's judgment win and reject a span
only when, for a structured label, the text carries no value signal at all
(e.g. a digit-type label with zero digits, or an email label with no "@").

Unknown / free-form labels (HEALTH_CONDITION, INTERNAL_PROJECT, MENTAL_STATE,
ADDRESS, …) always pass through untouched — that is how the AI is allowed to
flag anything it considers sensitive, not just the shapes we anticipated.
"""

from __future__ import annotations

import re

_DIGIT = re.compile(r"\d")


def _has_digit(t: str) -> bool:
    return bool(_DIGIT.search(t))


# (label_keyword, predicate). The keyword is matched as a case-insensitive
# substring against the label emitted by the LLM — e.g. "CARD" matches CARD,
# CREDIT_CARD, CARD_NUMBER, CC_CARD. Predicates check only for a minimal value
# signal, never a strict format, so real-but-unusual values are kept.
_SHAPE_RULES = [
    # Anything whose value is fundamentally numeric: keep if it has any digit.
    # This rejects the bare words ("card number", "phone", "ssn") which have
    # none, while keeping short, partial, or malformed real values.
    ("CARD", _has_digit),
    ("CREDIT", _has_digit),
    ("DEBIT", _has_digit),
    ("IBAN", _has_digit),
    ("ACCOUNT", _has_digit),
    ("ROUTING", _has_digit),
    ("PHONE", _has_digit),
    ("SSN", _has_digit),
    ("NATIONAL_ID", _has_digit),
    ("TAX", _has_digit),
    ("PASSPORT", lambda t: bool(t.strip())),
    ("LICENCE", lambda t: bool(t.strip())),
    ("LICENSE", lambda t: bool(t.strip())),
    ("DATE_OF_BIRTH", _has_digit),
    ("DOB", _has_digit),
    ("BIRTH", _has_digit),
    ("AGE", _has_digit),
    ("SALARY", _has_digit),
    ("AMOUNT", _has_digit),
    ("MONEY", _has_digit),
    ("SIRET", _has_digit),
    ("SIREN", _has_digit),
    ("TVA", _has_digit),
    ("VAT", _has_digit),
    ("ZIP", _has_digit),
    ("POSTAL", _has_digit),
    # Structural signals that are cheap and unambiguous to verify.
    ("EMAIL", lambda t: "@" in t),
    ("JWT", lambda t: t.count(".") == 2),
    ("IP", lambda t: _has_digit(t) or ":" in t),
    # Secrets/keys: reject only the empty / whitespace case. Length floors were
    # dropped on purpose — short tokens are still secrets.
    ("API_KEY", lambda t: bool(t.strip())),
    ("TOKEN", lambda t: bool(t.strip())),
    ("SECRET", lambda t: bool(t.strip())),
    ("PASSWORD", lambda t: bool(t.strip())),
    ("PRIVATE_KEY", lambda t: bool(t.strip())),
]


def is_shape_plausible(label: str, matched_text: str) -> bool:
    if not matched_text or not matched_text.strip():
        return False
    lbl = (label or "").upper()
    for keyword, predicate in _SHAPE_RULES:
        if keyword in lbl:
            try:
                return bool(predicate(matched_text))
            except Exception:
                # On any predicate error, keep the finding (recall-biased).
                return True
    # Free-form / unanticipated labels always pass — the AI decides.
    return True
