"""Checksum helpers for format-preserving generators.

Owner: ILY. Referenced by DOC-MST-20260418-003.
"""

from __future__ import annotations


def luhn_check_digit(digits_without_check: str) -> str:
    """Compute the Luhn check digit for a numeric string missing its last digit."""
    total = 0
    reverse = digits_without_check[::-1]
    for i, ch in enumerate(reverse):
        n = int(ch)
        if i % 2 == 0:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return str((10 - (total % 10)) % 10)


def iban_fr_check_digits(bban: str) -> str:
    """Compute the FR IBAN check digits for a 23-char BBAN (digits only)."""
    # IBAN MOD-97: move 'FR00' to end, convert letters to numbers (F=15, R=27),
    # then compute 98 - (num mod 97).
    rearranged = bban + "FR00"
    converted = "".join(
        str(ord(c) - 55) if c.isalpha() else c for c in rearranged
    )
    remainder = int(converted) % 97
    check = 98 - remainder
    return f"{check:02d}"
