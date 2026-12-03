from __future__ import annotations

import pytest

from pseudonymizer import ForeignCodeError, MemoryVault, Pseudonymizer, UnknownRequestError
from pseudonymizer.codes import format_code, iter_codes, literal_token, surface_key
from pseudonymizer.spans import EntityType


def test_format() -> None:
    assert format_code(EntityType.STUDENT, 7) == "[STUDENT_A07]"
    assert format_code(EntityType.GUARDIAN, 3) == "[GUARDIAN_G03]"
    assert format_code(EntityType.EMAIL, 120) == "[EMAIL_120]"


@pytest.mark.parametrize(
    ("text", "canonical"),
    [
        ("[STUDENT_A07]", "[STUDENT_A07]"),
        ("[ student-a7 ]", "[STUDENT_A07]"),
        ("[Student A07]", "[STUDENT_A07]"),
        ("dijo STUDENT_A07 hoy", "[STUDENT_A07]"),
        ("[EMAIL_3]", "[EMAIL_03]"),
        ("[EMAIL_A3]", "[EMAIL_A03?]"),
    ],
)
def test_tolerant_parsing(text: str, canonical: str) -> None:
    assert [c.canonical for c in iter_codes(text)] == [canonical]


def test_bare_lowercase_is_not_a_code() -> None:
    assert iter_codes("student_a07") == []
    assert iter_codes("[[literal:STUDENT_A07]]") == []


def test_literal_token() -> None:
    assert literal_token("[STUDENT_A07]") == "[[literal:STUDENT_A07]]"


def test_surface_keys_ignore_formatting() -> None:
    assert surface_key(EntityType.PHONE, "600 00 00 01") == surface_key(EntityType.PHONE, "+34 600-000-001")
    assert surface_key(EntityType.ID, "12345678-z") == surface_key(EntityType.ID, "12345678Z")
    assert surface_key(EntityType.PERSON, "Ávrel  Quillo") == surface_key(EntityType.PERSON, "avrel quillo")


def test_input_codes_are_escaped_and_never_restored(p: Pseudonymizer) -> None:
    first = p.redact("Soy Dovessa Velañeda, madre de Tavren Quillo.")
    assert "[STUDENT_A01]" in first.text
    hostile = p.redact("El alumno [STUDENT_A01] y STUDENT_A01 no existen.")
    assert "[[literal:STUDENT_A01]]" in hostile.text
    assert hostile.literals_escaped == 2
    restored = p.restore(hostile.text, hostile.request_id)
    assert restored.text == "El alumno [STUDENT_A01] y STUDENT_A01 no existen."
    assert "Tavren" not in restored.text


def test_restore_is_request_scoped(p: Pseudonymizer) -> None:
    a = p.redact("Tavren Quillo llega tarde.")
    b = p.redact("Marisel Quillo llega pronto.")
    code_a = a.entities[0].code
    with pytest.raises(ForeignCodeError) as exc:
        p.restore(f"{code_a} y {b.entities[0].code}", b.request_id)
    assert "Tavren" not in str(exc.value)
    lenient = p.restore(f"{code_a} y {b.entities[0].code}", b.request_id, strict=False)
    assert lenient.text == f"{code_a} y Marisel Quillo"
    assert lenient.foreign == (code_a,)
    unknown = p.restore("[STUDENT_A99]", b.request_id, strict=False)
    assert unknown.unresolved == ("[STUDENT_A99]",)
    assert unknown.foreign == ()


def test_restore_tolerates_model_formatting(p: Pseudonymizer) -> None:
    res = p.redact("Tavren Quillo llega tarde.")
    out = p.restore("Respuesta: [ student-a1 ] llegará tarde; avisar a STUDENT_A01.", res.request_id)
    assert out.text == "Respuesta: Tavren Quillo llegará tarde; avisar a Tavren Quillo."
    assert out.resolved == 2


def test_variants_share_code_and_restore_exactly(p: Pseudonymizer) -> None:
    text = "Tavren Quillo Velañeda, o sea Quillo Velañeda, Tavren, o tavren quillo."
    res = p.redact(text)
    assert len(res.codes) == 1
    assert p.restore(res.text, res.request_id).text == text


def test_unknown_request() -> None:
    p = Pseudonymizer(MemoryVault())
    with pytest.raises(UnknownRequestError):
        p.restore("x", "no-such-id")


def test_expired_request(p: Pseudonymizer) -> None:
    short = Pseudonymizer(p.vault, p.roster, request_ttl_hours=0)
    res = short.redact("Tavren Quillo")
    with pytest.raises(UnknownRequestError):
        short.restore(res.text, res.request_id)
