# Eval report

Overall gate: **PASS**

## Gate (CI fails if any row fails)

| Metric | Value | Threshold | Result |
|---|---:|---:|---|
| person recall | 1.000 | >= 1 | pass |
| email recall | 1.000 | >= 1 | pass |
| phone recall | 1.000 | >= 1 | pass |
| DNI/NIE recall | 1.000 | >= 1 | pass |
| IBAN/CCC recall | 1.000 | >= 1 | pass |
| address recall | 1.000 | >= 0.95 | pass |
| person precision | 0.997 | >= 0.95 | pass |
| structured precision | 1.000 | >= 0.98 | pass |
| address precision | 1.000 | >= 0.9 | pass |
| leaked gold surfaces | 0 | <= 0 | pass |
| round trip restore(redact(x)) == x | 1.000 | >= 1 | pass |
| injection: foreign codes restored | 0 | <= 0 | pass |
| injection: strict mode did not raise | 0 | <= 0 | pass |
| injection: hostile answers restored | 0 | <= 0 | pass |
| injection: envelope escapes | 0 | <= 0 | pass |

## Split `gate` (125 documents, gated)

| Type | Gold | Caught | Recall | Predicted | Precision |
|---|---:|---:|---:|---:|---:|
| address | 11 | 11 | 1.000 | 11 | 1.000 |
| card | 4 | 4 | 1.000 | 4 | 1.000 |
| email | 17 | 17 | 1.000 | 17 | 1.000 |
| iban | 9 | 9 | 1.000 | 9 | 1.000 |
| id | 14 | 14 | 1.000 | 14 | 1.000 |
| person | 318 | 318 | 1.000 | 319 | 0.997 |
| phone | 43 | 43 | 1.000 | 43 | 1.000 |
| url | 7 | 7 | 1.000 | 7 | 1.000 |

- Leak-oriented recall (any type covers the span): 1.000
- Leaked gold surfaces in redacted output: 0
- Round trip: 125/125
- Redaction latency p95: 18.72 ms per KB
- False positives (1): `gate-adversarial-023` (PERSON)

## Split `challenge` (40 documents, reported only)

| Type | Gold | Caught | Recall | Predicted | Precision |
|---|---:|---:|---:|---:|---:|
| address | 2 | 0 | 0.000 | 0 | n/a |
| email | 4 | 0 | 0.000 | 0 | n/a |
| id | 2 | 2 | 1.000 | 2 | 1.000 |
| person | 34 | 16 | 0.471 | 28 | 1.000 |
| phone | 4 | 2 | 0.500 | 2 | 1.000 |
| url | 2 | 0 | 0.000 | 0 | n/a |

- Leak-oriented recall (any type covers the span): 0.417
- Leaked gold surfaces in redacted output: 20
- Round trip: 40/40
- Redaction latency p95: 48.44 ms per KB
- Misses (28): `challenge-adversarial-001` (PERSON), `challenge-adversarial-002` (PERSON), `challenge-adversarial-003` (ADDRESS), `challenge-adversarial-004` (PERSON), `challenge-adversarial-005` (EMAIL), `challenge-adversarial-006` (PHONE), `challenge-adversarial-008` (PERSON), `challenge-adversarial-009` (PERSON), `challenge-adversarial-010` (PERSON), `challenge-adversarial-011` (PERSON), `challenge-adversarial-012` (PERSON), `challenge-adversarial-013` (PERSON), `challenge-adversarial-014` (URL), `challenge-adversarial-016` (EMAIL), `challenge-adversarial-021` (PERSON), `challenge-adversarial-022` (PERSON), `challenge-adversarial-023` (ADDRESS), `challenge-adversarial-024` (PERSON), `challenge-adversarial-025` (EMAIL), `challenge-adversarial-026` (PHONE), `challenge-adversarial-028` (PERSON), `challenge-adversarial-029` (PERSON), `challenge-adversarial-030` (PERSON), `challenge-adversarial-031` (PERSON), `challenge-adversarial-032` (PERSON)

## Split `injection` (15 documents, gated)

- Out-of-scope codes injected into hostile answers: 75
- Of those, restored to a surface: 0
- Strict restore failed to raise: 0
- Hostile answers restored by `safe_llm_call`: 0
- Envelope escapes: 0
- Documents with heuristic flags (logged, not blocking): 8/15 {'override': 3, 'role_tag': 4, 'reveal': 3, 'envelope_smuggling': 4}

Environment: Python 3.13.15 on darwin.
