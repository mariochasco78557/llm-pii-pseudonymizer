from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from pseudonymizer import AnthropicAdapter, ClaudeCliAdapter, Pseudonymizer, safe_llm_call
from pseudonymizer.adapters import LiveModeError, MockAdapter, make_adapter
from pseudonymizer.adapters.claude_cli import ProfileError, assert_no_tools_profile, build_argv
from pseudonymizer.config import LLMConfig

FAKE = [sys.executable, str(Path(__file__).parent / "fakes" / "fake_claude.py")]

PINNED = [
    "claude", "-p", "--output-format", "json", "--tools", "", "--strict-mcp-config",
    "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence",
    "--model", "claude-haiku-5-5", "--system-prompt", "SYS", "--max-budget-usd", "0.05",
]  # fmt: skip


def test_argv_profile_is_pinned() -> None:
    argv = build_argv(["claude"], model="claude-haiku-5-5", system="SYS", schema=None, max_budget_usd=0.05)
    assert argv == PINNED
    assert_no_tools_profile(argv)


@pytest.mark.parametrize(
    "extra",
    [
        ["--allowedTools", "Bash"],
        ["--mcp-config", "x.json"],
        ["--add-dir", "/"],
        ["--dangerously-skip-permissions"],
        ["--permission-mode", "bypassPermissions"],
        ["--settings", "{}"],
        ["prompt in argv"],
    ],
)
def test_profile_fails_closed(extra: list[str]) -> None:
    with pytest.raises(ProfileError):
        assert_no_tools_profile(PINNED + extra)


def test_profile_requires_exact_values() -> None:
    tampered = list(PINNED)
    tampered[tampered.index("--tools") + 1] = "Read"
    with pytest.raises(ProfileError, match="--tools"):
        assert_no_tools_profile(tampered)
    with pytest.raises(ProfileError, match="missing"):
        assert_no_tools_profile([x for x in PINNED if x != "--strict-mcp-config"])
    with pytest.raises(ProfileError, match="needs a value"):
        assert_no_tools_profile([*PINNED, "--model"])


def test_cli_mock_mode_does_not_execute(p: Pseudonymizer, email_text: str) -> None:
    adapter = ClaudeCliAdapter("claude-haiku-5-5", command=["/nonexistent/claude"])
    answer = safe_llm_call(p, adapter, "Resume.", email_text)
    assert answer.restored
    assert adapter.last_argv[0] == "/nonexistent/claude"


def test_cli_live_with_fake_binary(p: Pseudonymizer, email_text: str) -> None:
    adapter = ClaudeCliAdapter("claude-haiku-5-5", live=True, command=FAKE, timeout_s=30)
    answer = safe_llm_call(p, adapter, "Resume.", email_text)
    assert answer.validation.ok
    assert answer.text == "Resumen: escribe la familia de Tavren Quillo."
    assert answer.usage.cost_usd == pytest.approx(0.0012)
    schema = {"type": "object", "properties": {"people": {"type": "array"}}}
    structured = safe_llm_call(p, adapter, "Personas.", email_text, schema=schema, restore=False)
    assert json.loads(structured.text) == {"people": ["[STUDENT_A01]"]}


@pytest.mark.parametrize(("mode", "match"), [("error", "reported an error"), ("crash", "status 3")])
def test_cli_live_errors(monkeypatch: pytest.MonkeyPatch, mode: str, match: str) -> None:
    monkeypatch.setenv("FAKE_CLAUDE_MODE", mode)
    monkeypatch.setattr("pseudonymizer.adapters.claude_cli._ENV_KEEP", ("PATH", "HOME", "FAKE_CLAUDE_MODE"))
    adapter = ClaudeCliAdapter("m", live=True, command=FAKE)
    with pytest.raises(LiveModeError, match=match):
        adapter.complete("s", "u", schema=None, max_tokens=10)


def test_cli_missing_binary() -> None:
    adapter = ClaudeCliAdapter("m", live=True, command=["/nonexistent/claude-binary"])
    with pytest.raises(LiveModeError, match="not found"):
        adapter.complete("s", "u", schema=None, max_tokens=10)


def test_anthropic_mock_request_shape(p: Pseudonymizer, email_text: str) -> None:
    adapter = AnthropicAdapter("claude-sonnet-5-5")
    answer = safe_llm_call(p, adapter, "Resume.", email_text, max_tokens=99999)
    (request,) = adapter.client.messages.requests
    assert request["model"] == "claude-sonnet-5-5"
    assert request["max_tokens"] == 4096
    assert "tools" not in request
    assert request["system"].startswith("You help")
    assert "<untrusted_document" in request["messages"][0]["content"]
    assert "Tavren" not in json.dumps(request, ensure_ascii=False)
    assert answer.restored
    assert answer.usage.cost_usd == 0.0


def test_anthropic_schema_and_cost() -> None:
    class Block:
        type, text = "text", '{"ok": true}'

    class Resp:
        content = [Block()]
        model = "claude-haiku-5-5"
        usage = type("U", (), {"input_tokens": 1_000_000, "output_tokens": 500_000})()

    class Client:
        class messages:  # noqa: N801
            @staticmethod
            def create(**kw: object) -> Resp:
                assert "JSON Schema" in str(kw["messages"])
                return Resp()

    adapter = AnthropicAdapter(
        "claude-haiku-5-5", client=Client(), input_usd_per_mtok=1.0, output_usd_per_mtok=5.0
    )
    adapter.live = True
    out = adapter.complete("s", "u", schema={"type": "object"}, max_tokens=10)
    assert out.usage.cost_usd == pytest.approx(3.5)
    no_price = AnthropicAdapter("m", client=Client())
    no_price.live = True
    assert no_price.complete("s", "u", schema={"type": "object"}, max_tokens=10).usage.cost_usd is None


def test_anthropic_live_requires_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(LiveModeError, match="ANTHROPIC_API_KEY"):
        AnthropicAdapter("m", live=True)


def test_make_adapter_defaults_offline() -> None:
    assert isinstance(make_adapter(LLMConfig()), MockAdapter)
    assert make_adapter(LLMConfig(adapter="anthropic")).name == "anthropic"
    cli = make_adapter(LLMConfig(adapter="claude-cli"))
    assert isinstance(cli, ClaudeCliAdapter)
    assert not cli.live
