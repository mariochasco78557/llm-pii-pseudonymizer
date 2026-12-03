from __future__ import annotations

import pytest

from pseudonymizer.detectors.structured import (
    StructuredDetector,
    dni_checksum_ok,
    iban_checksum_ok,
    luhn_ok,
    nie_checksum_ok,
)

DET = StructuredDetector()


def found(text: str) -> list[tuple[str, str]]:
    return [(s.type.value, text[s.start : s.end]) for s in DET.detect(text) if s.type]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("tel 600 00 00 01.", ("PHONE", "600 00 00 01")),
        ("tel 600000002", ("PHONE", "600000002")),
        ("tel 900-000-003", ("PHONE", "900-000-003")),
        ("tel 600.00.00.04", ("PHONE", "600.00.00.04")),
        ("tel +34 600 000 005", ("PHONE", "+34 600 000 005")),
        ("tel 0034 700 000 006", ("PHONE", "0034 700 000 006")),
        ("mail a.b-c@example.org,", ("EMAIL", "a.b-c@example.org")),
        ("ver https://example.org/x?t=1.", ("URL", "https://example.org/x?t=1")),
        ("ver www.example.org/fotos", ("URL", "www.example.org/fotos")),
        ("DNI 12345678Z", ("ID", "12345678Z")),
        ("DNI 12345678-z", ("ID", "12345678-z")),
        ("NIE X1234567L", ("ID", "X1234567L")),
        ("cuenta ES91 2100 0418 4502 0005 1332", ("IBAN", "ES91 2100 0418 4502 0005 1332")),
        ("ccc 2100 0418 45 0200051332", ("IBAN", "2100 0418 45 0200051332")),
        ("tarjeta 4111 1111 1111 1111", ("CARD", "4111 1111 1111 1111")),
    ],
)
def test_detects(text: str, expected: tuple[str, str]) -> None:
    assert expected in found(text)


@pytest.mark.parametrize(
    "text",
    [
        "el 12/11/2026 a las 9:30",
        "importe 35,50 euros, expediente 2026/004471",
        "página 145, aula B-12",
        "pedido 1234 5678 9012 3456",  # fails Luhn
        "512345678",  # does not start with 6-9
        "6000000001",  # ten digits
    ],
)
def test_ignores(text: str) -> None:
    assert found(text) == []


def test_phone_next_to_dates() -> None:
    text = "El 12/11/2026 llamé al 600000002 y el 13-11 al 600 00 00 07."
    assert [v for t, v in found(text) if t == "PHONE"] == ["600000002", "600 00 00 07"]


def test_bad_checksum_still_redacted_and_reported() -> None:
    spans = DET.detect("DNI 12345678A")
    assert len(spans) == 1
    assert dict(spans[0].meta)["checksum_valid"] == "false"


@pytest.mark.parametrize(
    ("fn", "value", "ok"),
    [
        (dni_checksum_ok, "12345678Z", True),
        (dni_checksum_ok, "12345678A", False),
        (dni_checksum_ok, "1234", False),
        (nie_checksum_ok, "X1234567L", True),
        (nie_checksum_ok, "Y1234567X", True),
        (nie_checksum_ok, "X1234567A", False),
        (nie_checksum_ok, "A1234567L", False),
        (iban_checksum_ok, "ES91 2100 0418 4502 0005 1332", True),
        (iban_checksum_ok, "ES92 2100 0418 4502 0005 1332", False),
        (iban_checksum_ok, "ES", False),
        (luhn_ok, "4111 1111 1111 1111", True),
        (luhn_ok, "4111 1111 1111 1112", False),
        (luhn_ok, "411", False),
    ],
)
def test_validators(fn: object, value: str, ok: bool) -> None:
    assert fn(value) is ok  # type: ignore[operator]
