"""LLM adapters. Every adapter is single-turn and tool-free; mock is the default."""

from __future__ import annotations

from pseudonymizer.adapters.anthropic_sdk import AnthropicAdapter
from pseudonymizer.adapters.base import (
    Completion,
    LiveModeError,
    LLMAdapter,
    SafeAnswer,
    Usage,
    safe_llm_call,
)
from pseudonymizer.adapters.claude_cli import ClaudeCliAdapter
from pseudonymizer.adapters.mock import MockAdapter
from pseudonymizer.config import LLMConfig

__all__ = [
    "AnthropicAdapter",
    "ClaudeCliAdapter",
    "Completion",
    "LLMAdapter",
    "LiveModeError",
    "MockAdapter",
    "SafeAnswer",
    "Usage",
    "make_adapter",
    "safe_llm_call",
]


def make_adapter(config: LLMConfig, *, live: bool = False) -> LLMAdapter:
    """Build the adapter named in ``config``. ``live=False`` keeps every adapter offline."""
    if config.adapter == "anthropic":
        return AnthropicAdapter(
            config.model,
            live=live,
            input_usd_per_mtok=config.input_usd_per_mtok,
            output_usd_per_mtok=config.output_usd_per_mtok,
            timeout_s=config.timeout_s,
        )
    if config.adapter == "claude-cli":
        return ClaudeCliAdapter(
            config.model,
            live=live,
            command=(config.claude_binary,),
            timeout_s=config.timeout_s,
            max_budget_usd=config.max_budget_usd,
        )
    return MockAdapter()
