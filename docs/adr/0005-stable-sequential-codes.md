# ADR 0005: Stable, sequential, readable codes

**Status**: accepted (v0.1.0)

**Decision.** Codes look like `[STUDENT_A07]` and are allocated sequentially per type, persisted
in the vault, and reused for the same entity in later requests.

**Why.** The model keeps continuity across a thread ("[STUDENT_A07] again missed class"), the role
is visible without the identity, and humans can read the redacted text during review.

**Rejected alternatives.**
* Hash-derived codes: unreadable, and short prefixes collide.
* Per-request codes: the model loses continuity between messages about the same person.
