"""In-memory vault for tests, evals and the demo. It refuses to persist."""

from __future__ import annotations

import copy
from collections.abc import Iterator
from contextlib import contextmanager

from pseudonymizer.vault.base import VaultError, VaultState

__all__ = ["MemoryVault"]


class MemoryVault:
    """Keeps :class:`VaultState` in process memory only."""

    def __init__(self, state: VaultState | None = None) -> None:
        self._state = state or VaultState()

    @contextmanager
    def transaction(self) -> Iterator[VaultState]:
        """Yield a working copy; commit it only if the block does not raise."""
        working = copy.deepcopy(self._state)
        yield working
        self._state = working

    def snapshot(self) -> VaultState:
        """Return a deep copy of the state."""
        return copy.deepcopy(self._state)

    def persist(self) -> None:
        """Always fails: a memory vault must never be written to disk."""
        raise VaultError("MemoryVault cannot be persisted; use AgeVault")
