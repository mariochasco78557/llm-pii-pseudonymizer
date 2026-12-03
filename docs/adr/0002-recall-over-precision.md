# ADR 0002: Recall over precision

**Status**: accepted (v0.1.0)

**Decision.** Identifiers are redacted when their *shape* matches, even with a bad checksum. The
checksum result is stored in the span metadata. Overlapping detections are merged into the wider
span instead of being dropped. Payment cards are the exception (Luhn is required), because
without it every long number would be a card.

**Why.** A DNI with a typo in its control letter still identifies a person. Over-redacting a date
costs a little readability; under-redacting a name is a data leak.

**Rejected alternative.** Checksum-gated redaction: misses typo'd IDs, which are common in
hand-written forms.
