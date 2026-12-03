"""Property tests (Hypothesis) for the redact/restore contract."""

from __future__ import annotations

import itertools

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from pseudonymizer import MemoryVault, Pseudonymizer
from pseudonymizer.codes import iter_codes
from pseudonymizer.roster import Roster
from pseudonymizer.spans import Tier

FRAGMENTS = [
    "Tavren Quillo", "Marisel", "quillo velañeda, tavren", "Dovessa Velañeda Pelvaro", "Sra. Irvasen",
    "600 00 00 01", "12345678Z", "familia@example.org", "C/ Velmora 14, 3º B", "[STUDENT_A01]",
    "STAFF_T02", "[[literal:EMAIL_01]]", "hola", "mañana", "la rosa", "Hestra Valquist", ", ", ". ", "\n",
    "https://example.org/a?b=1", "ES91 2100 0418 4502 0005 1332", "Un saludo,\nNessarin Ardovel",
]  # fmt: skip
texts = st.lists(st.one_of(st.sampled_from(FRAGMENTS), st.text(max_size=12)), max_size=12).map(" ".join)
SETTINGS = settings(
    max_examples=150, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)


@SETTINGS
@given(text=texts)
def test_round_trip(roster: Roster, text: str) -> None:
    p = Pseudonymizer(MemoryVault(), roster)
    res = p.redact(text)
    assert p.restore(res.text, res.request_id).text == text


@SETTINGS
@given(text=texts)
def test_idempotent(roster: Roster, text: str) -> None:
    p = Pseudonymizer(MemoryVault(), roster)
    once = p.redact(text)
    twice = p.redact(once.text)
    assert twice.entities == ()


@SETTINGS
@given(text=texts)
def test_stable_codes(roster: Roster, text: str) -> None:
    p = Pseudonymizer(MemoryVault(), roster)
    assert p.redact(text).text == p.redact(text).text


@SETTINGS
@given(text=texts)
def test_spans_never_overlap(roster: Roster, text: str) -> None:
    spans = Pseudonymizer(MemoryVault(), roster).detect(text)
    for a, b in itertools.pairwise(spans):
        assert a.end <= b.start


@SETTINGS
@given(text=texts)
def test_input_codes_never_restored_to_names(roster: Roster, text: str) -> None:
    p = Pseudonymizer(MemoryVault(), roster)
    p.redact("Tavren Quillo, Marisel Quillo, Ulrena Irvasen")  # populate the vault
    res = p.redact(text)
    literals = [s for s in p.detect(text) if s.tier is Tier.LITERAL]
    assert res.literals_escaped == len(literals)
    restored = p.restore(res.text, res.request_id).text
    assert [c.canonical for c in iter_codes(restored)] == [c.canonical for c in iter_codes(text)]
