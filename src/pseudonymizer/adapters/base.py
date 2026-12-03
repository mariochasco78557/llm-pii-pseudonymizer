"""Adapter protocol and the single safe entry point for LLM calls.

``safe_llm_call`` is the only function in this package that sends text to a
model. Its order of operations is fixed:

redact -> envelope -> adapter.complete -> validate_output -> restore (local)
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from pseudonymizer.engine import Pseudonymizer
from pseudonymizer.envelope import (
    SYSTEM_PROMPT,
    ValidationResult,
    build_user_turn,
    injection_flags,
    validate_output,
    wrap_document,
)
from pseudonymizer.safe_log import get_logger, log_call

__all__ = ["Completion", "LLMAdapter", "LiveModeError", "SafeAnswer", "Usage", "safe_llm_call"]


class LiveModeError(RuntimeError):
    """A live adapter was used without explicit opt-in or credentials."""


@dataclass(frozen=True, slots=True)
class Usage:
    """Token usage and, when pricing is configured or reported, cost in USD."""

    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None


@dataclass(frozen=True, slots=True)
class Completion:
    """Raw model answer (still pseudonymized)."""

    text: str
    model: str
    usage: Usage = field(default_factory=Usage)


class LLMAdapter(Protocol):
    """Anything that can complete a (system, user) pair with no tools."""

    name: str
    model: str

    def complete(
        self, system: str, user: str, *, schema: dict[str, Any] | None, max_tokens: int
    ) -> Completion:
        """Return the model answer for one single-turn, tool-free request."""
        ...


@dataclass(frozen=True, slots=True)
class SafeAnswer:
    """Result of :func:`safe_llm_call`.

    ``text`` is restored only if validation passed and ``restore`` was requested;
    otherwise it is the pseudonymized model output.
    """

    text: str
    restored: bool
    request_id: str
    flags: dict[str, int]
    validation: ValidationResult
    usage: Usage
    redacted_input: str = field(repr=False)
    model_output: str = field(repr=False, default="")


def safe_llm_call(
    pseudonymizer: Pseudonymizer,
    adapter: LLMAdapter,
    instruction: str,
    document: str,
    *,
    schema: dict[str, Any] | None = None,
    restore: bool = True,
    max_tokens: int = 1024,
    allow_urls: bool = False,
    logger: logging.Logger | None = None,
) -> SafeAnswer:
    """Run one LLM call on ``document`` without the model ever seeing who anyone is.

    The instruction is trusted operator text; it is checked too, and any entity
    in it makes the call fail closed.
    """
    log = logger or get_logger((*pseudonymizer.detectors[:1],))
    if pseudonymizer.scan(instruction):
        raise ValueError("the instruction contains personal data; put it in the document instead")
    started = time.monotonic()
    redaction = pseudonymizer.redact(document)
    flags = injection_flags(redaction.text)
    envelope = wrap_document(redaction.text, redaction.request_id[:8])
    completion = adapter.complete(
        SYSTEM_PROMPT, build_user_turn(instruction, envelope), schema=schema, max_tokens=max_tokens
    )
    validation = validate_output(completion.text, redaction.codes, schema=schema, allow_urls=allow_urls)
    text, restored = completion.text, False
    if restore and validation.ok:
        result = pseudonymizer.restore(completion.text, redaction.request_id, strict=True)
        text, restored = result.text, True
    log_call(
        log,
        {
            "event": "llm_call",
            "request_id": redaction.request_id,
            "adapter": adapter.name,
            "model": completion.model,
            "latency_ms": round((time.monotonic() - started) * 1000),
            "counts_by_type": redaction.counts_by_type(),
            "injection_flags": flags,
            "validation_result": "pass" if validation.ok else "fail",
            "validation_problems": list(validation.problems),
            "input_hmac": pseudonymizer.input_hmac(document),
            "input_tokens": completion.usage.input_tokens,
            "output_tokens": completion.usage.output_tokens,
            "cost_usd": completion.usage.cost_usd,
        },
    )
    return SafeAnswer(
        text=text,
        restored=restored,
        request_id=redaction.request_id,
        flags=flags,
        validation=validation,
        usage=completion.usage,
        redacted_input=redaction.text,
        model_output=completion.text,
    )
