from __future__ import annotations

import pytest

from pseudonymizer.detectors.address import AddressDetector

DET = AddressDetector()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Vivimos en C/ Velmora 14, 3º B, 31012 .", "C/ Velmora 14, 3º B, 31012"),
        ("vivo en la calle Brastelo nº 7 bajo A", "calle Brastelo nº 7 bajo A"),
        (
            "Avda. de los Almendros 23, piso 2, puerta 4, 31015",
            "Avda. de los Almendros 23, piso 2, puerta 4, 31015",
        ),
        ("Plaza San Telvaro 2, 1º izda, CP 31001", "Plaza San Telvaro 2, 1º izda, CP 31001"),
        ("Paseo Quintaral 9", "Paseo Quintaral 9"),
    ],
)
def test_addresses(text: str, expected: str) -> None:
    assert [text[s.start : s.end] for s in DET.detect(text)] == [expected]


@pytest.mark.parametrize(
    "text",
    ["la calle de enfrente 3", "Saldremos de la plaza del pueblo a las 8:00.", "Velmora 14, 2º A"],
)
def test_non_addresses(text: str) -> None:
    assert DET.detect(text) == []
