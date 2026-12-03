"""Where the age identity (private key) lives, and who the vault is encrypted to.

Three identity sources, none of which is an environment variable or the repo:

* ``keyring``: the OS keychain (macOS Keychain, Secret Service, Windows
  Credential Locker) through the optional ``keyring`` package.
* ``file``: a file with mode 0600 owned by the current user. Looser modes are
  refused, the same way OpenSSH refuses a world-readable private key.
* ``credential``: ``$CREDENTIALS_DIRECTORY/<name>``, as provided by systemd
  ``LoadCredentialEncrypted=`` (see ``docs/threat-model.md``).

Recipients are public keys. The vault is always encrypted to the identity's
own recipient plus any extra backup recipients (for example an offline key
kept on paper), so the owner can recover with the standard ``age`` CLI.
"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, cast

import pyrage

__all__ = [
    "IdentitySource",
    "KeyMaterial",
    "KeyMaterialError",
    "generate_identity",
    "load_identity",
    "load_recipients",
    "parse_recipient",
    "store_identity",
]

KEYRING_SERVICE = "llm-pii-pseudonymizer"


class KeyMaterialError(RuntimeError):
    """Identity or recipient problems. Messages never include key material."""


class IdentitySource(StrEnum):
    """Supported identity backends."""

    KEYRING = "keyring"
    FILE = "file"
    CREDENTIAL = "credential"


@dataclass(frozen=True, slots=True)
class KeyMaterial:
    """A loaded identity. ``repr`` shows only the public recipient."""

    identity: Any  # pyrage.x25519.Identity (no type stubs upstream)
    recipient: str

    def __repr__(self) -> str:
        return f"KeyMaterial(recipient={self.recipient!r})"


def generate_identity() -> tuple[str, str]:
    """Return a new ``(secret_identity, public_recipient)`` pair as strings."""
    identity = pyrage.x25519.Identity.generate()
    return str(identity), str(identity.to_public())


def _from_secret(secret: str) -> KeyMaterial:
    try:
        identity = pyrage.x25519.Identity.from_str(secret.strip())
    except Exception as exc:  # pyrage raises its own IdentityError subclasses
        raise KeyMaterialError("identity is not a valid age X25519 secret key") from exc
    return KeyMaterial(identity=identity, recipient=str(identity.to_public()))


def parse_recipient(value: str) -> Any:
    """Parse an ``age1...`` public key or raise :class:`KeyMaterialError`."""
    try:
        return pyrage.x25519.Recipient.from_str(value.strip())
    except Exception as exc:
        raise KeyMaterialError("not a valid age X25519 recipient") from exc


def check_private_file(path: Path) -> None:
    """Refuse files readable by group/others or owned by someone else."""
    info = path.stat()
    if stat.S_IMODE(info.st_mode) & 0o077:
        raise KeyMaterialError(f"{path.name} must have mode 0600 (run: chmod 600 <file>)")
    if hasattr(os, "getuid") and info.st_uid != os.getuid():
        raise KeyMaterialError(f"{path.name} is not owned by the current user")


def _keyring() -> Any:
    try:
        import keyring
    except ImportError as exc:
        raise KeyMaterialError(
            "identity source 'keyring' needs: pip install 'llm-pii-pseudonymizer[keyring]'"
        ) from exc
    return keyring


def load_identity(
    source: IdentitySource,
    *,
    vault_id: str,
    identity_file: Path | None = None,
    credential_name: str = "pseudo-identity",
) -> KeyMaterial:
    """Load the identity from the configured source."""
    if source is IdentitySource.KEYRING:
        secret = cast("str | None", _keyring().get_password(KEYRING_SERVICE, vault_id))
        if not secret:
            raise KeyMaterialError("no identity in the OS keyring for this vault (run: pseudo init)")
        return _from_secret(secret)
    if source is IdentitySource.FILE:
        if identity_file is None or not identity_file.exists():
            raise KeyMaterialError("identity file not found (run: pseudo init --identity file)")
        check_private_file(identity_file)
        return _from_secret(_first_secret_line(identity_file.read_text(encoding="utf-8")))
    cred_dir = os.environ.get("CREDENTIALS_DIRECTORY")
    if not cred_dir:
        raise KeyMaterialError("CREDENTIALS_DIRECTORY is not set (is this running under systemd?)")
    path = Path(cred_dir) / credential_name
    if not path.exists():
        raise KeyMaterialError("systemd credential not found")
    return _from_secret(_first_secret_line(path.read_text(encoding="utf-8")))


def _first_secret_line(content: str) -> str:
    for line in content.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            return line
    raise KeyMaterialError("identity file is empty")


def store_identity(
    secret: str, source: IdentitySource, *, vault_id: str, identity_file: Path | None = None
) -> None:
    """Persist a new identity. Never overwrites an existing one."""
    if source is IdentitySource.KEYRING:
        kr = _keyring()
        if kr.get_password(KEYRING_SERVICE, vault_id):
            raise KeyMaterialError("an identity for this vault already exists in the keyring")
        kr.set_password(KEYRING_SERVICE, vault_id, secret)
        return
    if source is IdentitySource.FILE:
        if identity_file is None:
            raise KeyMaterialError("identity_file is required for the file source")
        identity_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            fd = os.open(identity_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            raise KeyMaterialError("identity file already exists; refusing to overwrite") from None
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("# age identity for llm-pii-pseudonymizer. Keep secret; back it up offline.\n")
            fh.write(secret + "\n")
        return
    raise KeyMaterialError("systemd credentials are provisioned with systemd-creds, not by this tool")


def load_recipients(path: Path | None) -> list[str]:
    """Read extra backup recipients (one ``age1...`` per line) from a public file."""
    if path is None or not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            parse_recipient(line)  # validate early
            out.append(line)
    return out
