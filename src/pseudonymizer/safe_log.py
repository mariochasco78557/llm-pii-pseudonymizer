"""PII-free structured logging.

Two layers:

1. :func:`log_call` accepts only a fixed set of fields (counts, ids, timings),
   so call sites cannot log text by accident.
2. :class:`RedactingFilter` runs the structured and name detectors over every
   formatted record and replaces hits with ``[REDACTED_<TYPE>]``. It is the
   last line of defence, applied to all handlers it is attached to.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from typing import Any

from pseudonymizer.detectors import Detector
from pseudonymizer.detectors.structured import StructuredDetector
from pseudonymizer.spans import resolve_overlaps

__all__ = ["ALLOWED_FIELDS", "JsonFormatter", "RedactingFilter", "get_logger", "log_call"]

LOGGER_NAME = "pseudonymizer"

#: The only keys :func:`log_call` will emit.
ALLOWED_FIELDS = frozenset(
    {
        "event", "request_id", "adapter", "model", "latency_ms", "counts_by_type",
        "injection_flags", "validation_result", "validation_problems", "input_hmac",
        "input_tokens", "output_tokens", "cost_usd", "unresolved_codes", "foreign_codes",
    }
)  # fmt: skip


def scrub(text: str, detectors: tuple[Detector, ...]) -> str:
    """Replace every detected span in ``text`` with ``[REDACTED_<TYPE>]``."""
    spans = []
    for detector in detectors:
        spans.extend(detector.detect(text))
    out, pos = [], 0
    for span in resolve_overlaps(spans):
        if span.type is None:
            continue
        out.append(text[pos : span.start])
        out.append(f"[REDACTED_{span.type.value}]")
        pos = span.end
    out.append(text[pos:])
    return "".join(out)


class RedactingFilter(logging.Filter):
    """Fail-closed filter: rewrites ``record.msg`` with all hits redacted."""

    def __init__(self, detectors: tuple[Detector, ...] | None = None) -> None:
        super().__init__()
        self.detectors: tuple[Detector, ...] = detectors or (StructuredDetector(),)

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            message = "<unformattable log record>"
        record.msg = scrub(message, self.detectors)
        record.args = None
        if record.exc_info:
            # Tracebacks may embed values; keep only the exception type.
            exc_type = record.exc_info[0]
            record.msg += f" [exception: {exc_type.__name__ if exc_type else 'unknown'}]"
            record.exc_info = None
            record.exc_text = None
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": round(record.created, 3),
            "level": record.levelname,
            "logger": record.name,
        }
        try:
            payload.update(json.loads(record.getMessage()))
        except (ValueError, TypeError):
            payload["message"] = record.getMessage()
        return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def get_logger(detectors: tuple[Detector, ...] | None = None) -> logging.Logger:
    """Return the package logger with the redacting filter attached once."""
    logger = logging.getLogger(LOGGER_NAME)
    if not any(isinstance(f, RedactingFilter) for f in logger.filters):
        logger.addFilter(RedactingFilter(detectors))
    return logger


def log_call(logger: logging.Logger, fields: Mapping[str, Any], level: int = logging.INFO) -> None:
    """Emit one JSON line with whitelisted fields only.

    Raises:
        ValueError: a field outside :data:`ALLOWED_FIELDS` was passed.
    """
    unknown = sorted(set(fields) - ALLOWED_FIELDS)
    if unknown:
        raise ValueError(f"refusing to log non-whitelisted fields: {unknown}")
    logger.log(level, json.dumps(dict(fields), ensure_ascii=False, sort_keys=True, default=str))
