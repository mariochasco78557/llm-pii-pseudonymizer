from __future__ import annotations

import os
import stat
import sys
import types
from pathlib import Path

import pyrage
import pytest

from pseudonymizer import Pseudonymizer
from pseudonymizer.roster import Roster
from pseudonymizer.vault import AgeVault, MemoryVault, VaultError, VaultState
from pseudonymizer.vault.keys import (
    IdentitySource,
    KeyMaterialError,
    generate_identity,
    load_identity,
    load_recipients,
    store_identity,
)


def test_round_trip_through_encrypted_file(age_vault: AgeVault, roster: Roster, email_text: str) -> None:
    p = Pseudonymizer(age_vault, roster)
    res = p.redact(email_text)
    reloaded = Pseudonymizer(AgeVault(age_vault.path, age_vault._key), roster)
    assert reloaded.restore(res.text, res.request_id).text == email_text
    assert reloaded.redact("Tavren Quillo").text == "[STUDENT_A01]"  # stable across reloads


def test_file_contains_no_plaintext(age_vault: AgeVault, roster: Roster, email_text: str) -> None:
    p = Pseudonymizer(age_vault, roster)
    p.redact(email_text)
    raw = age_vault.path.read_bytes()
    assert raw.startswith(b"age-encryption.org/v1")
    for needle in ["Tavren", "Quillo", "Velañeda", "600 00 00 01", "12345678Z", "example.org", "STUDENT_A01"]:
        assert needle.encode() not in raw


def test_permissions_and_atomic_write(age_vault: AgeVault) -> None:
    with age_vault.transaction() as state:
        state.allocate("person:x", __import__("pseudonymizer").EntityType.PERSON, "X")
    assert stat.S_IMODE(age_vault.path.stat().st_mode) == 0o600
    leftovers = [p.name for p in age_vault.path.parent.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []


def test_failed_transaction_does_not_write(age_vault: AgeVault) -> None:
    before = age_vault.path.read_bytes()
    with pytest.raises(RuntimeError), age_vault.transaction() as state:
        state.counters["PERSON"] = 99
        raise RuntimeError("boom")
    assert age_vault.path.read_bytes() == before


def test_wrong_identity_fails(age_vault: AgeVault, tmp_path: Path) -> None:
    other = tmp_path / "other.txt"
    secret, _ = generate_identity()
    store_identity(secret, IdentitySource.FILE, vault_id="o", identity_file=other)
    intruder = AgeVault(age_vault.path, load_identity(IdentitySource.FILE, vault_id="o", identity_file=other))
    with pytest.raises(VaultError, match="cannot decrypt"):
        intruder.snapshot()


def test_backup_recipient_can_decrypt(age_vault: AgeVault) -> None:
    backup = pyrage.x25519.Identity.generate()
    age_vault.rekey([str(backup.to_public())])
    assert len(age_vault.recipients) == 2
    plaintext = pyrage.decrypt(age_vault.path.read_bytes(), [backup])
    assert VaultState.from_bytes(plaintext).entities == {}


def test_loose_permissions_refused(age_vault: AgeVault, identity_file: Path) -> None:
    os.chmod(age_vault.path, 0o644)
    with pytest.raises(KeyMaterialError, match="0600"):
        age_vault.snapshot()
    os.chmod(identity_file, 0o640)
    with pytest.raises(KeyMaterialError, match="0600"):
        load_identity(IdentitySource.FILE, vault_id="t", identity_file=identity_file)


def test_create_refuses_overwrite(age_vault: AgeVault, identity_file: Path) -> None:
    with pytest.raises(VaultError, match="already exists"):
        age_vault.create()
    with pytest.raises(KeyMaterialError, match="already exists"):
        store_identity("x", IdentitySource.FILE, vault_id="t", identity_file=identity_file)


def test_missing_vault(tmp_path: Path, age_vault: AgeVault) -> None:
    with pytest.raises(VaultError, match="not found"):
        AgeVault(tmp_path / "nope.age", age_vault._key).snapshot()


def test_key_material_repr_hides_secret(age_vault: AgeVault) -> None:
    assert "AGE-SECRET-KEY" not in repr(age_vault._key)
    assert "AGE-SECRET-KEY" not in repr(age_vault)


def test_keyring_source(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[tuple[str, str], str] = {}
    fake = types.SimpleNamespace(
        get_password=lambda s, u: store.get((s, u)),
        set_password=lambda s, u, v: store.__setitem__((s, u), v),
    )
    monkeypatch.setitem(sys.modules, "keyring", fake)
    with pytest.raises(KeyMaterialError, match="no identity"):
        load_identity(IdentitySource.KEYRING, vault_id="v")
    secret, recipient = generate_identity()
    store_identity(secret, IdentitySource.KEYRING, vault_id="v")
    assert load_identity(IdentitySource.KEYRING, vault_id="v").recipient == recipient
    with pytest.raises(KeyMaterialError, match="already exists"):
        store_identity(secret, IdentitySource.KEYRING, vault_id="v")


def test_systemd_credential_source(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    secret, recipient = generate_identity()
    (tmp_path / "pseudo-identity").write_text(secret + "\n", encoding="utf-8")
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(tmp_path))
    assert load_identity(IdentitySource.CREDENTIAL, vault_id="v").recipient == recipient
    monkeypatch.delenv("CREDENTIALS_DIRECTORY")
    with pytest.raises(KeyMaterialError, match="CREDENTIALS_DIRECTORY"):
        load_identity(IdentitySource.CREDENTIAL, vault_id="v")


def test_invalid_identity_and_recipients(tmp_path: Path) -> None:
    bad = tmp_path / "bad.txt"
    bad.write_text("# comment\nnot-a-key\n", encoding="utf-8")
    bad.chmod(0o600)
    with pytest.raises(KeyMaterialError, match="not a valid"):
        load_identity(IdentitySource.FILE, vault_id="v", identity_file=bad)
    rec = tmp_path / "recipients.txt"
    rec.write_text("age1invalid\n", encoding="utf-8")
    with pytest.raises(KeyMaterialError, match="recipient"):
        load_recipients(rec)
    assert load_recipients(tmp_path / "none.txt") == []


def test_memory_vault_refuses_to_persist() -> None:
    with pytest.raises(VaultError):
        MemoryVault().persist()


def test_roster_stored_in_vault(age_vault: AgeVault, roster: Roster) -> None:
    with age_vault.transaction() as state:
        state.roster = roster.to_rows()
    p = Pseudonymizer(age_vault)  # roster loaded from the encrypted vault
    assert len(p.roster) == len(roster)
    assert b"Marvecho" not in age_vault.path.read_bytes()


def test_unsupported_version() -> None:
    with pytest.raises(VaultError, match="version"):
        VaultState.from_bytes(b'{"version": 99}')
