"""Entity types, detected spans and overlap resolution.

A :class:`Span` never stores the text it covers. Surfaces are read from the
input only when a code is allocated, which keeps them out of ``repr()``,
tracebacks and logs by construction.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from enum import IntEnum, StrEnum

__all__ = ["EntityType", "Family", "Span", "Tier", "resolve_overlaps"]


class Family(StrEnum):
    """Coarse grouping used by metrics: a person is a person, whatever the role."""

    PERSON = "person"
    EMAIL = "email"
    PHONE = "phone"
    ID = "id"
    IBAN = "iban"
    CARD = "card"
    ADDRESS = "address"
    URL = "url"


class EntityType(StrEnum):
    """Every entity type the pseudonymizer can emit a code for."""

    STUDENT = "STUDENT"
    GUARDIAN = "GUARDIAN"
    STAFF = "STAFF"
    PERSON = "PERSON"
    EMAIL = "EMAIL"
    PHONE = "PHONE"
    ID = "ID"
    IBAN = "IBAN"
    CARD = "CARD"
    ADDRESS = "ADDRESS"
    URL = "URL"

    @property
    def family(self) -> Family:
        """Return the metric family of this type."""
        if self in _PERSON_TYPES:
            return Family.PERSON
        return Family(self.value.lower())

    @property
    def is_person(self) -> bool:
        """True for roster roles and generic persons."""
        return self in _PERSON_TYPES


_PERSON_TYPES = frozenset({EntityType.STUDENT, EntityType.GUARDIAN, EntityType.STAFF, EntityType.PERSON})


class Tier(IntEnum):
    """Resolution priority. Higher tiers win overlaps (ADR 0001)."""

    RULE_PERSON = 1  # partial roster matches, gazetteer and context triggers
    ROSTER = 2  # full roster matches
    ADDRESS = 3
    STRUCTURED = 4  # email, phone, IDs, IBAN, cards, URLs
    LITERAL = 5  # code-like tokens typed into the input; always escaped


@dataclass(frozen=True, slots=True)
class Span:
    """A detected region ``[start, end)`` of the input text.

    Attributes:
        start: Inclusive start offset in the original text.
        end: Exclusive end offset.
        type: Entity type, or ``None`` for an escaped literal code.
        tier: Resolution priority.
        key: Stable identity key. Roster matches use ``roster:<person_id>`` so all
            name variants of one person share a code. ``None`` means "derive the
            key from the normalized surface".
        source: Name of the detector that produced the span (for diagnostics).
        meta: Extra non-PII facts, for example ``(("checksum_valid", "false"),)``.
    """

    start: int
    end: int
    type: EntityType | None
    tier: Tier
    key: str | None = None
    source: str = ""
    meta: tuple[tuple[str, str], ...] = field(default=())

    def __post_init__(self) -> None:
        if not 0 <= self.start < self.end:
            raise ValueError(f"invalid span bounds {self.start}..{self.end}")

    @property
    def length(self) -> int:
        """Number of characters covered."""
        return self.end - self.start

    def overlaps(self, other: Span) -> bool:
        """True when the two spans share at least one character."""
        return self.start < other.end and other.start < self.end


def resolve_overlaps(spans: Iterable[Span]) -> list[Span]:
    """Return non-overlapping spans sorted by start offset.

    Higher tiers win; inside a tier the longer span wins, then the earlier one.
    A losing span that is only *partly* covered by a winner is not discarded:
    the winner is widened to the union of both, so no character that some
    detector flagged is ever left in clear text (recall over precision, ADR 0002).
    Literal spans are never widened or merged.
    """
    ordered = sorted(_trim_against_literals(list(spans)), key=lambda s: (-s.tier, -s.length, s.start))
    accepted: list[Span] = []
    for span in ordered:
        clashes = [i for i, kept in enumerate(accepted) if kept.overlaps(span)]
        if not clashes:
            accepted.append(span)
            continue
        covered = sum(min(span.end, accepted[i].end) - max(span.start, accepted[i].start) for i in clashes)
        if covered >= span.length:
            continue
        # Widen the strongest clashing span and absorb any others it now covers.
        winner_idx = clashes[0]
        winner = accepted[winner_idx]
        widened = replace(winner, start=min(winner.start, span.start), end=max(winner.end, span.end))
        accepted[winner_idx] = widened
        accepted = _absorb(accepted, winner_idx)
    return sorted(accepted, key=lambda s: s.start)


def _trim_against_literals(spans: list[Span]) -> list[Span]:
    """Cut every non-literal span so it never overlaps an escaped literal.

    The parts outside the literal are kept (both sides if the literal sits in
    the middle), so trimming can never turn a detection into a leak.
    """
    literals = [s for s in spans if s.tier is Tier.LITERAL]
    if not literals:
        return spans
    out = list(literals)
    for span in spans:
        if span.tier is Tier.LITERAL:
            continue
        pieces = [(span.start, span.end)]
        for lit in literals:
            next_pieces = []
            for a, b in pieces:
                if lit.end <= a or b <= lit.start:
                    next_pieces.append((a, b))
                    continue
                if a < lit.start:
                    next_pieces.append((a, lit.start))
                if lit.end < b:
                    next_pieces.append((lit.end, b))
            pieces = next_pieces
        out.extend(replace(span, start=a, end=b) for a, b in pieces)
    return out


def _absorb(accepted: list[Span], idx: int) -> list[Span]:
    """Merge every span that overlaps ``accepted[idx]`` into it, repeatedly."""
    while True:
        target = accepted[idx]
        others = [
            i
            for i, s in enumerate(accepted)
            if i != idx and s.overlaps(target) and s.tier is not Tier.LITERAL
        ]
        if not others:
            return accepted
        start = min([target.start, *(accepted[i].start for i in others)])
        end = max([target.end, *(accepted[i].end for i in others)])
        merged = replace(target, start=start, end=end)
        keep = [s for i, s in enumerate(accepted) if i not in others and i != idx]
        keep.append(merged)
        accepted = keep
        idx = len(accepted) - 1
