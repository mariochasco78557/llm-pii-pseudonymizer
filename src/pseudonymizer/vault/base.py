"""Vault state, the Vault protocol and an advisory file lock.

The vault holds everything that can re-identify a person: the code
allocation table, per-request scopes and (optionally) the imported roster.
Implementations decide where the state lives; the state model is shared.
"""

from __future__ import annotations

import fcntl
import json
import os
import secrets
import time
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from pseudonymizer.codes import format_code
from pseudonymizer.spans import EntityType

__all__ = [
    "FORMAT_VERSION",
    "RequestRecord",
    "UnknownRequestError",
    "Vault",
    "VaultError",
    "VaultState",
    "file_lock",
]

FORMAT_VERSION = 1


class VaultError(RuntimeError):
    """Base class for vault failures. Messages never contain surfaces."""


class UnknownRequestError(VaultError):
    """The request id is unknown or its scope has expired."""


@dataclass(slots=True)
class RequestRecord:
    """Scope of one ``redact()`` call: the only codes ``restore()`` may resolve.

    Attributes:
        created: Unix timestamp of the redaction.
        surfaces: Code -> original surfaces in order of appearance. Restoring the
            redacted text itself reproduces the input exactly; extra occurrences
            produced by a model reuse the first surface.
        literals: ``(canonical_code, original_text)`` for code-like tokens that
            were escaped in the input, in order of appearance.
    """

    created: float
    surfaces: dict[str, list[str]] = field(default_factory=dict)
    literals: list[tuple[str, str]] = field(default_factory=list)

    def __repr__(self) -> str:
        return f"RequestRecord(codes={len(self.surfaces)}, literals={len(self.literals)})"


@dataclass(slots=True)
class VaultState:
    """In-memory, decrypted vault content. Never log or ``repr`` its fields."""

    hmac_key: str = field(default_factory=lambda: secrets.token_hex(32))
    counters: dict[str, int] = field(default_factory=dict)
    entities: dict[str, dict[str, str]] = field(default_factory=dict)
    requests: dict[str, RequestRecord] = field(default_factory=dict)
    roster: list[dict[str, str]] | None = None
    _by_code: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._by_code = {entry["code"]: key for key, entry in self.entities.items()}

    def __repr__(self) -> str:
        return f"VaultState(entities={len(self.entities)}, requests={len(self.requests)})"

    # -- codes -----------------------------------------------------------------------------

    def allocate(self, key: str, entity_type: EntityType, surface: str) -> str:
        """Return the code for ``key``, allocating the next sequential one if new."""
        entry = self.entities.get(key)
        if entry is not None:
            return entry["code"]
        number = self.counters.get(entity_type.value, 0) + 1
        self.counters[entity_type.value] = number
        code = format_code(entity_type, number)
        self.entities[key] = {"code": code, "type": entity_type.value, "surface": surface}
        self._by_code[code] = key
        return code

    def has_code(self, code: str) -> bool:
        """True when ``code`` was ever allocated in this vault."""
        return code in self._by_code

    def display_surface(self, code: str) -> str | None:
        """Canonical surface of a code (first surface seen, or the roster name)."""
        key = self._by_code.get(code)
        return None if key is None else self.entities[key]["surface"]

    # -- request scopes --------------------------------------------------------------------

    def get_request(self, request_id: str, ttl_seconds: float, now: float | None = None) -> RequestRecord:
        """Return a live request scope or raise :class:`UnknownRequestError`."""
        record = self.requests.get(request_id)
        current = time.time() if now is None else now
        if record is None or current - record.created > ttl_seconds:
            raise UnknownRequestError("unknown or expired request id")
        return record

    def purge_expired(self, ttl_seconds: float, now: float | None = None) -> int:
        """Drop request scopes older than the TTL. Returns how many were removed."""
        current = time.time() if now is None else now
        stale = [rid for rid, rec in self.requests.items() if current - rec.created > ttl_seconds]
        for rid in stale:
            del self.requests[rid]
        return len(stale)

    # -- serialization ---------------------------------------------------------------------

    def to_bytes(self) -> bytes:
        """Serialize to JSON bytes (to be encrypted by the caller)."""
        payload: dict[str, Any] = {
            "version": FORMAT_VERSION,
            "hmac_key": self.hmac_key,
            "counters": self.counters,
            "entities": self.entities,
            "requests": {
                rid: {"created": r.created, "surfaces": r.surfaces, "literals": r.literals}
                for rid, r in self.requests.items()
            },
            "roster": self.roster,
        }
        return json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")

    @classmethod
    def from_bytes(cls, data: bytes) -> VaultState:
        """Parse decrypted JSON bytes."""
        raw = json.loads(data.decode("utf-8"))
        if raw.get("version") != FORMAT_VERSION:
            raise VaultError(f"unsupported vault format version {raw.get('version')!r}")
        requests = {
            rid: RequestRecord(
                created=float(r["created"]),
                surfaces={k: list(v) for k, v in r["surfaces"].items()},
                literals=[(str(a), str(b)) for a, b in r["literals"]],
            )
            for rid, r in raw["requests"].items()
        }
        return cls(
            hmac_key=raw["hmac_key"],
            counters=dict(raw["counters"]),
            entities=dict(raw["entities"]),
            requests=requests,
            roster=raw.get("roster"),
        )


class Vault(Protocol):
    """Storage for :class:`VaultState`."""

    def transaction(self) -> AbstractContextManager[VaultState]:
        """Exclusive read-modify-write. Changes are saved only if the block succeeds."""
        ...

    def snapshot(self) -> VaultState:
        """A read-only copy of the current state."""
        ...


@contextmanager
def file_lock(path: Path, *, exclusive: bool) -> Iterator[None]:
    """Advisory ``flock`` on ``<path>.lock`` (created with mode 0600)."""
    lock_path = path.with_name(path.name + ".lock")
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
