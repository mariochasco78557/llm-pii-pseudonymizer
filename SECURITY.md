# Security policy

## Reporting a vulnerability

Please report privately through GitHub: **Security > Report a vulnerability** on this repository
(private advisory). Do not open a public issue. I aim to acknowledge within 7 days.

Useful reports include a synthetic reproduction (never real personal data), the version
(`pseudo --version`), and the impact: a leak of personal data to the model or to logs, a way to
restore a code outside its request scope, a way to give the `claude -p` adapter tools, or a
weakness in how the vault or the identity is stored.

A detector miss (a name or number that was not redacted) is a bug, not a vulnerability, unless it
is systematic. Use the "Report a miss" issue template with synthetic text.

## Supported versions

Only the latest release receives fixes.

## What this project handles

The library processes whatever text you give it, which usually contains personal data. The repo
itself contains **only synthetic data**: every name, number and address in `golden/`, `examples/`
and `tests/` is invented, and emails use the reserved `example.*` domains.

## Threat model and controls

See [docs/threat-model.md](docs/threat-model.md) for assets, adversaries, controls, residual risk,
the systemd credential setup and a short incident runbook. In short:

| Vector | Control |
|---|---|
| Model provider or logs see personal data | Local deterministic redaction; PII-free logs with a last-resort filter |
| Prompt injection in documents | Data envelope, fixed system prompt, no tools, output validation, request-scoped restore |
| Stolen laptop, backup or synced folder | age-encrypted vault (0600, atomic, locked); identity in keyring, 0600 file or systemd credential |
| Secrets in the repo | gitleaks in pre-commit and CI over the full history; `.env` and identities ignored |
| Supply chain | One runtime dependency, hashed lockfile, Dependabot cooldown, pip-audit, CodeQL, SHA-pinned actions, read-only CI token |

## Revoking credentials

| Credential | How to revoke or rotate |
|---|---|
| age identity | Generate a new one, decrypt with the old, `pseudo vault rekey` to the new recipient, delete the old keyring entry or file |
| Anthropic API key | Console > API keys > revoke; create a new key with a spending limit |
| `claude` CLI login | `claude /logout` on the affected machine, then sign in again |
