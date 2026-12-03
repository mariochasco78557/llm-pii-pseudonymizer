from __future__ import annotations

import io
import json
import stat
from pathlib import Path

import pytest

from pseudonymizer import MemoryVault, Pseudonymizer
from pseudonymizer.cli import main, serve_stdio
from pseudonymizer.roster import Roster

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    cfg = tmp_path / "pseudo.toml"
    cfg.write_text(
        f'[vault]\npath = "{tmp_path / "v" / "vault.age"}"\nidentity_source = "file"\n'
        f'identity_file = "{tmp_path / "k" / "id.txt"}"\nrecipients_file = "{tmp_path / "rec.txt"}"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("PSEUDO_CONFIG", str(cfg))
    monkeypatch.delenv("PSEUDO_VAULT", raising=False)
    return cfg


def test_full_cli_flow(config: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["init", "--identity", "file"]) == 0
    out, err = capsys.readouterr()
    assert out.startswith("age1")
    assert "AGE-SECRET-KEY" not in out + err
    assert stat.S_IMODE((tmp_path / "k" / "id.txt").stat().st_mode) == 0o600

    assert main(["roster", "import", str(ROOT / "examples" / "roster.example.csv")]) == 0
    _, err = capsys.readouterr()
    assert "Imported 10 people" in err
    assert "Tavren" not in err

    email = ROOT / "examples" / "family_email.txt"
    assert main(["redact", str(email), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert "Tavren" not in data["text"]
    redacted = tmp_path / "redacted.txt"
    redacted.write_text(data["text"], encoding="utf-8")
    assert main(["restore", str(redacted), "--request", data["request_id"]]) == 0
    assert capsys.readouterr().out == email.read_text(encoding="utf-8")

    assert main(["redact", str(email)]) == 0
    captured = capsys.readouterr()
    assert "request_id:" in captured.err

    assert main(["ask", str(email), "--instruction", "Resume.", "--adapter", "claude-cli"]) == 0
    assert "Dovessa Velañeda Pelvaro" in capsys.readouterr().out

    backup = "age1" + "q" * 58
    assert main(["vault", "rekey", "--add-recipient", backup]) == 2  # invalid recipient
    capsys.readouterr()

    assert main(["init"]) == 2
    assert "already exists" in capsys.readouterr().err


def test_rekey_adds_backup(config: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import pyrage

    main(["init", "--identity", "file"])
    backup = pyrage.x25519.Identity.generate()
    assert main(["vault", "rekey", "--add-recipient", str(backup.to_public())]) == 0
    assert "2 recipient(s)" in capsys.readouterr().err
    pyrage.decrypt((tmp_path / "v" / "vault.age").read_bytes(), [backup])
    assert main(["vault", "rekey", "--remove-recipient", str(backup.to_public())]) == 0
    assert "1 recipient(s)" in capsys.readouterr().err


def test_scan_exit_codes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PSEUDO_VAULT", str(tmp_path / "none.age"))
    clean = tmp_path / "clean.txt"
    clean.write_text("Mañana hay examen a las 9:30.", encoding="utf-8")
    roster = str(ROOT / "examples" / "roster.example.csv")
    assert main(["scan", str(clean), "--roster", roster]) == 0
    assert main(["scan", str(ROOT / "examples" / "chat_thread.txt"), "--roster", roster]) == 1
    out = capsys.readouterr().out
    assert "PHONE=1" in out
    assert "Tavren" not in out
    assert main(["scan", str(ROOT / "examples" / "family_email.txt")]) == 1  # no vault: rules only


def test_errors_are_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PSEUDO_VAULT", str(tmp_path / "none.age"))
    monkeypatch.setenv("PSEUDO_IDENTITY_SOURCE", "file")
    monkeypatch.setenv("PSEUDO_IDENTITY_FILE", str(tmp_path / "missing.txt"))
    assert main(["redact", str(ROOT / "examples" / "family_email.txt")]) == 2
    assert "identity file not found" in capsys.readouterr().err
    assert main(["scan", str(tmp_path / "missing.txt")]) == 2
    assert "missing.txt" in capsys.readouterr().err


def test_demo(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NO_COLOR", "1")
    assert main(["demo"]) == 0
    out = capsys.readouterr().out
    assert "[GUARDIAN_G01]" in out
    assert "age-encryption.org/v1" in out
    assert "0 names in clear text" in out
    assert "\033[" not in out


def test_serve_stdio(roster: Roster) -> None:
    p = Pseudonymizer(MemoryVault(), roster)
    requests = [
        {"op": "redact", "text": "Soy Dovessa Velañeda."},
        {"op": "scan", "text": "tel 600000002"},
        {"op": "nope"},
        {"text": "missing op"},
    ]
    stdin = io.StringIO("".join(json.dumps(r) + "\n" for r in requests) + "\nnot json\n")
    stdout = io.StringIO()
    serve_stdio(p, stdin, stdout)
    replies = [json.loads(line) for line in stdout.getvalue().splitlines()]
    assert replies[0]["text"] == "Soy [GUARDIAN_G01]."
    assert replies[1]["counts"] == {"PHONE": 1}
    assert replies[2] == {"ok": False, "error": "unknown op"}
    assert replies[3]["ok"] is False
    assert replies[4] == {"ok": False, "error": "malformed request"}
    restore = io.StringIO(
        json.dumps(
            {"op": "restore", "text": "[GUARDIAN_G01] [STUDENT_A09]", "request_id": replies[0]["request_id"]}
        )
        + "\n"
    )
    out = io.StringIO()
    serve_stdio(p, restore, out)
    assert json.loads(out.getvalue())["error"] == "ForeignCodeError"
