# AGENTS.md

Instructions for coding agents working in this repository.

## What this is

A local, deterministic pseudonymizer: it replaces personal data in Spanish text with stable codes
before any LLM call, keeps the re-identification map in an age-encrypted vault, and restores names
locally, scoped to one request. Read `docs/architecture.md` first.

## Commands

```bash
uv sync --locked --all-extras
uv run pytest                                # 170+ tests, < 10 s
uv run ruff check . && uv run ruff format --check .
uv run mypy                                  # strict, src/ only
uv run python -m pseudonymizer.evals         # golden-set gate; must print PASS
uv run python golden/generate.py --check     # golden files match the generator
uv run pseudo demo                           # offline end-to-end walkthrough
```

## Rules

- **Never add real personal data.** All names, numbers and addresses are invented. Emails use `example.*`.
- **Never make a live LLM call** in tests, evals or examples. Adapters are mock by default; keep it that way.
- **Never log or `repr()` surfaces.** `Span`, `RedactionResult`, `Person` and `VaultState` must stay surface-free in `repr`.
- **Do not weaken the `claude -p` profile.** `assert_no_tools_profile` is an allowlist; adding a flag needs a test and a reason.
- **Do not lower thresholds** in `golden/thresholds.toml` without a CHANGELOG entry.
- Runtime dependencies: `pyrage` only (extras `keyring`, `anthropic`). New ones need an ADR.
- Never read `.env`, identity files or vaults; never commit them.

## Where things are

| Task | File |
|---|---|
| A name is missed | `src/pseudonymizer/detectors/names.py`, `roster.py` |
| A number or email is missed | `src/pseudonymizer/detectors/structured.py` |
| Overlap behaviour | `src/pseudonymizer/spans.py` |
| Code format or restore parsing | `src/pseudonymizer/codes.py`, `engine.py` |
| Golden data | `golden/templates.py` + `golden/generate.py` |
