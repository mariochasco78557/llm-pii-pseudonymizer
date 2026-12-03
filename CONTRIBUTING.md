# Contributing

Thanks for helping. Two rules matter more than any other:

1. **Synthetic data only.** No real names, phones, IDs, addresses or emails anywhere: tests,
   golden set, issues, commit messages. Rewrite a real case with invented values of the same shape.
2. **Never lower a threshold quietly.** If a change makes a gated eval fail, fix the detector or move
   the case to the challenge split with an explanation in `docs/golden-set.md` and `CHANGELOG.md`.

## Setup

```bash
uv sync --locked --all-extras
pre-commit install          # optional: ruff, gitleaks, pseudo scan on commit
make check                  # ruff, mypy --strict, pytest (with coverage), evals
```

## Adding detection behaviour

- Unit test in `tests/test_names.py`, `test_structured.py` or `test_address.py` (table-driven).
- A golden case in `golden/templates.py`, then `python golden/generate.py`.
- Run `python -m pseudonymizer.evals` and include the gate table in the PR description.

## Style

Python 3.11+, type hints everywhere (`mypy --strict`), docstrings on public functions, ruff format,
no new runtime dependencies without an ADR in `docs/adr/`.

By participating you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).
