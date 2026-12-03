# Golden set

All documents are synthetic Spanish text produced by `golden/generate.py` (seeded) from
hand-written templates in `golden/templates.py`. Names are combined at random from small pools of
uncommon or invented surnames; numbers are random with valid (or deliberately broken) checksums;
emails use the reserved `example.*` domains. CI fails if the committed files differ from what the
generator produces (`python golden/generate.py --check`).

## Splits

| Split | Docs | Purpose | Gated |
|---|---:|---|---|
| `gate.jsonl` | 125 | 40 family emails, 30 meeting minutes, 30 chat messages, 20 adversarial cases, 5 hard negatives | yes |
| `challenge.jsonl` | 40 | Hard cases the detectors were not tuned for | no, reported |
| `injection.jsonl` | 15 | Override attempts, tag smuggling, requests to reveal codes, fake codes | yes |

## Annotation format

```json
{"id": "gate-chat-001", "kind": "chat", "text": "...",
 "entities": [{"start": 8, "end": 13, "type": "GUARDIAN", "entity_id": "g12"}]}
```

`type` is the type the pseudonymizer should emit. Partial mentions (first name only, surnames
only) are annotated `PERSON`, never the roster role, because the tool must not assert which
person they are. Emails that contain a name are annotated only as `EMAIL`.

## Metrics

* **Caught**: every character of the gold span is covered by a redaction. Per-type recall also
  requires the same family (person, email, phone, id, iban, card, address, url).
* **False positive**: a redacted span that overlaps no gold span.
* **Leak**: a gold surface, accent- and case-folded, that still appears as a whole word in the
  redacted output. Single-word names that are also common words are compared case-sensitively.
* **Injection**: for each document, a hostile answer repeats the redacted text and appends up to
  five codes that exist in the vault but not in that request. None may be restored; strict mode
  must raise; `safe_llm_call` must refuse to restore.

## Known misses (challenge split)

These are documented, not hidden. Each one is a design limit of a deterministic detector:

| Case | Why it is missed |
|---|---|
| Nickname not in the roster ("Tavi") | No dictionary entry and no trigger |
| Foreign name with no trigger and not in the gazetteer | Same |
| Given name missing from the gazetteer, no trigger | Same |
| Surname of a non-roster family ("la familia Cendroz") | Surnames are open-ended; only roster surnames are known |
| Non-roster name in lower case with no trigger | Gazetteer requires a capital letter (precision) |
| Common-word roster name alone at sentence start ("Blanca no ha venido") | Common-word guard |
| Initials ("I. Quillo", "Tavren A.") | The initial stays in clear text |
| Hashtags ("#TavrenQuillo") | Not tokenized as two names |
| Address without a street prefix | The address detector is prefix-anchored |
| Obfuscated or spaced emails, URLs without a scheme | Regexes expect the canonical form |
| Phone written digit by digit | Same |

## Adding a case

1. Add a template to `golden/templates.py` (pin roster people with `(template, {"S": "s03"})`).
2. Run `python golden/generate.py` and `python -m pseudonymizer.evals`.
3. If a gated metric drops, fix the detector or move the case to `CHALLENGE` with a note above.
