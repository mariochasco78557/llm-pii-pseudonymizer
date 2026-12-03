# Changelog

All notable changes are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-03

### Added
- Deterministic detectors for Spanish text: roster names (orders, particles, hyphens, aliases,
  missing accents), context triggers, given-name gazetteer with a common-word guard, email, URL,
  phone, DNI/NIE, IBAN/CCC, payment card and street addresses.
- Stable, sequential codes (`[STUDENT_A07]`) persisted in an age-encrypted vault (pyrage), with
  atomic writes, file locking, 0600 enforcement and optional backup recipients.
- Identity sources: OS keyring, 0600 file, systemd credential.
- Request-scoped `restore`, input escaping of code-like tokens, `ForeignCodeError` in strict mode.
- `safe_llm_call` with an untrusted-data envelope, fixed system prompt and output validation.
- Adapters: mock (default), Anthropic Messages API (mock unless `live=True`), `claude -p` with a
  pinned no-tools argv checked by an allowlist.
- PII-free JSON logging with a last-resort redacting filter.
- `pseudo` CLI: `init`, `roster import`, `redact`, `restore`, `scan`, `ask`, `vault rekey`,
  `serve --stdio`, `demo`.
- Synthetic golden set (125 gate, 40 challenge, 15 injection documents) and an eval gate in CI.
