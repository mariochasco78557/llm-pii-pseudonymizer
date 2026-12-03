# ADR 0006: Standard-library CLI and a minimal dependency set

**Status**: accepted (v0.1.0)

**Decision.** The `pseudo` CLI uses `argparse`. Runtime dependencies are `pyrage` only, with
`keyring` and `anthropic` as optional extras. Logging, JSON schema validation (a small subset)
and configuration (`tomllib`) use the standard library.

**Why.** A privacy tool should have a small supply chain. Each dependency is a package that runs
code on import with access to the same memory as the vault.

**Rejected alternatives.** Typer or Click (more supply chain for little gain); `jsonschema`
(full validator not needed for the few keywords used).
