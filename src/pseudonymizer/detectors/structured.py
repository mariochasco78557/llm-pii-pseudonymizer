"""Regex detectors for structured identifiers, with checksum validators.

Checksums are *reported* in ``Span.meta`` and never used to skip a match:
a DNI with a typo in its control letter still identifies a person (ADR 0002).
The only exception is payment cards, where the Luhn check is what separates a
card number from any other long number.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from pseudonymizer.spans import EntityType, Span, Tier

__all__ = [
    "StructuredDetector",
    "dni_checksum_ok",
    "iban_checksum_ok",
    "luhn_ok",
    "nie_checksum_ok",
]

_DNI_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"
_SEP = r"[ .\-]?"

EMAIL_RE = re.compile(
    r"(?<![\w.%+\-])[\w%+\-](?:[\w.%+\-]*[\w%+\-])?"
    r"@[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?)*"
    r"\.[A-Za-z]{2,}"
)
URL_RE = re.compile(r"(?<![\w@])(?:https?://|www\.)[^\s<>\"'()\[\]{}]+", re.IGNORECASE)
PHONE_RE = re.compile(r"(?<![\w+])(?:\(?(?:\+|00)[ ]?34\)?[ .\-]?)?[6789]\d{2}(?:" + _SEP + r"\d){6}(?![\w])")
DNI_RE = re.compile(r"(?<![\w.])(?:\d{8}|\d{1,2}\.\d{3}\.\d{3})[ \-]?[A-Za-z](?![\w])")
NIE_RE = re.compile(r"(?<![\w])[XYZxyz][ \-]?\d{7}[ \-]?[A-Za-z](?![\w])")
IBAN_RE = re.compile(r"(?<![\w])ES\d{2}(?:[ \-]?\d){20}(?![\d])", re.IGNORECASE)
CCC_RE = re.compile(r"(?<![\w])\d{4}[ \-]?\d{4}[ \-]?\d{2}[ \-]?\d{10}(?![\d])")
CARD_RE = re.compile(r"(?<![\w])(?:(?:\d{4}[ \-]?){3}\d{1,7}|\d{13,19})(?![\d])")

_TRAILING_PUNCT = ".,;:!?"


def _digits(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())


def dni_checksum_ok(value: str) -> bool:
    """Validate a DNI (8 digits + control letter, mod 23)."""
    compact = re.sub(r"[ .\-]", "", value).upper()
    if len(compact) != 9 or not compact[:8].isdigit():
        return False
    return _DNI_LETTERS[int(compact[:8]) % 23] == compact[8]


def nie_checksum_ok(value: str) -> bool:
    """Validate a NIE (X/Y/Z + 7 digits + control letter)."""
    compact = re.sub(r"[ \-]", "", value).upper()
    if len(compact) != 9 or compact[0] not in "XYZ" or not compact[1:8].isdigit():
        return False
    number = int(str("XYZ".index(compact[0])) + compact[1:8])
    return _DNI_LETTERS[number % 23] == compact[8]


def iban_checksum_ok(value: str) -> bool:
    """Validate an IBAN with the ISO 13616 mod-97 rule."""
    compact = re.sub(r"[ \-]", "", value).upper()
    if len(compact) < 5:
        return False
    rearranged = compact[4:] + compact[:4]
    numeric = "".join(str(int(ch, 36)) for ch in rearranged)
    return int(numeric) % 97 == 1


def luhn_ok(value: str) -> bool:
    """Validate a card number with the Luhn algorithm."""
    digits = _digits(value)
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


@dataclass(frozen=True, slots=True)
class _Rule:
    pattern: re.Pattern[str]
    type: EntityType
    validator: Callable[[str], bool] | None = None
    require_valid: bool = False
    strip_trailing: bool = False


_RULES: tuple[_Rule, ...] = (
    _Rule(EMAIL_RE, EntityType.EMAIL),
    _Rule(URL_RE, EntityType.URL, strip_trailing=True),
    _Rule(IBAN_RE, EntityType.IBAN, iban_checksum_ok),
    _Rule(CCC_RE, EntityType.IBAN),
    _Rule(CARD_RE, EntityType.CARD, luhn_ok, require_valid=True),
    _Rule(DNI_RE, EntityType.ID, dni_checksum_ok),
    _Rule(NIE_RE, EntityType.ID, nie_checksum_ok),
    _Rule(PHONE_RE, EntityType.PHONE),
)


class StructuredDetector:
    """Emails, URLs, phones, DNI/NIE, IBAN/CCC and payment cards."""

    name = "structured"

    def detect(self, text: str) -> list[Span]:
        """Return every structured match; overlaps are resolved later."""
        found: list[Span] = []
        for rule in _RULES:
            for match in rule.pattern.finditer(text):
                start, end = match.start(), match.end()
                if rule.strip_trailing:
                    while end > start and text[end - 1] in _TRAILING_PUNCT:
                        end -= 1
                if end <= start:
                    continue
                meta: tuple[tuple[str, str], ...] = ()
                if rule.validator is not None:
                    valid = rule.validator(text[start:end])
                    if rule.require_valid and not valid:
                        continue
                    meta = (("checksum_valid", "true" if valid else "false"),)
                found.append(Span(start, end, rule.type, Tier.STRUCTURED, source=self.name, meta=meta))
        return found
