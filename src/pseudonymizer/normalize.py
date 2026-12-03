"""Text normalization and an offset-preserving tokenizer.

Every detector works on the original text so that spans always point at the
exact characters that must be replaced. Normalization (accent stripping and
case folding) is only applied to token *values* used for dictionary lookups.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

__all__ = [
    "SEPARATOR_GAP",
    "Token",
    "fold",
    "gap_is_separator",
    "is_capitalized",
    "sentence_start",
    "tokenize",
]

# Letters (any script), optionally joined by an apostrophe: "D'Esterval", "O'Neill".
# A lone comma is also a token so that "Surname1 Surname2, Name" can be matched.
_TOKEN_RE = re.compile(r"[^\W\d_]+(?:['\N{RIGHT SINGLE QUOTATION MARK}][^\W\d_]+)*|,")

# Characters allowed between two tokens of the same name: spaces, tabs, line
# breaks (names split across lines) and hyphens (compound surnames).
SEPARATOR_GAP = re.compile(r"[ \t\r\n\N{NO-BREAK SPACE}\-\N{HYPHEN}\N{NON-BREAKING HYPHEN}]*")

_SENTENCE_END_CHARS = frozenset(".!?:;\n\N{HORIZONTAL ELLIPSIS}")


@dataclass(frozen=True, slots=True)
class Token:
    """A token with its position in the original text and its folded form."""

    text: str
    start: int
    end: int
    norm: str


def fold(value: str) -> str:
    """Return an accent-free, case-folded form of ``value``.

    ``"Ávrel Peñaverd"`` becomes ``"avrel penaverd"``. Used for every comparison
    between text and roster entries.
    """
    decomposed = unicodedata.normalize("NFKD", value)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return stripped.casefold()


def tokenize(text: str) -> list[Token]:
    """Split ``text`` into word and comma tokens, keeping original offsets."""
    return [
        Token(text=m.group(0), start=m.start(), end=m.end(), norm=fold(m.group(0)))
        for m in _TOKEN_RE.finditer(text)
    ]


def is_capitalized(token: Token) -> bool:
    """True when the token starts with an uppercase letter."""
    return token.text[:1].isupper()


def sentence_start(text: str, start: int) -> bool:
    """True when position ``start`` begins a sentence (or the text)."""
    before = text[:start].rstrip(" \t\r\"'(-\N{LEFT-POINTING DOUBLE ANGLE QUOTATION MARK}")
    return not before or before[-1] in _SENTENCE_END_CHARS


def gap_is_separator(text: str, end: int, next_start: int) -> bool:
    """True when only name separators lie between two token positions."""
    return SEPARATOR_GAP.fullmatch(text, end, next_start) is not None
