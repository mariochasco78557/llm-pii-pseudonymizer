.PHONY: help install demo test lint typecheck evals golden lock assets check clean

help:  ## Show this help
	@grep -E '^[a-z]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

install:  ## Install with dev tools from the lockfile
	uv sync --locked --all-extras

demo:  ## Offline walkthrough with fictional data
	uv run pseudo demo

test:  ## Unit, property and CLI tests with coverage
	uv run pytest --cov --cov-report=term-missing

lint:  ## Ruff lint and format check
	uv run ruff check .
	uv run ruff format --check .

typecheck:  ## mypy --strict on src/
	uv run mypy

evals:  ## Golden-set evals; fails on any broken gate
	uv run python -m pseudonymizer.evals --out-md docs/eval_report.md

golden:  ## Regenerate the synthetic golden set
	uv run python golden/generate.py

lock:  ## Refresh uv.lock and the hashed requirements export
	uv lock
	uv export --format requirements-txt --hashes --no-emit-project --all-extras --no-dev --frozen --no-header -o requirements.lock.txt

assets:  ## Re-render docs/assets from the real CLI
	uv run python scripts/render_assets.py

check: lint typecheck test evals  ## Everything CI runs (except gitleaks)

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache .hypothesis .coverage htmlcov dist build
