"""Roster loading and name-variant generation.

The roster is the strongest signal the pseudonymizer has: if a person is on it,
every common way of writing their name maps to one stable code. Error messages
in this module only ever mention row numbers and column names, never values.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from itertools import product
from pathlib import Path

from pseudonymizer.normalize import tokenize
from pseudonymizer.spans import EntityType

__all__ = [
    "PARTICLES",
    "Person",
    "Role",
    "Roster",
    "RosterError",
    "Variant",
    "load_roster",
    "parse_roster",
]

REQUIRED_COLUMNS = ("person_id", "role", "given_names", "surname1")
OPTIONAL_COLUMNS = ("surname2", "aliases")

#: Lowercase connectors that may or may not be written inside a surname.
PARTICLES = frozenset({"de", "del", "la", "las", "los", "y", "i", "van", "von", "der", "da", "dos"})


class RosterError(ValueError):
    """Raised for malformed rosters. Messages never include roster values."""


class Role(StrEnum):
    """Roster roles and the entity type each one produces."""

    STUDENT = "student"
    GUARDIAN = "guardian"
    STAFF = "staff"

    @property
    def entity_type(self) -> EntityType:
        """Entity type emitted for a full match on a person with this role."""
        return EntityType(self.value.upper())


@dataclass(frozen=True, slots=True)
class Person:
    """One roster entry. Name fields are excluded from ``repr()``."""

    person_id: str
    role: Role
    given_names: str = field(repr=False)
    surname1: str = field(repr=False)
    surname2: str = field(default="", repr=False)
    aliases: tuple[str, ...] = field(default=(), repr=False)

    @property
    def display_name(self) -> str:
        """Canonical full name used when a code must be rendered without context."""
        return " ".join(p for p in (self.given_names, self.surname1, self.surname2) if p)


@dataclass(frozen=True, slots=True)
class Variant:
    """A normalized token sequence that refers to a roster person."""

    tokens: tuple[str, ...]
    person_id: str
    full: bool


def _norm_tokens(value: str) -> tuple[str, ...]:
    return tuple(t.norm for t in tokenize(value) if t.norm != ",")


def _particle_options(tokens: tuple[str, ...]) -> set[tuple[str, ...]]:
    """Return the surname as written plus a copy without particles."""
    if not tokens:
        return {()}
    stripped = tuple(t for t in tokens if t not in PARTICLES)
    return {tokens, stripped} if stripped else {tokens}


@dataclass(slots=True)
class Roster:
    """A validated set of people, indexed by id."""

    people: dict[str, Person] = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.people)

    def __iter__(self) -> Iterator[Person]:
        return iter(self.people.values())

    def get(self, person_id: str) -> Person | None:
        """Return the person with this id, if any."""
        return self.people.get(person_id)

    def counts(self) -> dict[str, int]:
        """Number of people per role (safe to print)."""
        out = {role.value: 0 for role in Role}
        for person in self.people.values():
            out[person.role.value] += 1
        return out

    def surname_tokens(self) -> frozenset[str]:
        """Every normalized surname token, used by the common-word guard."""
        tokens: set[str] = set()
        for person in self.people.values():
            tokens.update(_norm_tokens(person.surname1))
            tokens.update(_norm_tokens(person.surname2))
        return frozenset(tokens - PARTICLES)

    def variants(self) -> Iterator[Variant]:
        """Yield every full and partial name variant for every person."""
        for person in self.people.values():
            yield from person_variants(person)

    def to_rows(self) -> list[dict[str, str]]:
        """Serialize for storage inside the encrypted vault."""
        return [
            {
                "person_id": p.person_id,
                "role": p.role.value,
                "given_names": p.given_names,
                "surname1": p.surname1,
                "surname2": p.surname2,
                "aliases": "|".join(p.aliases),
            }
            for p in self.people.values()
        ]


def person_variants(person: Person) -> Iterator[Variant]:
    """Generate the name forms that identify (full) or hint at (partial) a person.

    Full forms: ``Given S1``, ``Given S1 S2``, ``S1 S2, Given``, ``S1, Given``,
    ``S1 S2 Given`` (list order), the same with only the first given name, and
    ``Alias S1 [S2]``. Partial forms: the given name(s) alone, an alias alone,
    and the surnames alone. Particles are optional everywhere.
    """
    pid = person.person_id
    given = _norm_tokens(person.given_names)
    givens = {given, given[:1]} if len(given) > 1 else {given}
    aliases = {_norm_tokens(a) for a in person.aliases} - {()}
    s1_opts = _particle_options(_norm_tokens(person.surname1))
    s2_opts = _particle_options(_norm_tokens(person.surname2))
    seen: set[tuple[tuple[str, ...], bool]] = set()

    def emit(tokens: tuple[str, ...], full: bool) -> Iterator[Variant]:
        if tokens and (tokens, full) not in seen:
            seen.add((tokens, full))
            yield Variant(tokens, pid, full)

    for s1, s2 in product(s1_opts, s2_opts):
        for g in givens | aliases:
            yield from emit(g + s1, True)
            if s2:
                yield from emit(g + s1 + s2, True)
            if g in givens:
                yield from emit(s1 + s2 + (",",) + g, True)
                yield from emit((*s1, ",", *g), True)
                if s2:
                    yield from emit(s1 + s2 + g, True)
        yield from emit(s1 + s2, False)
        yield from emit(s1, False)
        if s2:
            yield from emit(s2, False)
    for g in givens | aliases:
        yield from emit(g, False)


def _clean(value: str | None) -> str:
    return " ".join((value or "").split())


def parse_roster(rows: Iterable[Mapping[str, str | None]], columns: Iterable[str]) -> Roster:
    """Validate rows from a CSV reader and build a :class:`Roster`."""
    cols = list(columns)
    missing = [c for c in REQUIRED_COLUMNS if c not in cols]
    if missing:
        raise RosterError(f"missing required columns: {', '.join(missing)}")
    unknown = [c for c in cols if c not in REQUIRED_COLUMNS + OPTIONAL_COLUMNS]
    if unknown:
        raise RosterError(f"unknown columns: {', '.join(unknown)}")
    roster = Roster()
    for line_no, row in enumerate(rows, start=2):
        pid = _clean(row.get("person_id"))
        if not pid:
            raise RosterError(f"row {line_no}: empty person_id")
        if pid in roster.people:
            raise RosterError(f"row {line_no}: duplicate person_id")
        try:
            role = Role(_clean(row.get("role")).lower())
        except ValueError:
            raise RosterError(f"row {line_no}: role must be student, guardian or staff") from None
        given, s1 = _clean(row.get("given_names")), _clean(row.get("surname1"))
        if not given or not s1:
            raise RosterError(f"row {line_no}: given_names and surname1 are required")
        aliases = tuple(a for a in (_clean(x) for x in (row.get("aliases") or "").split("|")) if a)
        roster.people[pid] = Person(pid, role, given, s1, _clean(row.get("surname2")), aliases)
    return roster


def load_roster(path: Path | str) -> Roster:
    """Load a roster CSV (UTF-8, header row) from disk."""
    text = Path(path).read_text(encoding="utf-8-sig")
    return roster_from_text(text)


def roster_from_text(text: str) -> Roster:
    """Parse roster CSV content already in memory."""
    reader = csv.DictReader(io.StringIO(text))
    return parse_roster(reader, reader.fieldnames or [])
