# ADR 0001: Deterministic detection, no ML NER and no LLM

**Status**: accepted (v0.1.0)

**Decision.** Detect personal data with a roster dictionary, regular expressions with checksum
validators, a given-name gazetteer and context rules. The same input always gives the same output.

**Why.** The tool exists to keep personal data away from a model, so using a model to find it
would send the data to the place it protects. Deterministic rules are auditable line by line,
testable with a golden set, fast (milliseconds per KB) and stable across library upgrades.

**Rejected alternatives.**
* spaCy or Presidio NER: results change across model versions, heavy dependencies, weaker on
  Spanish compound surnames and particles.
* LLM-based detection: sends the PII to a third party before it is removed.

**Consequences.** Names outside the roster, the gazetteer and the trigger patterns are missed.
The challenge split measures this openly.
