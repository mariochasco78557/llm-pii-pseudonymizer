"""Person-name detection: roster trie, context triggers and a given-name gazetteer.

Three sources, in decreasing order of confidence:

1. **Roster trie.** Longest match over normalized tokens. A full match on exactly
   one person yields that person's role and a ``roster:<id>`` key. A partial
   match (first name only, surnames only, or a form shared by several people)
   yields a generic ``PERSON`` and never asserts *which* person it is.
2. **Context triggers.** ``soy``, ``me llamo``, ``la madre de``, ``Sra.``, a
   signature after ``Un saludo``... followed by 1-4 capitalized tokens.
3. **Gazetteer.** A capitalized given name, extended over the capitalized
   surnames that follow it on the same line. The bundled list is stored as
   salted hashes, so the repository holds no plaintext list of real names.

Names that are also everyday words (``Blanca``) are guarded:
they need a capital letter away from a sentence start, or a neighbouring
surname or trigger.
"""

from __future__ import annotations

import hashlib
import itertools
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources

from pseudonymizer.normalize import (
    Token,
    fold,
    gap_is_separator,
    is_capitalized,
    sentence_start,
    tokenize,
)
from pseudonymizer.roster import PARTICLES, Roster
from pseudonymizer.spans import EntityType, Span, Tier

__all__ = ["NameDetector", "build_gazetteer", "is_common_word_name", "load_gazetteer", "name_hash"]

_SALT = b"llm-pii-pseudonymizer/gazetteer/v1:"

# Trigger phrases (folded token sequences) that introduce a name right after them.
_INLINE_TRIGGERS: tuple[tuple[str, ...], ...] = (
    ("me", "llamo"), ("soy",), ("mi", "hijo"), ("mi", "hija"), ("el", "alumno"),
    ("la", "alumna"), ("alumno",), ("alumna",), ("hijo",), ("hija",), ("hermano",),
    ("hermana",), ("sr",), ("sra",), ("srta",), ("d",), ("dna",), ("don",), ("dona",),
    ("madre", "de"), ("padre", "de"), ("abuela", "de"), ("abuelo", "de"), ("tutor",),
    ("tutora",), ("profesor",), ("profesora",), ("companero",), ("companera",),
)  # fmt: skip
# Closings whose *next line* is a signature.
_SIGNATURE_TRIGGERS: tuple[tuple[str, ...], ...] = (
    ("atentamente",), ("un", "saludo"), ("saludos",), ("un", "abrazo"), ("cordialmente",),
    ("gracias",), ("muchas", "gracias"),
)  # fmt: skip

_ABBREVIATIONS = frozenset({("sr",), ("sra",), ("srta",), ("d",), ("dna",)})

_GROUP_MARKS = frozenset("0123456789\N{MASCULINE ORDINAL INDICATOR}\N{FEMININE ORDINAL INDICATOR}")
_TRIGGER_GAP = re.compile(r"[ \t.:,]*")
_INLINE_GAP = re.compile(r"[ \t\-]*")
_SIGNATURE_GAP = re.compile(r"[ \t.,:;!]*\r?\n[ \t]*")
_LINE_TAIL = re.compile(r"[ \t.,;]*(?:\r?\n|$)")
_MAX_RULE_TOKENS = 4


def name_hash(folded: str) -> str:
    """Salted SHA-256 prefix of a folded given name, as stored in the gazetteer file."""
    return hashlib.sha256(_SALT + folded.encode("utf-8")).hexdigest()[:16]


def build_gazetteer(names: Iterable[str]) -> frozenset[str]:
    """Hash plaintext names (any case or accents) into a gazetteer set."""
    return frozenset(name_hash(fold(n)) for n in names)


@lru_cache(maxsize=1)
def _bundled() -> tuple[frozenset[str], frozenset[str]]:
    data = resources.files("pseudonymizer").joinpath("data/gazetteer.sha256")
    names: set[str] = set()
    common: set[str] = set()
    for line in data.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        digest, _, flag = line.partition(" ")
        names.add(digest)
        if flag.strip() == "c":
            common.add(digest)
    return frozenset(names), frozenset(common)


def load_gazetteer() -> frozenset[str]:
    """Hashes of the bundled common given names."""
    return _bundled()[0]


def is_common_word_name(folded: str) -> bool:
    """True for given names that are also everyday words (``blanca``)."""
    return name_hash(folded) in _bundled()[1]


@dataclass(slots=True)
class _Node:
    children: dict[str, _Node] = field(default_factory=dict)
    full: set[str] = field(default_factory=set)
    partial: set[str] = field(default_factory=set)


def _build_trie(roster: Roster) -> _Node:
    root = _Node()
    for variant in roster.variants():
        node = root
        for tok in variant.tokens:
            node = node.children.setdefault(tok, _Node())
        (node.full if variant.full else node.partial).add(variant.person_id)
    return root


def _match_trigger(
    tokens: list[Token], i: int, triggers: tuple[tuple[str, ...], ...], text: str
) -> tuple[str, ...] | None:
    """Return the trigger that ends right before token ``i``, if any."""
    for trig in triggers:
        n = len(trig)
        if i - n < 0:
            continue
        window = tokens[i - n : i]
        if tuple(t.norm for t in window) != trig:
            continue
        if trig in _ABBREVIATIONS and not (
            is_capitalized(window[0])
            and text.startswith(".", window[0].end)
            and text[: window[0].start].rstrip(" ")[-1:] not in _GROUP_MARKS
        ):
            continue  # "D." and "Sra." only count as titles, not as the group in "2º D."
        pairs = itertools.pairwise(window)
        if all(_TRIGGER_GAP.fullmatch(text, a.end, b.start) for a, b in pairs):
            return trig
    return None


class NameDetector:
    """Detect person names with a roster, triggers and a gazetteer."""

    name = "names"

    def __init__(self, roster: Roster | None = None, gazetteer: frozenset[str] | None = None) -> None:
        self._roster = roster or Roster()
        self._trie = _build_trie(self._roster)
        self._surnames = self._roster.surname_tokens()
        self._gazetteer = load_gazetteer() if gazetteer is None else gazetteer

    def detect(self, text: str) -> list[Span]:
        """Return roster, trigger and gazetteer spans (overlaps resolved later)."""
        tokens = tokenize(text)
        spans = self._roster_spans(text, tokens)
        spans += self._trigger_spans(text, tokens)
        spans += self._gazetteer_spans(text, tokens)
        return spans

    # -- roster -------------------------------------------------------------------------

    def _roster_spans(self, text: str, tokens: list[Token]) -> list[Span]:
        spans: list[Span] = []
        i = 0
        while i < len(tokens):
            node, j, best = self._trie, i, None
            while j < len(tokens):
                if j > i and not gap_is_separator(text, tokens[j - 1].end, tokens[j].start):
                    break
                child = node.children.get(tokens[j].norm)
                if child is None:
                    break
                node = child
                if node.full or node.partial:
                    best = (j, node)
                j += 1
            if best is None:
                i += 1
                continue
            end_idx, hit = best
            if end_idx == i and not self._single_token_ok(text, tokens, i):
                i += 1
                continue
            start, end = tokens[i].start, tokens[end_idx].end
            people = hit.full | hit.partial
            if len(hit.full) == 1 and len(people) == 1:
                (pid,) = tuple(hit.full)
                person = self._roster.get(pid)
                assert person is not None
                spans.append(
                    Span(start, end, person.role.entity_type, Tier.ROSTER, f"roster:{pid}", "roster")
                )
            else:
                spans.append(Span(start, end, EntityType.PERSON, Tier.RULE_PERSON, None, "roster"))
            i = end_idx + 1
        return spans

    def _single_token_ok(self, text: str, tokens: list[Token], i: int) -> bool:
        """Apply the common-word guard to a one-token roster match."""
        tok = tokens[i]
        if not is_common_word_name(tok.norm):
            return True
        if not is_capitalized(tok):
            return False
        if not sentence_start(text, tok.start):
            return True
        return self._next_is_surname(text, tokens, i) or (
            _match_trigger(tokens, i, _INLINE_TRIGGERS, text) is not None
        )

    def _next_is_surname(self, text: str, tokens: list[Token], i: int) -> bool:
        if i + 1 >= len(tokens):
            return False
        nxt = tokens[i + 1]
        return (
            is_capitalized(nxt)
            and gap_is_separator(text, tokens[i].end, nxt.start)
            and nxt.norm in self._surnames
        )

    # -- context triggers --------------------------------------------------------------

    def _trigger_spans(self, text: str, tokens: list[Token]) -> list[Span]:
        spans: list[Span] = []
        for i in range(1, len(tokens)):
            if _match_trigger(tokens, i, _INLINE_TRIGGERS, text) is not None:
                if not _TRIGGER_GAP.fullmatch(text, tokens[i - 1].end, tokens[i].start):
                    continue
                last = self._capitalized_run(text, tokens, i, newline_ok=False)
                if last is not None:
                    spans.append(self._rule_span(tokens, i, last, "trigger"))
            else:
                # "Un saludo,\nName": the comma is a token of its own; look past it.
                k = i - 1 if tokens[i - 1].norm == "," and i > 1 else i
                if _match_trigger(tokens, k, _SIGNATURE_TRIGGERS, text) is None:
                    continue
                if not _SIGNATURE_GAP.fullmatch(text, tokens[k - 1].end, tokens[i].start):
                    continue
                last = self._capitalized_run(text, tokens, i, newline_ok=False)
                if last is not None and _LINE_TAIL.match(text, tokens[last].end):
                    spans.append(self._rule_span(tokens, i, last, "signature"))
        return spans

    def _capitalized_run(self, text: str, tokens: list[Token], i: int, *, newline_ok: bool) -> int | None:
        """Return the index of the last token of a name starting at ``i``, if any.

        A run is up to four capitalized tokens, optionally joined by lowercase
        particles (``de``, ``del``...). It may not start or end on a particle.
        """
        if not (is_capitalized(tokens[i]) and tokens[i].norm not in PARTICLES):
            return None
        last, count, j = i, 1, i + 1
        while j < len(tokens) and count < _MAX_RULE_TOKENS:
            prev, tok = tokens[j - 1], tokens[j]
            gap_ok = (
                gap_is_separator(text, prev.end, tok.start)
                if newline_ok
                else _INLINE_GAP.fullmatch(text, prev.end, tok.start) is not None
            )
            if not gap_ok:
                break
            if tok.text.islower() and tok.norm in PARTICLES:
                j += 1
                continue
            if not is_capitalized(tok):
                break
            last, count, j = j, count + 1, j + 1
        return last

    @staticmethod
    def _rule_span(tokens: list[Token], first: int, last: int, source: str) -> Span:
        return Span(tokens[first].start, tokens[last].end, EntityType.PERSON, Tier.RULE_PERSON, None, source)

    # -- gazetteer ----------------------------------------------------------------------

    def _gazetteer_spans(self, text: str, tokens: list[Token]) -> list[Span]:
        spans: list[Span] = []
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if not is_capitalized(tok) or name_hash(tok.norm) not in self._gazetteer:
                i += 1
                continue
            last = self._capitalized_run(text, tokens, i, newline_ok=False)
            assert last is not None
            if is_common_word_name(tok.norm) and not self._common_name_in_context(text, tokens, i, last):
                i += 1
                continue
            spans.append(self._rule_span(tokens, i, last, "gazetteer"))
            i = last + 1
        return spans

    def _common_name_in_context(self, text: str, tokens: list[Token], i: int, last: int) -> bool:
        """A word-like given name counts only next to a surname or after a trigger."""
        if _match_trigger(tokens, i, _INLINE_TRIGGERS, text) is not None:
            return True
        if last > i and not sentence_start(text, tokens[i].start):
            return True
        return self._next_is_surname(text, tokens, i)
