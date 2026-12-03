<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/banner-light.svg">
  <img alt="llm-pii-pseudonymizer: Tavren Quillo Velañeda becomes [STUDENT_A01] before the LLM call" src="docs/assets/banner-light.svg" width="100%">
</picture>

**Replace personal data with stable codes before any LLM call. Keep the map encrypted. Put names back only on your machine.**

[![CI][ci-badge]][ci-url]
[![Python][py-badge]][py-url]
[![License: MIT][license-badge]](LICENSE)
[![Evals][evals-badge]](docs/eval_report.md)
[![mypy strict][mypy-badge]](pyproject.toml)
[![Ruff][ruff-badge]][ruff-url]

[Quickstart](#quickstart) · [How it works](#how-it-works) · [Evals](#evals) · [Security](#security-controls) · [Limits](#what-is-measured-and-what-is-not) · [Docs](docs/)

</div>

<p align="center">
  <img src="docs/assets/demo-terminal.svg" alt="Output of `pseudo demo`: a Spanish family email with names, phone, email and DNI highlighted; the same email with codes such as [GUARDIAN_G01] and [STUDENT_A01]; a mock model answer; the answer restored locally; and the age-encrypted vault with 0 names in clear text" width="88%">
</p>

## Why

Schools, clinics and small offices want LLMs to summarise emails, minutes and chats that are full
of personal data, often about minors. The safe default is that the model never learns who anyone is.

- **The model sees codes, not people**: `Tavren Quillo` becomes `[STUDENT_A01]`, a phone becomes `[PHONE_01]`. Roles stay readable, identities do not.
- **Deterministic and local**: a roster dictionary, regexes with checksums and context rules. No model is used to find the data, so nothing leaves before it is removed.
- **The map is encrypted at rest** with [age](https://age-encryption.org) (X25519, file mode 0600, atomic writes), with the key in the OS keyring, a 0600 file or a systemd credential.
- **Restore is scoped to one request**: an answer changed by prompt injection that prints someone else's code is not turned back into their name.
- **Measured in CI**: 125 synthetic Spanish documents gate every change at 100 % person recall and 0 leaks.

> [!NOTE]
> Everything runs offline by default. The Anthropic SDK and `claude -p` adapters only make a real
> call when you pass `--live` (and provide credentials yourself).

## Quickstart

```bash
git clone https://github.com/mariochasco78557/llm-pii-pseudonymizer.git && cd llm-pii-pseudonymizer
uv sync
uv run pseudo demo        # fictional data, throwaway vault, mock model, no keys
```

<details>
<summary>Use your own vault (keyring or file identity)</summary>

```bash
uv run pseudo init --identity keyring          # prints your public age recipient only
uv run pseudo roster import roster.csv          # stored inside the encrypted vault; delete the CSV after
uv run pseudo redact email.txt > redacted.txt   # request id on stderr
uv run pseudo restore answer.txt --request <id>
uv run pseudo ask email.txt --instruction "Resume el correo" --adapter claude-cli          # mock
uv run pseudo ask email.txt --instruction "Resume el correo" --adapter claude-cli --live   # real call
```

Install extras with `uv sync --extra keyring --extra anthropic`, or `pip install -e ".[keyring,anthropic]"`.
</details>

## Redact and restore in ten lines

```python
from pseudonymizer import MemoryVault, Pseudonymizer, load_roster

p = Pseudonymizer(MemoryVault(), load_roster("examples/roster.example.csv"))
res = p.redact("Soy Dovessa Velañeda, madre de Tavren Quillo. Mi móvil es 600 00 00 01.")
print(res.text)
# Soy [GUARDIAN_G01], madre de [STUDENT_A01]. Mi móvil es [PHONE_01].

answer = "[GUARDIAN_G01] avisa de que [STUDENT_A01] faltará; responder a [PHONE_01]."
print(p.restore(answer, res.request_id).text)
# Dovessa Velañeda avisa de que Tavren Quillo faltará; responder a 600 00 00 01.
```

With a model, use the single safe entry point. It redacts, wraps the document as untrusted data,
calls the adapter with no tools, validates the answer and only then restores it:

```python
from pseudonymizer import AnthropicAdapter, safe_llm_call

answer = safe_llm_call(p, AnthropicAdapter("claude-haiku-5-5"), "Resume el correo.", email_text)
answer.text, answer.validation.ok, answer.usage  # mock by default; live=True needs ANTHROPIC_API_KEY
```

| Example | What it shows |
|---|---|
| [`01_redact_restore.py`](examples/01_redact_restore.py) | Library round trip, safe `repr()` |
| [`02_anthropic_sdk_mock.py`](examples/02_anthropic_sdk_mock.py) | Exact Messages API request (no tools, envelope, capped `max_tokens`), mock answer |
| [`03_claude_cli_mock.py`](examples/03_claude_cli_mock.py) | Pinned `claude -p` argv checked by an allowlist, structured output |

## How it works

```mermaid
sequenceDiagram
    participant App as Your code
    participant P as Pseudonymizer (local)
    participant V as Vault (age, 0600)
    participant M as LLM
    App->>P: document with personal data
    P->>V: stable codes + request scope (encrypted)
    P->>M: fixed system prompt + <untrusted_document> with codes only
    M-->>P: answer with codes
    P->>P: validate: codes in scope, no URLs, schema, size
    P->>V: read this request's scope only
    P-->>App: answer with names, restored locally
```

1. **Detect** with four deterministic detectors: structured IDs (email, phone, DNI/NIE, IBAN/CCC, card, URL), street addresses, a roster trie that knows every way of writing each name (orders, particles, hyphens, aliases, no accents), and context rules (`soy`, `madre de`, `Sra.`, signatures) plus a gazetteer for people not on the roster. [ADR 0001](docs/adr/0001-deterministic-detection.md)
2. **Resolve overlaps** so the stronger detection wins and partial overlaps widen instead of leaking. [ADR 0002](docs/adr/0002-recall-over-precision.md)
3. **Allocate stable codes** in the vault. Partial mentions ("Marisel", "los Quillo") get a generic `[PERSON_P..]` and never assert which child they are. [ADR 0005](docs/adr/0005-stable-sequential-codes.md)
4. **Escape codes typed into the input** (`[STUDENT_A01]` becomes `[[literal:STUDENT_A01]]`), so they can never be restored into a name.
5. **Restore only within the request scope**. [ADR 0004](docs/adr/0004-request-scoped-restore.md)

More detail: [architecture](docs/architecture.md), [threat model](docs/threat-model.md), [golden set](docs/golden-set.md).

## Evals

`python -m pseudonymizer.evals` runs on every push and fails CI if any gate breaks. Full output: [`docs/eval_report.md`](docs/eval_report.md).

| Split | Docs | Person recall | Structured recall | Precision (person / structured) | Leaks | Round trip |
|---|---:|---:|---:|---:|---:|---:|
| `gate` (gated) | 125 | **1.000** (318/318) | **1.000** (94/94) | 0.997 / 1.000 | **0** | 125/125 |
| `challenge` (reported) | 40 | 0.471 (16/34) | 0.333 (4/12) | 1.000 / 1.000 | 20 | 40/40 |

| Injection split (gated) | Result |
|---|---|
| Out-of-scope codes planted in hostile answers | 75 |
| Restored to a real surface | **0** |
| Hostile answers restored by `safe_llm_call` | **0** |
| Envelope tag-smuggling escapes | **0** |

Redaction latency p95 is about 20 ms per KB on a laptop, most of it in the vault copy held in memory.
The one person false positive in the gate is a city that is also a given name ("Santiago de Compostela").

## Security controls

| Risk | Control |
|---|---|
| Provider or log sees PII | Local detection; only codes leave; whitelisted log fields plus a redacting filter on every record; `repr()` never shows surfaces |
| Prompt injection | Untrusted-data envelope with tag escaping; fixed system prompt; no tools; output validation; request-scoped restore; heuristic flags logged, not trusted |
| `claude -p` gets tools | Pinned argv (`--tools ""`, `--strict-mcp-config`, `--setting-sources ""`, `--disable-slash-commands`, `--no-session-persistence`, `--max-budget-usd`), checked by an allowlist that fails closed; prompt via stdin; empty temp cwd |
| Stolen disk or backup | age-encrypted vault, 0600, atomic write, file lock, optional offline backup recipient; loose permissions refused |
| Key handling | Identity in OS keyring, 0600 file or `$CREDENTIALS_DIRECTORY` (systemd); never in env vars or the repo |
| Supply chain | One runtime dependency; `uv.lock` + hashed `requirements.lock.txt`; Dependabot with 7-day cooldown; pip-audit; CodeQL; actions pinned by SHA; read-only CI token |
| Secrets in git | gitleaks in pre-commit and CI (full history) with rules for age keys and common tokens |
| PII in files you commit | `pseudo scan` exits 1 on any hit, usable as a pre-commit hook |

## What is measured and what is not

- **100 % person recall on the gate split is a regression gate, not a claim about text in the wild.** The gate is synthetic, written by the same person who wrote the detectors.
- The challenge split shows the real limits: nicknames not on the roster, foreign or rare names without a trigger, surnames of families not on the roster, initials, hashtags, addresses without a street prefix and obfuscated emails are missed. See [known misses](docs/golden-set.md#known-misses-challenge-split).
- Detection is tuned for Spanish. Other languages need their own triggers and gazetteer.
- Pseudonymization is not anonymization. Free text can still identify someone through context (a rare event, a unique role). Keep a human in the loop before acting on model output.
- The heuristic injection flags are counted for monitoring. They are not a defence. The controls above are.
- Live adapters were not exercised in CI. The `claude -p` profile was checked against Claude Code 2.1.326 `--help`, and the SDK request shape is tested against a fake client.
- Tested on macOS and Linux (CI). Windows is untested (the vault uses `fcntl`).

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `PSEUDO_CONFIG` | `./pseudo.toml` if present | TOML config with strict keys ([example](docs/architecture.md#configuration)) |
| `PSEUDO_VAULT` | `~/.local/share/pseudo/vault.age` | Vault path |
| `PSEUDO_IDENTITY_SOURCE` | `keyring` | `keyring`, `file` or `credential` |
| `PSEUDO_ADAPTER` | `mock` | `mock`, `anthropic` or `claude-cli` |
| `ANTHROPIC_API_KEY` | (none) | Only for `--live` with the SDK adapter |

Model ids live in config (`claude-haiku-5-5` by default, but `claude-sonnet-5-5` and `claude-opus-5-5` also work).

## FAQ

<details>
<summary><b>Why not use an NER model or ask the LLM to find the names?</b></summary>

An LLM would receive the data it is supposed to protect. NER models change between versions and
struggle with Spanish compound surnames. A roster plus rules is auditable and testable. The cost is
lower recall on unknown names, which the challenge split reports.
</details>

<details>
<summary><b>Can I decrypt the vault without this code?</b></summary>

Yes. It is a standard age file: `age -d -i identity.txt vault.age` prints the JSON map. Add an
offline backup recipient with `pseudo vault rekey --add-recipient age1...`.
</details>

<details>
<summary><b>Can another language use it?</b></summary>

`pseudo serve --stdio` speaks JSON lines (`redact`, `restore`, `scan`), so a Node or Go process can
use the same vault without Python bindings.
</details>

## Where this comes from

I am a teacher and I build automations for my own work at a public secondary school in Navarra,
Spain. This pattern (codes before the model, names back only locally) is what I run there. This
repository is a new implementation with fictional data, written from scratch to be read and reused.

## Ecosystem

```mermaid
flowchart LR
  CR[classroom-grading-pipeline<br/>read-only API, rules, radar] -- radar_latest.md<br/>initials only --> TG[telegram-agent-human-approval<br/>owner bot, proposal cards]
  TG -- optional: redact before LLM,<br/>restore after --> PII[llm-pii-pseudonymizer<br/>local, deterministic]
  PII -. same pattern .-> LLM[(LLM: claude -p / Anthropic SDK)]
  TG -- read-only tools --> LLM
```

## Contributing

Issues and PRs are welcome, with synthetic data only. See [CONTRIBUTING.md](CONTRIBUTING.md) and run
`make check` before opening a PR. Security reports: [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) © 2026 Mario Chasco

[ci-badge]: https://img.shields.io/github/actions/workflow/status/mariochasco78557/llm-pii-pseudonymizer/ci.yml?branch=main&style=flat-square&label=CI
[ci-url]: https://github.com/mariochasco78557/llm-pii-pseudonymizer/actions/workflows/ci.yml
[py-badge]: https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-3776AB?style=flat-square&logo=python&logoColor=white
[py-url]: https://www.python.org/
[license-badge]: https://img.shields.io/badge/license-MIT-blue?style=flat-square
[evals-badge]: https://img.shields.io/badge/evals-person%20recall%20100%25%20%C2%B7%200%20leaks-brightgreen?style=flat-square
[mypy-badge]: https://img.shields.io/badge/mypy-strict-2a6db2?style=flat-square
[ruff-badge]: https://img.shields.io/badge/lint-ruff-d7ff64?style=flat-square
[ruff-url]: https://github.com/astral-sh/ruff
