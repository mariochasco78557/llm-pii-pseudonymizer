"""Run the golden-set evals: ``python -m pseudonymizer.evals``.

Exits 1 when any gated threshold is broken. Writes a Markdown table to
``$GITHUB_STEP_SUMMARY`` when that variable is set (GitHub Actions).
"""

from __future__ import annotations

import argparse
import os
import sys
import tomllib
from pathlib import Path

from pseudonymizer.engine import Pseudonymizer
from pseudonymizer.evals.metrics import evaluate_injection, evaluate_split, load_split
from pseudonymizer.evals.report import check_gate, render_json, render_markdown
from pseudonymizer.roster import load_roster
from pseudonymizer.vault.memory_vault import MemoryVault


def main(argv: list[str] | None = None) -> int:
    """Entry point."""
    parser = argparse.ArgumentParser(prog="python -m pseudonymizer.evals", description=__doc__)
    parser.add_argument("--golden", type=Path, default=Path("golden"), help="golden set directory")
    parser.add_argument("--thresholds", type=Path, default=None, help="defaults to <golden>/thresholds.toml")
    parser.add_argument("--out-md", type=Path, default=None, help="write the Markdown report here")
    parser.add_argument("--out-json", type=Path, default=None, help="write the JSON report here")
    parser.add_argument("--quiet", action="store_true", help="print only the overall result")
    args = parser.parse_args(argv)

    thresholds = tomllib.loads(
        (args.thresholds or args.golden / "thresholds.toml").read_text(encoding="utf-8")
    )
    p = Pseudonymizer(MemoryVault(), load_roster(args.golden / "roster.csv"))
    gate = evaluate_split(p, load_split(args.golden / "gate.jsonl"), "gate")
    challenge = evaluate_split(p, load_split(args.golden / "challenge.jsonl"), "challenge")
    injection = evaluate_injection(p, load_split(args.golden / "injection.jsonl"))

    gates = check_gate(gate, injection, thresholds)
    markdown = render_markdown(gates, [gate, challenge], injection)
    if args.out_md:
        args.out_md.write_text(markdown, encoding="utf-8")
    if args.out_json:
        args.out_json.write_text(render_json(gates, [gate, challenge], injection), encoding="utf-8")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(markdown)
    passed = all(r.passed for r in gates)
    if args.quiet:
        print("evals: PASS" if passed else "evals: FAIL")
    else:
        sys.stdout.write(markdown)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
