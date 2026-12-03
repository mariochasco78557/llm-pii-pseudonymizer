"""Re-identification vault: code table, request scopes and key handling."""

from pseudonymizer.vault.age_vault import AgeVault
from pseudonymizer.vault.base import (
    RequestRecord,
    UnknownRequestError,
    Vault,
    VaultError,
    VaultState,
)
from pseudonymizer.vault.memory_vault import MemoryVault

__all__ = [
    "AgeVault",
    "MemoryVault",
    "RequestRecord",
    "UnknownRequestError",
    "Vault",
    "VaultError",
    "VaultState",
]
