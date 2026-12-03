# Architecture

## One call, end to end

```mermaid
sequenceDiagram
    autonumber
    participant App as Your code / CLI
    participant P as Pseudonymizer (local)
    participant V as Vault (age file, 0600)
    participant M as LLM (Anthropic API or claude -p)
    App->>P: safe_llm_call(instruction, document)
    P->>P: detect: structured -> address -> roster -> rules
    P->>V: allocate stable codes, save request scope (encrypted)
    P->>M: system prompt (fixed) + instruction + <untrusted_document> with codes only
    M-->>P: answer with codes
    P->>P: validate_output: codes in scope, no URLs, JSON schema, size cap
    P->>V: read this request's scope only
    P-->>App: answer with names restored locally (or not restored, if validation failed)
```

## Modules

| Module | Responsibility |
|---|---|
| `normalize.py` | Accent stripping, case folding, tokenizer with original offsets |
| `roster.py` | CSV loader, validation that never echoes values, name variants (orders, particles, aliases) |
| `detectors/structured.py` | Email, URL, phone, DNI/NIE, IBAN/CCC, card; checksums reported, not used to skip |
| `detectors/address.py` | Prefix-anchored street addresses with floor, door and postcode |
| `detectors/names.py` | Roster trie (longest match), context triggers, gazetteer, common-word guard |
| `spans.py` | Entity types, tiers, overlap resolution that widens instead of dropping |
| `codes.py` | Code format, tolerant parsing of model output, input escaping |
| `vault/` | State model, `AgeVault` (atomic, locked, 0600), `MemoryVault` (tests), key sources |
| `engine.py` | `Pseudonymizer.redact` / `restore` / `scan`, request scopes |
| `envelope.py` | Data envelope, fixed system prompt, output validator, heuristic flags |
| `safe_log.py` | Whitelisted JSON log fields plus a last-resort redacting filter |
| `adapters/` | `safe_llm_call`, mock, Anthropic SDK, `claude -p` with pinned argv |
| `evals/` | Golden-set metrics, thresholds, Markdown and JSON reports |
| `cli.py` | `pseudo` command |

## Detection order and overlap rules

All detectors run on the original text and return spans with offsets. `resolve_overlaps`
then keeps one span per region:

1. Higher tier wins: literal code typed in the input > structured > address > full roster match > partial or rule-based person.
2. Inside a tier, the longer span wins.
3. A losing span that is only partly covered widens the winner. Nothing a detector flagged is
   ever left in clear text because another detector claimed part of it.
4. Spans never overlap an escaped literal; they are trimmed around it.

## Codes and stability

Codes are sequential per type and persisted in the vault: `[STUDENT_A07]`, `[GUARDIAN_G03]`,
`[STAFF_T02]`, `[PERSON_P05]`, `[EMAIL_03]`. Roster matches use the key `roster:<person_id>`,
so "Tavren Quillo", "Quillo Velañeda, Tavren" and "tavren quillo" share one code. Everything else is
keyed by a normalized surface (digits only for phones, upper-case alphanumerics for IDs).

## Vault file format

The vault is one age file (X25519 recipients) containing JSON:

```json
{"version": 1, "hmac_key": "...", "counters": {...}, "entities": {key: {code, type, surface}},
 "requests": {request_id: {created, surfaces: {code: [surface, ...]}, literals: [...]}},
 "roster": [...]}
```

`age -d -i identity.txt vault.age` decrypts it with the reference CLI, which is the audit and
recovery path. Request scopes expire after `request_ttl_hours` (default 24) and are purged on
the next write.

## Configuration

`pseudo.toml` (strict keys; unknown keys are an error):

```toml
[vault]
path = "~/.local/share/pseudo/vault.age"
identity_source = "keyring"      # keyring | file | credential
identity_file = "~/.config/pseudo/identity.txt"
recipients_file = "~/.config/pseudo/backup_recipients.txt"
request_ttl_hours = 24

[llm]
adapter = "mock"                 # mock | anthropic | claude-cli
model = "claude-haiku-5-5"       # or claude-sonnet-5-5, claude-opus-5-5
max_tokens = 1024
max_budget_usd = 0.05            # claude -p --max-budget-usd
# input_usd_per_mtok / output_usd_per_mtok: optional, to record cost per SDK call
```

## JSON-lines server

`pseudo serve --stdio` reads one request per line and answers one line, so a process in another
language can use the same vault without a Python dependency:

```text
{"op": "redact", "text": "..."}                 -> {"ok": true, "text": "...", "request_id": "...", "counts": {...}}
{"op": "restore", "text": "...", "request_id": "...", "strict": true}
{"op": "scan", "text": "..."}                   -> {"ok": true, "counts": {...}}
```
