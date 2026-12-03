"""llm-pii-pseudonymizer: replace personal data with stable codes before any LLM call.

Quick use::

    from pseudonymizer import MemoryVault, Pseudonymizer, load_roster

    p = Pseudonymizer(MemoryVault(), load_roster("examples/roster.example.csv"))
    res = p.redact("Hola, soy Dovessa Velañeda, madre de Tavren Quillo.")
    res.text      # 'Hola, soy [GUARDIAN_G01], madre de [STUDENT_A01].'
    p.restore(res.text, res.request_id).text   # back to the original, locally
"""

from __future__ import annotations

from pseudonymizer.adapters import (
    AnthropicAdapter,
    ClaudeCliAdapter,
    MockAdapter,
    SafeAnswer,
    safe_llm_call,
)
from pseudonymizer.engine import (
    EntityRef,
    ForeignCodeError,
    Pseudonymizer,
    PseudonymizerError,
    RedactionResult,
    RestoreResult,
)
from pseudonymizer.roster import Roster, load_roster
from pseudonymizer.spans import EntityType
from pseudonymizer.vault import AgeVault, MemoryVault, UnknownRequestError, VaultError

__version__ = "0.1.0"

__all__ = [
    "AgeVault",
    "AnthropicAdapter",
    "ClaudeCliAdapter",
    "EntityRef",
    "EntityType",
    "ForeignCodeError",
    "MemoryVault",
    "MockAdapter",
    "Pseudonymizer",
    "PseudonymizerError",
    "RedactionResult",
    "RestoreResult",
    "Roster",
    "SafeAnswer",
    "UnknownRequestError",
    "VaultError",
    "__version__",
    "load_roster",
    "safe_llm_call",
]
