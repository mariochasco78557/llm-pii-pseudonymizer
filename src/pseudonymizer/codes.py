"""Code formats, input escaping and tolerant code parsing.

Codes look like ``[STUDENT_A07]`` or ``[EMAIL_03]``. They are readable, short,
stable across requests (the vault stores the allocation) and easy for a model
to copy verbatim. Models do not always copy verbatim, so parsing tolerates
case changes, spaces, a hyphen instead of the underscore, missing brackets and
dropped leading zeros.

Code-like tokens already present in the *input* are escaped to
``[[literal:STUDENT_A07]]`` so they can never be restored into a real name.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from pseudonymizer.normalize import fold
from pseudonymizer.spans import EntityType, Span, Tier

__all__ = [
    "LITERAL_RE",
    "ParsedCode",
    "find_code_like",
    "format_code",
    "iter_codes",
    "literal_token",
    "surface_key",
]

#: Letter inside person codes, so "[STUDENT_A07]" and "[GUARDIAN_G03]" read differently.
PERSON_LETTER: dict[EntityType, str] = {
    EntityType.STUDENT: "A",
    EntityType.GUARDIAN: "G",
    EntityType.STAFF: "T",
    EntityType.PERSON: "P",
}

_TYPES = "|".join(t.value for t in EntityType)
# Bracketed form, tolerant: "[STUDENT_A07]", "[ student-a7 ]", "[Student A07]".
_BRACKETED = rf"\[\s*(?P<bt>{_TYPES})[_\- ](?P<bl>[A-Z])?(?P<bn>\d{{1,4}})\s*\]"
# Bare form, strict on case: "STUDENT_A07" (models sometimes drop brackets).
_BARE = rf"(?<![\w:\[])(?P<ut>{_TYPES})_(?P<ul>[A-Z])?(?P<un>\d{{1,4}})(?![\w\]])"
CODE_RE = re.compile(rf"(?i:{_BRACKETED})|{_BARE}")
LITERAL_RE = re.compile(rf"\[\[literal:(?P<code>(?:{_TYPES})_[A-Z]?\d{{1,4}})\]\]")


@dataclass(frozen=True, slots=True)
class ParsedCode:
    """A code found in text, normalized to its canonical form."""

    canonical: str
    start: int
    end: int


def format_code(entity_type: EntityType, number: int) -> str:
    """Return the canonical code, e.g. ``format_code(STUDENT, 7) == "[STUDENT_A07]"``."""
    letter = PERSON_LETTER.get(entity_type, "")
    return f"[{entity_type.value}_{letter}{number:02d}]"


def _canonical(type_name: str, letter: str | None, number: str) -> str:
    etype = EntityType(type_name.upper())
    expected = PERSON_LETTER.get(etype, "")
    if (letter or "").upper() != expected:
        # Keep unexpected shapes as-is so they never collide with a real code.
        return f"[{etype.value}_{(letter or '').upper()}{int(number):02d}?]"
    return format_code(etype, int(number))


def iter_codes(text: str) -> list[ParsedCode]:
    """Find every code-like token in ``text`` (tolerant parsing)."""
    found: list[ParsedCode] = []
    for m in CODE_RE.finditer(text):
        if m.group("bt"):
            canonical = _canonical(m.group("bt"), m.group("bl"), m.group("bn"))
        else:
            canonical = _canonical(m.group("ut"), m.group("ul"), m.group("un"))
        found.append(ParsedCode(canonical, m.start(), m.end()))
    return found


def find_code_like(text: str) -> list[Span]:
    """Return literal spans for code-like tokens typed into the input."""
    return [
        Span(c.start, c.end, None, Tier.LITERAL, key=c.canonical, source="literal") for c in iter_codes(text)
    ]


def literal_token(canonical: str) -> str:
    """Escaped, non-restorable rendering of a code that came from the input."""
    inner = canonical.strip("[]").rstrip("?")
    return f"[[literal:{inner}]]"


def surface_key(entity_type: EntityType, surface: str) -> str:
    """Stable vault key for a non-roster entity, derived from its surface.

    Formatting differences do not create new codes: ``600 00 00 01`` and
    ``+34 600-000-001`` share a key, as do ``Tavren`` and ``TAVREN``.
    """
    family = entity_type.family.value
    if entity_type in (EntityType.PHONE,):
        digits = re.sub(r"\D", "", surface)
        if len(digits) > 9 and digits.startswith(("34", "0034")):
            digits = digits[-9:]
        return f"{family}:{digits}"
    if entity_type in (EntityType.ID, EntityType.IBAN, EntityType.CARD):
        return f"{family}:{re.sub(r'[^0-9A-Za-z]', '', surface).upper()}"
    if entity_type in (EntityType.EMAIL, EntityType.URL):
        return f"{family}:{surface.strip().lower()}"
    return f"{family}:{' '.join(fold(surface).replace('-', ' ').split())}"
