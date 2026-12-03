from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from pseudonymizer.roster import Roster
from pseudonymizer.spans import EntityType

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "golden"
SPLITS = {"gate.jsonl": 100, "challenge.jsonl": 30, "injection.jsonl": 10}


def load(name: str) -> list[dict[str, object]]:
    return [json.loads(line) for line in (GOLDEN / name).read_text(encoding="utf-8").splitlines()]


def test_generator_is_reproducible() -> None:
    proc = subprocess.run(
        [sys.executable, str(GOLDEN / "generate.py"), "--check"], capture_output=True, text=True, check=False
    )
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize(("name", "minimum"), SPLITS.items())
def test_split_integrity(name: str, minimum: int, golden_roster: Roster) -> None:
    docs = load(name)
    assert len(docs) >= minimum
    ids = [d["id"] for d in docs]
    assert len(ids) == len(set(ids))
    for doc in docs:
        assert doc["kind"] in {"family_email", "minutes", "chat", "adversarial"}
        text = str(doc["text"])
        last = 0
        for ent in doc["entities"]:  # type: ignore[attr-defined]
            assert 0 <= last <= ent["start"] < ent["end"] <= len(text)
            assert text[ent["start"] : ent["end"]].strip() == text[ent["start"] : ent["end"]]
            etype = EntityType(ent["type"])
            eid = ent["entity_id"]
            if eid and not eid.startswith("x:"):
                person = golden_roster.get(eid)
                assert person is not None
                if etype is not EntityType.PERSON:
                    assert person.role.entity_type is etype
            last = ent["end"]


def test_gate_covers_every_kind_and_type() -> None:
    docs = load("gate.jsonl")
    kinds = {d["kind"] for d in docs}
    assert kinds == {"family_email", "minutes", "chat", "adversarial"}
    types = {e["type"] for d in docs for e in d["entities"]}  # type: ignore[attr-defined]
    assert {
        "STUDENT",
        "GUARDIAN",
        "STAFF",
        "PERSON",
        "EMAIL",
        "PHONE",
        "ID",
        "IBAN",
        "ADDRESS",
        "URL",
    } <= types


def test_examples_match_bundled_demo_data() -> None:
    data = ROOT / "src" / "pseudonymizer" / "data"
    assert (data / "demo_roster.csv").read_bytes() == (ROOT / "examples" / "roster.example.csv").read_bytes()
    assert (data / "demo_email.txt").read_bytes() == (ROOT / "examples" / "family_email.txt").read_bytes()


def test_evals_pass_end_to_end(tmp_path: Path) -> None:
    from pseudonymizer.evals.__main__ import main

    out = tmp_path / "report.json"
    assert main(["--golden", str(GOLDEN), "--quiet", "--out-json", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["passed"] is True
    assert report["injection"]["foreign_restored"] == 0
