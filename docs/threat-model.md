# Threat model

## Assets

1. **Identity of minors and families**: names, contact details, IDs, bank details, addresses.
2. **The re-identification map** (vault): turns codes back into people.
3. **The age identity** (private key) that decrypts the vault.
4. **LLM credentials** (API key or CLI login) and their spending capacity.

## Adversaries and controls

| Adversary | What they want | Controls in this repo | Residual risk |
|---|---|---|---|
| Curious or breached LLM provider | Learn who the documents are about | Deterministic local detection; only codes leave the machine; no tools in either adapter | Missed entities (see challenge split); quasi-identifiers in free text (rare illness, unique event) |
| Prompt injection inside a document | Make the model reveal or invent identities, call tools, exfiltrate | Data envelope with tag escaping; fixed system prompt; no tools; `--tools ""` and an allowlisted argv; output validation; request-scoped restore; hostile answers are not restored | The model can still write a misleading summary with in-scope codes; a human reads before acting |
| Log or trace leak | Read PII from logs, CI output, crash reports | Whitelisted log fields; redacting filter on every record; exceptions logged by type only; `repr()` of results and spans holds no surfaces | Logs written by *your* code outside the package logger |
| Stolen laptop, backup or synced folder | Read the vault | age encryption at rest; identity in the OS keyring or a 0600 file or a systemd credential; vault refused if its mode is looser than 0600 | An unlocked, logged-in machine with malware can read the keyring entry or the file |
| Supply-chain attack (PyPI) | Code execution at import or install time | Two runtime dependencies (`pyrage`, optional `keyring`/`anthropic`); `uv.lock` and a hashed export; Dependabot with a 7-day cooldown; `pip-audit`; CodeQL; actions pinned by SHA; read-only CI token | A compromised pinned version before it is reported |
| Secret committed by mistake | Publish a key | gitleaks in pre-commit and CI over full history, with rules for age keys and common tokens; `.gitignore` for vaults and identities | Secrets in formats no rule knows |

## systemd credential (servers)

On a Linux server the identity can be stored encrypted with the host key (and TPM, if present):

```ini
# /etc/systemd/system/pseudo-worker.service (excerpt)
[Service]
LoadCredentialEncrypted=pseudo-identity:/etc/credstore.encrypted/pseudo-identity
Environment=PSEUDO_IDENTITY_SOURCE=credential
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=read-only
PrivateTmp=yes
IPAddressDeny=any
IPAddressAllow=localhost
```

Create it with `systemd-creds encrypt --name=pseudo-identity identity.txt /etc/credstore.encrypted/pseudo-identity`
and then delete the plaintext file. On a host without a TPM this protects copies and backups, not
a root user on the same machine.

## Incident runbook (short)

1. **Identity exposed**: create a new identity, decrypt with the old one, `pseudo vault rekey`
   to the new recipient, revoke the old key from the keyring or credential store.
2. **API key exposed**: revoke it in the provider console, issue a new key with a spending limit,
   check usage for the exposure window.
3. **PII sent by mistake**: file a synthetic reproduction as a "miss" issue, add a golden-set case,
   fix the detector, and follow your data-protection procedure for the real incident.
