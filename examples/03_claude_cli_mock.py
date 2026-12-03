"""``claude -p`` adapter with the pinned no-tools profile. Mock by default: the argv is
validated but the CLI is not executed.

Run: uv run python examples/03_claude_cli_mock.py
Live: ClaudeCliAdapter(..., live=True) runs the installed `claude` binary (your account, your cost).
"""

import json
import shlex
from pathlib import Path

from pseudonymizer import ClaudeCliAdapter, MemoryVault, Pseudonymizer, load_roster, safe_llm_call

HERE = Path(__file__).parent

p = Pseudonymizer(MemoryVault(), load_roster(HERE / "roster.example.csv"))
adapter = ClaudeCliAdapter("claude-haiku-5-5", max_budget_usd=0.05)
chat = (HERE / "chat_thread.txt").read_text(encoding="utf-8")
schema = {
    "type": "object",
    "required": ["people"],
    "properties": {"people": {"type": "array", "items": {"type": "string"}}},
}

answer = safe_llm_call(p, adapter, "Lista las personas del chat.", chat, schema=schema, restore=False)
argv = list(adapter.last_argv)
argv[argv.index("--system-prompt") + 1] = "<fixed system prompt>"
print("argv (validated by assert_no_tools_profile, prompt goes through stdin):")
print(shlex.join(argv))
print("\nPseudonymized structured answer:", json.loads(answer.text))
