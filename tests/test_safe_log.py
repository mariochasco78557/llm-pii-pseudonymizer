from __future__ import annotations

import json
import logging

import pytest

from pseudonymizer import MockAdapter, Pseudonymizer, safe_llm_call
from pseudonymizer.detectors.names import NameDetector
from pseudonymizer.detectors.structured import StructuredDetector
from pseudonymizer.roster import Roster
from pseudonymizer.safe_log import JsonFormatter, RedactingFilter, get_logger, log_call

SURFACES = [
    "Tavren",
    "Quillo",
    "Velañeda",
    "Dovessa",
    "600 00 00 01",
    "familia.quillo@example.org",
    "12345678Z",
    "Irvasen",
]


def test_safe_llm_call_logs_no_surfaces(
    p: Pseudonymizer, email_text: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="pseudonymizer"):
        safe_llm_call(p, MockAdapter(), "Resume el correo.", email_text)
    assert caplog.records
    blob = "\n".join(r.getMessage() for r in caplog.records)
    for surface in SURFACES:
        assert surface not in blob
    record = json.loads(caplog.records[-1].getMessage())
    assert record["counts_by_type"]["GUARDIAN"] == 3
    assert len(record["input_hmac"]) == 32


def test_filter_is_last_resort(roster: Roster, caplog: pytest.LogCaptureFixture) -> None:
    logger = logging.getLogger("pseudonymizer.test_filter")
    logger.addFilter(RedactingFilter((StructuredDetector(), NameDetector(roster))))
    with caplog.at_level(logging.INFO, logger="pseudonymizer.test_filter"):
        logger.info("oops %s llamó desde %s", "Tavren Quillo", "600 00 00 01")
        try:
            raise ValueError("12345678Z")
        except ValueError:
            logger.exception("fallo con familia.quillo@example.org")
    blob = "\n".join(r.getMessage() for r in caplog.records)
    for surface in ["Tavren", "600 00 00 01", "familia.quillo", "12345678Z"]:
        assert surface not in blob
    assert "[REDACTED_STUDENT]" in blob
    assert "[exception: ValueError]" in blob


def test_log_call_whitelist() -> None:
    with pytest.raises(ValueError, match="non-whitelisted"):
        log_call(get_logger(), {"text": "Tavren"})


def test_json_formatter() -> None:
    rec = logging.LogRecord("pseudonymizer", logging.INFO, "f", 1, '{"event": "x"}', None, None)
    assert json.loads(JsonFormatter().format(rec))["event"] == "x"
    rec2 = logging.LogRecord("pseudonymizer", logging.INFO, "f", 1, "plain", None, None)
    assert json.loads(JsonFormatter().format(rec2))["message"] == "plain"
