"""Shared fixtures. All data is fictional (see golden/generate.py)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pseudonymizer import MemoryVault, Pseudonymizer, load_roster
from pseudonymizer.roster import Roster
from pseudonymizer.vault.age_vault import AgeVault
from pseudonymizer.vault.keys import IdentitySource, generate_identity, load_identity, store_identity

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def roster() -> Roster:
    return load_roster(ROOT / "examples" / "roster.example.csv")


@pytest.fixture(scope="session")
def golden_roster() -> Roster:
    return load_roster(ROOT / "golden" / "roster.csv")


@pytest.fixture
def p(roster: Roster) -> Pseudonymizer:
    return Pseudonymizer(MemoryVault(), roster)


@pytest.fixture
def identity_file(tmp_path: Path) -> Path:
    path = tmp_path / "keys" / "identity.txt"
    secret, _ = generate_identity()
    store_identity(secret, IdentitySource.FILE, vault_id="t", identity_file=path)
    return path


@pytest.fixture
def age_vault(tmp_path: Path, identity_file: Path) -> AgeVault:
    key = load_identity(IdentitySource.FILE, vault_id="t", identity_file=identity_file)
    vault = AgeVault(tmp_path / "vault" / "vault.age", key)
    vault.create()
    return vault


@pytest.fixture
def email_text() -> str:
    return (ROOT / "examples" / "family_email.txt").read_text(encoding="utf-8")
