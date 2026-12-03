"""Anthropic Messages API adapter (optional extra: ``[anthropic]``).

Mock by default: without ``live=True`` it builds the exact request it would
send and answers through an in-process fake client, so examples and CI run
with no key and no network. Live mode needs both ``live=True`` and
``ANTHROPIC_API_KEY`` in the environment.

The system prompt is fixed in code. The document travels only inside the
envelope in the user turn. No tools are ever passed. ``max_tokens`` is capped
by configuration, and every call records usage and (if prices are configured)
cost.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any

from pseudonymizer.adapters.base import Completion, LiveModeError, Usage
from pseudonymizer.adapters.mock import MockAdapter

__all__ = ["AnthropicAdapter"]

MAX_TOKENS_CAP = 4096


@dataclass
class _FakeBlock:
    text: str
    type: str = "text"


@dataclass
class _FakeUsage:
    input_tokens: int
    output_tokens: int


@dataclass
class _FakeResponse:
    content: list[_FakeBlock]
    usage: _FakeUsage
    model: str
    stop_reason: str = "end_turn"


@dataclass
class _FakeMessages:
    """Mimics ``client.messages`` and records every request for inspection."""

    requests: list[dict[str, Any]] = field(default_factory=list)

    def create(self, **kwargs: Any) -> _FakeResponse:
        self.requests.append(kwargs)
        if "tools" in kwargs:
            raise AssertionError("tools must never be sent")
        answer = MockAdapter().complete(
            kwargs["system"], kwargs["messages"][0]["content"], schema=None, max_tokens=kwargs["max_tokens"]
        )
        return _FakeResponse(
            content=[_FakeBlock(answer.text)],
            usage=_FakeUsage(answer.usage.input_tokens, answer.usage.output_tokens),
            model=kwargs["model"],
        )


@dataclass
class _FakeClient:
    messages: _FakeMessages = field(default_factory=_FakeMessages)


class AnthropicAdapter:
    """Single-turn, tool-free Messages API call."""

    name = "anthropic"

    def __init__(
        self,
        model: str,
        *,
        live: bool = False,
        client: Any | None = None,
        input_usd_per_mtok: float | None = None,
        output_usd_per_mtok: float | None = None,
        timeout_s: float = 60.0,
    ) -> None:
        self.model = model
        self.live = live
        self._prices = (input_usd_per_mtok, output_usd_per_mtok)
        if client is not None:
            self.client = client
        elif live:
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise LiveModeError("live mode needs ANTHROPIC_API_KEY in the environment")
            try:
                import anthropic
            except ImportError as exc:
                raise LiveModeError(
                    "install the extra: pip install 'llm-pii-pseudonymizer[anthropic]'"
                ) from exc
            self.client = anthropic.Anthropic(timeout=timeout_s, max_retries=2)
        else:
            self.client = _FakeClient()

    def build_request(
        self, system: str, user: str, *, schema: dict[str, Any] | None, max_tokens: int
    ) -> dict[str, Any]:
        """Return the keyword arguments for ``client.messages.create``."""
        if schema is not None:
            user += (
                "\n\nReturn only a JSON value that matches this JSON Schema, with no prose:\n"
                + json.dumps(schema, ensure_ascii=False)
            )
        return {
            "model": self.model,
            "max_tokens": min(max_tokens, MAX_TOKENS_CAP),
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }

    def complete(
        self, system: str, user: str, *, schema: dict[str, Any] | None, max_tokens: int
    ) -> Completion:
        """Call the Messages API (or the fake client) and normalize the answer."""
        request = self.build_request(system, user, schema=schema, max_tokens=max_tokens)
        response = self.client.messages.create(**request)
        text = "".join(block.text for block in response.content if getattr(block, "type", "") == "text")
        usage = Usage(
            input_tokens=int(response.usage.input_tokens),
            output_tokens=int(response.usage.output_tokens),
            cost_usd=self._cost(int(response.usage.input_tokens), int(response.usage.output_tokens)),
        )
        return Completion(text=text.strip(), model=str(response.model), usage=usage)

    def _cost(self, input_tokens: int, output_tokens: int) -> float | None:
        if not self.live:
            return 0.0
        price_in, price_out = self._prices
        if price_in is None or price_out is None:
            return None
        return round(input_tokens / 1e6 * price_in + output_tokens / 1e6 * price_out, 6)
