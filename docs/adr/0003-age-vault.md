# ADR 0003: age (via pyrage) for the vault at rest

**Status**: accepted (v0.1.0)

**Decision.** The re-identification map is one age file encrypted to X25519 recipients, written
atomically (temp file 0600, fsync, rename, fsync of the directory) under an exclusive file lock.

**Why.** age is a standard, audited format with independent implementations (`age`, `rage`), so
the owner can decrypt for audit or recovery without this code. Multiple recipients allow an
offline backup key. There is no home-made key derivation. The identity can live in the OS
keyring, a 0600 file or a systemd credential.

**Rejected alternatives.**
* Fernet: a raw symmetric key to manage, no standard file format or CLI, one key and no backup recipient.
* Plaintext plus full-disk encryption: does not protect copies, backups or a synced folder.
