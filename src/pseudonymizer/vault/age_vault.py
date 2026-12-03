"""age-encrypted vault file (ADR 0003).

Write path: serialize -> encrypt to all recipients -> write a temp file with
mode 0600 in the same directory -> fsync -> atomic ``os.replace`` -> fsync the
directory. Every read-modify-write holds an exclusive ``flock``. The file is a
standard age file: ``age -d -i identity.txt vault.age`` decrypts it without
this code, which is the recovery and audit path.
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

import pyrage

from pseudonymizer.vault.base import VaultError, VaultState, file_lock
from pseudonymizer.vault.keys import KeyMaterial, check_private_file, parse_recipient

__all__ = ["AgeVault"]


class AgeVault:
    """A vault stored as one age-encrypted JSON document."""

    def __init__(self, path: Path, key: KeyMaterial, extra_recipients: list[str] | None = None) -> None:
        self.path = path
        self._key = key
        self._recipients = [key.recipient, *(extra_recipients or [])]
        for recipient in self._recipients:
            parse_recipient(recipient)

    def __repr__(self) -> str:
        return f"AgeVault(path={self.path.name!r}, recipients={len(self._recipients)})"

    @property
    def recipients(self) -> tuple[str, ...]:
        """Public keys the vault is encrypted to."""
        return tuple(self._recipients)

    # -- public API -------------------------------------------------------------------------

    def exists(self) -> bool:
        """True when the vault file is present."""
        return self.path.exists()

    def create(self) -> None:
        """Create an empty vault. Refuses to overwrite an existing one."""
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with file_lock(self.path, exclusive=True):
            if self.path.exists():
                raise VaultError("vault already exists; refusing to overwrite")
            self._write(VaultState())

    @contextmanager
    def transaction(self) -> Iterator[VaultState]:
        """Exclusive read-modify-write; saves only if the block succeeds."""
        with file_lock(self.path, exclusive=True):
            state = self._read()
            yield state
            self._write(state)

    def snapshot(self) -> VaultState:
        """Decrypt and return the current state under a shared lock."""
        with file_lock(self.path, exclusive=False):
            return self._read()

    def rekey(self, recipients: list[str]) -> None:
        """Re-encrypt to ``own recipient + recipients`` (adds or removes backups)."""
        for recipient in recipients:
            parse_recipient(recipient)
        with file_lock(self.path, exclusive=True):
            state = self._read()
            self._recipients = [self._key.recipient, *recipients]
            self._write(state)

    # -- internals ---------------------------------------------------------------------------

    def _read(self) -> VaultState:
        if not self.path.exists():
            raise VaultError("vault not found (run: pseudo init)")
        check_private_file(self.path)
        try:
            plaintext = cast(bytes, pyrage.decrypt(self.path.read_bytes(), [self._key.identity]))
        except pyrage.DecryptError as exc:
            raise VaultError("cannot decrypt vault with this identity") from exc
        return VaultState.from_bytes(plaintext)

    def _write(self, state: VaultState) -> None:
        recipients: list[Any] = [parse_recipient(r) for r in self._recipients]
        ciphertext = cast(bytes, pyrage.encrypt(state.to_bytes(), recipients))
        tmp = self.path.with_name(f".{self.path.name}.{os.getpid()}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(ciphertext)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            with contextlib.suppress(FileNotFoundError):
                tmp.unlink()
            raise
        self._fsync_dir()

    def _fsync_dir(self) -> None:
        dir_fd = os.open(self.path.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
