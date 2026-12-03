"""Stand-in for the ``claude`` binary used by adapter tests in CI.

It re-checks the argv profile, reads the prompt from stdin and prints a JSON
result shaped like ``claude -p --output-format json``.
"""

from __future__ import annotations

import json
import os
import sys

from pseudonymizer.adapters.claude_cli import assert_no_tools_profile


def main() -> int:
    assert_no_tools_profile(sys.argv, prefix_len=1)
    prompt = sys.stdin.read()
    assert os.environ.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY") == "1"
    assert os.listdir(".") == [], "cwd must be an empty directory"
    mode = os.environ.get("FAKE_CLAUDE_MODE", "ok")
    if mode == "error":
        print(json.dumps({"type": "result", "is_error": True, "subtype": "error_max_budget_usd"}))
        return 0
    if mode == "crash":
        return 3
    codes = [w.strip(".,:") for w in prompt.split() if w.startswith("[STUDENT_")]
    result = f"Resumen: escribe la familia de {codes[0] if codes else 'nadie'}."
    payload = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": result,
        "total_cost_usd": 0.0012,
        "usage": {"input_tokens": len(prompt) // 4, "output_tokens": 12},
    }
    if "--json-schema" in sys.argv:
        payload["structured_output"] = {"people": codes}
    print(json.dumps(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
