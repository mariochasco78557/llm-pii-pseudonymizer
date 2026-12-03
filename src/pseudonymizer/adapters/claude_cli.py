"""``claude -p`` adapter with a pinned, tool-free argv profile.

The profile was checked against ``claude --help`` (Claude Code 2.1.326):

* ``-p --output-format json``: one JSON result on stdout.
* ``--tools ""``: no built-in tools at all.
* ``--strict-mcp-config`` with no ``--mcp-config``: no MCP servers.
* ``--setting-sources ""``: ignore user, project and local settings files.
* ``--disable-slash-commands``: no skills or commands.
* ``--no-session-persistence``: nothing saved to disk.
* ``--system-prompt``: replaces the default prompt with ours.
* ``--max-budget-usd``: hard spending cap per call.

The prompt goes through stdin, never argv (argv is visible in ``ps``). The
process runs in an empty temporary directory with a minimal environment.
:func:`assert_no_tools_profile` is an allowlist: any flag not listed here
(``--allowedTools``, ``--mcp-config``, ``--add-dir``, a permission mode...)
fails closed before anything is executed.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from collections.abc import Sequence
from typing import Any

from pseudonymizer.adapters.base import Completion, LiveModeError, Usage
from pseudonymizer.adapters.mock import MockAdapter

__all__ = ["ClaudeCliAdapter", "ProfileError", "assert_no_tools_profile", "build_argv"]

#: Flags that must be present, with their exact values (None = boolean flag).
REQUIRED_FLAGS: dict[str, str | None] = {
    "-p": None,
    "--output-format": "json",
    "--tools": "",
    "--strict-mcp-config": None,
    "--setting-sources": "",
    "--disable-slash-commands": None,
    "--no-session-persistence": None,
}
#: Flags that may be present and take a value.
OPTIONAL_VALUE_FLAGS = frozenset({"--model", "--system-prompt", "--json-schema", "--max-budget-usd"})
_ENV_KEEP = ("PATH", "HOME", "USER", "LANG", "LC_ALL", "ANTHROPIC_API_KEY")


class ProfileError(RuntimeError):
    """The argv would give the model tools, MCP servers, settings or a prompt in argv."""


def build_argv(
    command: Sequence[str],
    *,
    model: str,
    system: str,
    schema: dict[str, Any] | None,
    max_budget_usd: float,
) -> list[str]:
    """Return the pinned argv for one tool-free ``claude -p`` call."""
    argv = [*command]
    for flag, value in REQUIRED_FLAGS.items():
        argv.append(flag)
        if value is not None:
            argv.append(value)
    argv += ["--model", model, "--system-prompt", system, "--max-budget-usd", f"{max_budget_usd:.2f}"]
    if schema is not None:
        argv += ["--json-schema", json.dumps(schema, separators=(",", ":"))]
    return argv


def assert_no_tools_profile(argv: Sequence[str], prefix_len: int = 1) -> None:
    """Fail closed unless ``argv[prefix_len:]`` is exactly the allowed profile."""
    seen: dict[str, str | None] = {}
    args = list(argv[prefix_len:])
    i = 0
    while i < len(args):
        flag = args[i]
        if flag in REQUIRED_FLAGS and REQUIRED_FLAGS[flag] is None:
            seen[flag] = None
            i += 1
        elif flag in REQUIRED_FLAGS or flag in OPTIONAL_VALUE_FLAGS:
            if i + 1 >= len(args):
                raise ProfileError(f"{flag} needs a value")
            seen[flag] = args[i + 1]
            i += 2
        else:
            what = "positional argument (prompt must go through stdin)" if not flag.startswith("-") else flag
            raise ProfileError(f"argv not allowed in the no-tools profile: {what}")
    for flag, value in REQUIRED_FLAGS.items():
        if flag not in seen:
            raise ProfileError(f"missing required flag {flag}")
        if value is not None and seen[flag] != value:
            raise ProfileError(f"{flag} must be {value!r}")


class ClaudeCliAdapter:
    """Run ``claude -p`` as a tool-free classifier/summarizer."""

    name = "claude-cli"

    def __init__(
        self,
        model: str,
        *,
        live: bool = False,
        command: Sequence[str] = ("claude",),
        timeout_s: float = 60.0,
        max_budget_usd: float = 0.05,
    ) -> None:
        self.model = model
        self.live = live
        self.command = tuple(command)
        self.timeout_s = timeout_s
        self.max_budget_usd = max_budget_usd
        self.last_argv: list[str] = []

    def complete(
        self, system: str, user: str, *, schema: dict[str, Any] | None, max_tokens: int
    ) -> Completion:
        """Validate the argv profile, then run the CLI (live) or the mock (default)."""
        argv = build_argv(
            self.command, model=self.model, system=system, schema=schema, max_budget_usd=self.max_budget_usd
        )
        assert_no_tools_profile(argv, prefix_len=len(self.command))
        self.last_argv = argv
        if not self.live:
            return MockAdapter(model=f"mock:{self.model}").complete(
                system, user, schema=schema, max_tokens=max_tokens
            )
        return self._run(argv, user, schema)

    def _run(self, argv: list[str], user: str, schema: dict[str, Any] | None) -> Completion:
        env = {k: os.environ[k] for k in _ENV_KEEP if k in os.environ}
        env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
        with tempfile.TemporaryDirectory(prefix="pseudo-claude-") as workdir:
            try:
                proc = subprocess.run(  # noqa: S603 - argv is pinned and validated above
                    argv,
                    input=user,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout_s,
                    cwd=workdir,
                    env=env,
                    check=False,
                )
            except FileNotFoundError as exc:
                raise LiveModeError("claude CLI not found on PATH") from exc
        if proc.returncode != 0:
            raise LiveModeError(f"claude exited with status {proc.returncode}")
        try:
            data = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise LiveModeError("claude did not return JSON") from exc
        if data.get("is_error"):
            raise LiveModeError(f"claude reported an error ({data.get('subtype', 'unknown')})")
        if schema is not None and "structured_output" in data:
            text = json.dumps(data["structured_output"], ensure_ascii=False)
        else:
            text = str(data.get("result", ""))
        usage_raw = data.get("usage") or {}
        cost = data.get("total_cost_usd")
        usage = Usage(
            input_tokens=int(usage_raw.get("input_tokens", 0)),
            output_tokens=int(usage_raw.get("output_tokens", 0)),
            cost_usd=float(cost) if cost is not None else None,
        )
        return Completion(text=text.strip(), model=self.model, usage=usage)
