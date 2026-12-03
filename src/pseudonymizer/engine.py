"""The pseudonymizer: ``redact`` before the LLM, ``restore`` after it, locally.

``restore`` is request-scoped (ADR 0004): it resolves only the codes that were
emitted for that request. A prompt-injected model that prints ``[STUDENT_A01]``
cannot make the local render attribute text to a person who was never in the
input.
"""

from __future__ import annotations

import hashlib
import hmac
import time
import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pseudonymizer.codes import LITERAL_RE, find_code_like, iter_codes, literal_token, surface_key
from pseudonymizer.config import Config, load_config
from pseudonymizer.detectors import Detector
from pseudonymizer.detectors.address import AddressDetector
from pseudonymizer.detectors.names import NameDetector
from pseudonymizer.detectors.structured import StructuredDetector
from pseudonymizer.roster import Roster, load_roster, parse_roster
from pseudonymizer.spans import EntityType, Span, resolve_overlaps
from pseudonymizer.vault.base import RequestRecord, Vault, VaultState

__all__ = [
    "EntityRef",
    "ForeignCodeError",
    "Pseudonymizer",
    "PseudonymizerError",
    "RedactionResult",
    "RestoreResult",
]


class PseudonymizerError(RuntimeError):
    """Base error. Messages carry counts and codes, never surfaces."""


class ForeignCodeError(PseudonymizerError):
    """The text to restore contains codes outside the request scope."""

    def __init__(self, codes: Sequence[str]) -> None:
        self.codes = tuple(codes)
        super().__init__(f"{len(self.codes)} code(s) outside the request scope: {', '.join(self.codes)}")


@dataclass(frozen=True, slots=True)
class EntityRef:
    """A redacted entity: its code, type and offsets in the *input* text."""

    code: str
    type: EntityType
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class RedactionResult:
    """Output of :meth:`Pseudonymizer.redact`. Safe to log: holds no surfaces."""

    text: str
    request_id: str
    entities: tuple[EntityRef, ...]
    literals_escaped: int = 0

    def counts_by_type(self) -> dict[str, int]:
        """Number of redacted entities per type."""
        return dict(Counter(e.type.value for e in self.entities))

    @property
    def codes(self) -> frozenset[str]:
        """Codes in this request's scope."""
        return frozenset(e.code for e in self.entities)

    def __repr__(self) -> str:
        return (
            f"RedactionResult(request_id={self.request_id!r}, entities={len(self.entities)}, "
            f"counts={self.counts_by_type()})"
        )


@dataclass(frozen=True, slots=True)
class RestoreResult:
    """Output of :meth:`Pseudonymizer.restore`.

    Attributes:
        text: Re-identified text.
        resolved: Number of code occurrences replaced by a surface.
        unresolved: Codes outside the request scope, left as-is.
        foreign: The subset of ``unresolved`` that belong to *other* requests or
            people in the vault (a strong prompt-injection signal).
    """

    text: str
    resolved: int
    unresolved: tuple[str, ...]
    foreign: tuple[str, ...]

    def __repr__(self) -> str:
        return (
            f"RestoreResult(resolved={self.resolved}, unresolved={len(self.unresolved)}, "
            f"foreign={len(self.foreign)})"
        )


class Pseudonymizer:
    """Deterministic, local pseudonymization with an encrypted re-identification map."""

    def __init__(
        self,
        vault: Vault,
        roster: Roster | None = None,
        *,
        request_ttl_hours: float = 24.0,
        gazetteer: frozenset[str] | None = None,
        extra_detectors: Sequence[Detector] = (),
    ) -> None:
        if roster is None:
            rows = vault.snapshot().roster
            roster = parse_roster(rows, list(rows[0])) if rows else Roster()
        self.vault = vault
        self.roster = roster
        self.ttl_seconds = request_ttl_hours * 3600
        self.detectors: tuple[Detector, ...] = (
            StructuredDetector(),
            AddressDetector(),
            NameDetector(roster, gazetteer),
            *extra_detectors,
        )

    def __repr__(self) -> str:
        return f"Pseudonymizer(roster={len(self.roster)}, detectors={len(self.detectors)})"

    @classmethod
    def from_config(cls, config: Config | Path | str | None = None) -> Pseudonymizer:
        """Build from a config object or TOML path, loading the age identity."""
        from pseudonymizer.vault.age_vault import AgeVault
        from pseudonymizer.vault.keys import load_identity, load_recipients

        cfg = config if isinstance(config, Config) else load_config(config)
        key = load_identity(
            cfg.vault.identity_source,
            vault_id=cfg.vault.vault_id,
            identity_file=cfg.vault.identity_file,
            credential_name=cfg.vault.credential_name,
        )
        vault = AgeVault(cfg.vault.path, key, load_recipients(cfg.vault.recipients_file))
        roster = None
        if not vault.snapshot().roster and cfg.roster_path is not None:
            roster = load_roster(cfg.roster_path)
        return cls(vault, roster, request_ttl_hours=cfg.vault.request_ttl_hours)

    # -- detection -------------------------------------------------------------------------

    def detect(self, text: str) -> list[Span]:
        """Run every detector and resolve overlaps. Includes escaped-literal spans."""
        spans = find_code_like(text)
        for detector in self.detectors:
            spans.extend(detector.detect(text))
        return resolve_overlaps(spans)

    def scan(self, text: str) -> dict[str, int]:
        """Count entities per type without touching the vault."""
        return dict(Counter(s.type.value for s in self.detect(text) if s.type is not None))

    def input_hmac(self, text: str) -> str:
        """Keyed fingerprint of an input, for dedupe in logs without content."""
        key = bytes.fromhex(self.vault.snapshot().hmac_key)
        return hmac.new(key, text.encode("utf-8"), hashlib.sha256).hexdigest()[:32]

    # -- redact / restore --------------------------------------------------------------------

    def redact(self, text: str) -> RedactionResult:
        """Replace every detected entity with its stable code."""
        spans = self.detect(text)
        request_id = str(uuid.uuid4())
        with self.vault.transaction() as state:
            state.purge_expired(self.ttl_seconds)
            record = RequestRecord(created=time.time())
            parts: list[str] = []
            refs: list[EntityRef] = []
            pos = 0
            for span in spans:
                parts.append(text[pos : span.start])
                surface = text[span.start : span.end]
                if span.type is None:
                    token = literal_token(span.key or "")
                    record.literals.append((token, surface))
                    parts.append(token)
                else:
                    code = self._allocate(state, span, surface)
                    record.surfaces.setdefault(code, []).append(surface)
                    refs.append(EntityRef(code, span.type, span.start, span.end))
                    parts.append(code)
                pos = span.end
            parts.append(text[pos:])
            state.requests[request_id] = record
        return RedactionResult("".join(parts), request_id, tuple(refs), len(record.literals))

    def _allocate(self, state: VaultState, span: Span, surface: str) -> str:
        assert span.type is not None
        if span.key and span.key.startswith("roster:"):
            person = self.roster.get(span.key.removeprefix("roster:"))
            display = person.display_name if person else surface
            return state.allocate(span.key, span.type, display)
        return state.allocate(span.key or surface_key(span.type, surface), span.type, surface)

    def restore(self, text: str, request_id: str, *, strict: bool = True) -> RestoreResult:
        """Re-identify ``text`` using only the codes of ``request_id``.

        Raises:
            UnknownRequestError: unknown or expired request id.
            ForeignCodeError: ``strict`` and a code outside the scope was found.
        """
        state = self.vault.snapshot()
        record = state.get_request(request_id, self.ttl_seconds)
        matches: list[tuple[int, int, str, bool]] = [
            (c.start, c.end, c.canonical, False) for c in iter_codes(text)
        ]
        matches += [(m.start(), m.end(), m.group(0), True) for m in LITERAL_RE.finditer(text)]
        matches.sort()

        used: Counter[str] = Counter()
        literal_pool: dict[str, list[str]] = {}
        for token, original in record.literals:
            literal_pool.setdefault(token, []).append(original)
        parts: list[str] = []
        unresolved: list[str] = []
        resolved, pos = 0, 0
        for start, end, value, is_literal in matches:
            if start < pos:
                continue
            parts.append(text[pos:start])
            if is_literal:
                pool = literal_pool.get(value)
                parts.append(pool[min(used[value], len(pool) - 1)] if pool else value)
                used[value] += 1
            elif value in record.surfaces:
                surfaces = record.surfaces[value]
                idx = used[value]
                parts.append(surfaces[idx] if idx < len(surfaces) else surfaces[0])
                used[value] += 1
                resolved += 1
            else:
                unresolved.append(value)
                parts.append(text[start:end])
            pos = end
        parts.append(text[pos:])
        unique = tuple(dict.fromkeys(unresolved))
        foreign = tuple(c for c in unique if state.has_code(c))
        if strict and unique:
            raise ForeignCodeError(unique)
        return RestoreResult("".join(parts), resolved, unique, foreign)
