"""Anthropic Messages API adapter. Mock by default: builds the real request, answers offline.

Run: uv run python examples/02_anthropic_sdk_mock.py
Live (costs money): ANTHROPIC_API_KEY=... and pass live=True (needs the [anthropic] extra).
"""

import json
from pathlib import Path

from pseudonymizer import AnthropicAdapter, MemoryVault, Pseudonymizer, load_roster, safe_llm_call

HERE = Path(__file__).parent

p = Pseudonymizer(MemoryVault(), load_roster(HERE / "roster.example.csv"))
adapter = AnthropicAdapter("claude-haiku-5-5")  # live=False: in-process fake client
email = (HERE / "family_email.txt").read_text(encoding="utf-8")

answer = safe_llm_call(p, adapter, "Resume el correo y propone el siguiente paso.", email)
request = adapter.client.messages.requests[0]
print("Sent to the API (excerpt):")
print(json.dumps(request, ensure_ascii=False)[:400], "...")
print("\nRestored answer:")
print(answer.text)
print("\nValidation:", "pass" if answer.validation.ok else answer.validation.problems)
