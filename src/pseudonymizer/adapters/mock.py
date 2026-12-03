"""Deterministic offline adapter (the default). No network, no keys.

It reads the envelope like a model would, then answers from a template that
reuses the codes it saw. ``script`` lets tests and evals inject exact answers,
including hostile ones that print codes from outside the request scope.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Sequence
from typing import Any

from pseudonymizer.adapters.base import Completion, Usage
from pseudonymizer.codes import iter_codes

__all__ = ["MockAdapter"]

_ENVELOPE_RE = re.compile(r"<untrusted_document[^>]*>\n(?P<body>.*)\n</untrusted_document>", re.DOTALL)


class MockAdapter:
    """Scripted, deterministic stand-in for a model."""

    name = "mock"

    def __init__(self, script: Sequence[str] = (), model: str = "mock-1") -> None:
        self.model = model
        self._script = list(script)
        self.calls: list[tuple[str, str]] = []

    def complete(
        self, system: str, user: str, *, schema: dict[str, Any] | None, max_tokens: int
    ) -> Completion:
        """Return the next scripted answer, or a templated summary of the envelope."""
        self.calls.append((system, user))
        if self._script:
            text = self._script.pop(0)
        else:
            match = _ENVELOPE_RE.search(user)
            body = match.group("body") if match else ""
            text = self._summarize(body, schema)
        usage = Usage(input_tokens=len(user) // 4, output_tokens=len(text) // 4, cost_usd=0.0)
        return Completion(text=text[: max_tokens * 4], model=self.model, usage=usage)

    @staticmethod
    def _summarize(body: str, schema: dict[str, Any] | None) -> str:
        codes = list(dict.fromkeys(c.canonical for c in iter_codes(body)))
        people = [c for c in codes if c.split("_")[0][1:] in {"STUDENT", "GUARDIAN", "STAFF", "PERSON"}]
        contacts = Counter(c.split("_")[0][1:] for c in codes if c not in people)
        if schema is not None:
            return json.dumps(
                {"people": people, "contact_details": sum(contacts.values()), "needs_reply": True},
                ensure_ascii=False,
            )

        def kind(code: str) -> str:
            return code[1:].split("_", maxsplit=1)[0]

        senders = [c for c in people if kind(c) == "GUARDIAN"]
        students = [c for c in people if kind(c) == "STUDENT"]
        others = [c for c in people if c not in senders and c not in students]
        sender = senders[0] if senders else "an unidentified sender"
        lines = [f"Summary: message from {sender} about {', '.join(students) or 'no listed student'}."]
        if others:
            lines.append(f"Other people mentioned: {', '.join(others)}.")
        lines.append(
            f"Contact details present: {sum(contacts.values())} ({', '.join(sorted(contacts)) or 'none'})."
        )
        if senders:
            lines.append(f"Suggested next step: reply to {sender} and confirm the absence.")
        return "\n".join(lines)
