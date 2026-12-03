# ADR 0004: Request-scoped re-identification

**Status**: accepted (v0.1.0)

**Decision.** `restore(text, request_id)` resolves only codes emitted for that request. Codes
outside the scope are left as-is and reported; in strict mode they raise `ForeignCodeError`.
`safe_llm_call` does not restore an answer that fails validation.

**Why.** Codes are stable across requests, so a model (or an injected instruction) could print
`[STUDENT_A01]` in an answer about someone else. With global restore, the local render would
attribute the text to a real child who was never in the input.

**Rejected alternative.** Global restore: simpler, but it turns the vault into an oracle for
whoever controls the model output.
