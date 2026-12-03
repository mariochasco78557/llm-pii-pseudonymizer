from __future__ import annotations

import pytest

from pseudonymizer.spans import EntityType, Family, Span, Tier, resolve_overlaps


def s(a: int, b: int, t: EntityType | None = EntityType.PERSON, tier: Tier = Tier.RULE_PERSON) -> Span:
    return Span(a, b, t, tier)


def test_higher_tier_wins() -> None:
    out = resolve_overlaps([s(0, 10), s(0, 10, EntityType.EMAIL, Tier.STRUCTURED)])
    assert [x.type for x in out] == [EntityType.EMAIL]


def test_longer_wins_in_same_tier() -> None:
    out = resolve_overlaps([s(0, 4), s(0, 9)])
    assert [(x.start, x.end) for x in out] == [(0, 9)]


def test_partial_overlap_widens_instead_of_leaking() -> None:
    out = resolve_overlaps([s(0, 10, EntityType.ADDRESS, Tier.ADDRESS), s(8, 15)])
    assert [(x.start, x.end, x.type) for x in out] == [(0, 15, EntityType.ADDRESS)]


def test_chain_absorption() -> None:
    out = resolve_overlaps([s(0, 5, EntityType.STUDENT, Tier.ROSTER), s(4, 9), s(8, 12)])
    assert [(x.start, x.end) for x in out] == [(0, 12)]


def test_literals_are_never_merged() -> None:
    out = resolve_overlaps([s(0, 6, None, Tier.LITERAL), s(4, 10)])
    assert [(x.start, x.end, x.type) for x in out] == [(0, 6, None), (6, 10, EntityType.PERSON)]
    middle = resolve_overlaps([s(3, 6, None, Tier.LITERAL), s(0, 10)])
    assert [(x.start, x.end) for x in middle] == [(0, 3), (3, 6), (6, 10)]


def test_disjoint_sorted() -> None:
    out = resolve_overlaps([s(20, 25), s(0, 3)])
    assert [x.start for x in out] == [0, 20]


def test_invalid_bounds() -> None:
    with pytest.raises(ValueError, match="invalid span"):
        s(5, 5)


def test_families() -> None:
    assert EntityType.GUARDIAN.family is Family.PERSON
    assert EntityType.IBAN.family is Family.IBAN
    assert EntityType.STAFF.is_person
    assert not EntityType.URL.is_person
