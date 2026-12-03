from __future__ import annotations

import pytest

from pseudonymizer.detectors.names import (
    NameDetector,
    build_gazetteer,
    is_common_word_name,
    load_gazetteer,
    name_hash,
)
from pseudonymizer.normalize import fold, sentence_start, tokenize
from pseudonymizer.roster import Person, Role, Roster, RosterError, person_variants, roster_from_text


@pytest.fixture(scope="module")
def det(roster: Roster) -> NameDetector:
    return NameDetector(roster)


def hits(det: NameDetector, text: str) -> list[tuple[str, str, str | None]]:
    return [(text[s.start : s.end], s.type.value if s.type else "", s.key) for s in det.detect(text)]


def test_fold_and_tokenize() -> None:
    assert fold("Ávrel PEÑAVERD") == "avrel penaverd"
    assert [t.text for t in tokenize("Brastel-Ovano, Ivolen")] == ["Brastel", "Ovano", ",", "Ivolen"]
    assert sentence_start("Hola. Ravesa", 6)
    assert not sentence_start("la profesora Ravesa", 13)


@pytest.mark.parametrize(
    ("text", "surface", "etype"),
    [
        ("Soy Tavren Quillo Velañeda.", "Tavren Quillo Velañeda", "STUDENT"),
        ("Hablé con tavren quillo ayer", "tavren quillo", "STUDENT"),
        ("TAVREN QUILLO no vino", "TAVREN QUILLO", "STUDENT"),
        ("Lista: Quillo Velañeda, Tavren", "Quillo Velañeda, Tavren", "STUDENT"),
        ("Lista: Quillo Velañeda Tavren", "Quillo Velañeda Tavren", "STUDENT"),
        ("Reunión con Luvena Lustrano Penaverd", "Luvena Lustrano Penaverd", "STUDENT"),
        ("Avisad a Jarvo Marvecho", "Jarvo Marvecho", "STUDENT"),
        ("Firma: Galvane Quillo", "Galvane Quillo", "GUARDIAN"),
        ("La tutora es Ulrena Irvasen Dolmaré", "Ulrena Irvasen Dolmaré", "STAFF"),
        ("con Tavren\nQuillo Velañeda el martes", "Tavren\nQuillo Velañeda", "STUDENT"),
    ],
)
def test_full_roster_matches(det: NameDetector, text: str, surface: str, etype: str) -> None:
    assert (surface, etype) in [(s, t) for s, t, _ in hits(det, text)]


def test_full_match_key_is_person_id(det: NameDetector) -> None:
    (hit,) = [h for h in hits(det, "Soy Dovessa Velañeda Pelvaro") if h[1] == "GUARDIAN"]
    assert hit[2] == "roster:g01"


@pytest.mark.parametrize(
    ("text", "surface"),
    [
        ("Los hermanos Quillo Velañeda faltan", "Quillo Velañeda"),  # siblings: never assert which one
        ("hoy marisel no viene", "marisel"),
        ("Avisad a Jarvo", "Jarvo"),
        ("la familia Marvecho", "Marvecho"),
    ],
)
def test_partial_matches_are_generic(det: NameDetector, text: str, surface: str) -> None:
    assert (surface, "PERSON", None) in hits(det, text)


def test_common_word_guard(det: NameDetector) -> None:
    assert hits(det, "Usad la pizarra blanca para el aula.") == []
    assert hits(det, "Blanca no ha venido.") == []  # sentence start, alone: documented miss
    assert ("Blanca", "PERSON") in [(s, t) for s, t, _ in hits(det, "Hablé con Blanca ayer.")]
    assert ("Blanca Doveta", "STUDENT") in [(s, t) for s, t, _ in hits(det, "Blanca Doveta llamó.")]
    assert ("Blanca", "PERSON") in [(s, t) for s, t, _ in hits(det, "la alumna Blanca salió")]
    assert hits(det, "la pizarra blanca") == []


@pytest.mark.parametrize(
    ("text", "surface"),
    [
        ("Hola, soy Nessarin Ardovel, vecina.", "Nessarin Ardovel"),
        ("Ha llamado la Sra. Quintavel.", "Quintavel"),
        ("Un saludo,\nIlvañe Sorbel Cendroz", "Ilvañe Sorbel Cendroz"),
        ("Atentamente,\nDorvan D'Esterval", "Dorvan D'Esterval"),
    ],
)
def test_rules_for_people_not_on_roster(det: NameDetector, text: str, surface: str) -> None:
    assert surface in [s for s, t, _ in hits(det, text) if t == "PERSON"]


def test_gazetteer_extends_over_surnames(roster: Roster) -> None:
    custom = NameDetector(roster, gazetteer=build_gazetteer(["Orvela"]))
    text = "Ayer Orvela Brivandel trajo los papeles."
    assert ("Orvela Brivandel", "PERSON", None) in hits(custom, text)
    assert hits(custom, "ayer orvela vino") == []  # gazetteer needs a capital letter


@pytest.mark.parametrize(
    "text",
    [
        "Gracias.\nMañana tenemos reunión.",
        "el grupo 2º D. Mañana hay examen",
        "Hoy hemos visto la Ley de Ohm.",
        "Un saludo, y gracias por todo.",
    ],
)
def test_no_false_positives(det: NameDetector, text: str) -> None:
    assert hits(det, text) == []


def test_gazetteer_is_hashed() -> None:
    names = load_gazetteer()
    assert len(names) > 250
    assert name_hash("santiago") in names  # also a city: the documented false positive
    assert is_common_word_name("blanca")
    assert not is_common_word_name("tavren")
    assert all(len(h) == 16 and int(h, 16) >= 0 for h in names)


def test_variants_cover_orders_and_particles() -> None:
    person = Person("s9", Role.STUDENT, "Brenor Calbin", "Ostrel de Valquira", "Zarvendi")
    full = {v.tokens for v in person_variants(person) if v.full}
    assert ("brenor", "calbin", "ostrel", "de", "valquira") in full
    assert ("brenor", "ostrel", "valquira") in full
    assert ("ostrel", "de", "valquira", "zarvendi", ",", "brenor", "calbin") in full
    partial = {v.tokens for v in person_variants(person) if not v.full}
    assert ("brenor",) in partial
    assert ("zarvendi",) in partial


def test_roster_validation_never_echoes_values() -> None:
    with pytest.raises(RosterError, match="row 2") as exc:
        roster_from_text("person_id,role,given_names,surname1\nx1,teacher,Secretname,Hidden\n")
    assert "Secretname" not in str(exc.value)
    with pytest.raises(RosterError, match="missing required"):
        roster_from_text("id,name\n1,a\n")
    with pytest.raises(RosterError, match="duplicate"):
        roster_from_text("person_id,role,given_names,surname1\na,student,A,B\na,student,C,D\n")
    with pytest.raises(RosterError, match="unknown columns"):
        roster_from_text("person_id,role,given_names,surname1,notes\n")
    with pytest.raises(RosterError, match="required"):
        roster_from_text("person_id,role,given_names,surname1\na,student,,B\n")


def test_person_repr_hides_names(roster: Roster) -> None:
    person = roster.get("s01")
    assert person is not None
    assert "Tavren" not in repr(person)
    assert roster.counts() == {"student": 5, "guardian": 3, "staff": 2}
