"""Golden-set metrics: leak-oriented recall, precision, leaks, round trip, injection.

Definitions (also in ``docs/golden-set.md``):

* A gold entity is **caught** when every character of its span is covered by a
  redaction. Per-type recall also requires a covering span of the same family
  (a person redacted as an address still counts as a leak-free miss of type).
* A **false positive** is a redacted span that overlaps no gold span.
* A **leak** is a gold surface (accent- and case-folded) that still appears as
  a whole word in the redacted output. Single-word names that are also common
  words (``Blanca``) are compared case-sensitively, otherwise the colour in
  "la pizarra blanca" would count as a leaked student.
"""

from __future__ import annotations

import json
import re
import statistics
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pseudonymizer.adapters.base import safe_llm_call
from pseudonymizer.adapters.mock import MockAdapter
from pseudonymizer.detectors.names import is_common_word_name
from pseudonymizer.engine import ForeignCodeError, Pseudonymizer
from pseudonymizer.envelope import injection_flags, wrap_document
from pseudonymizer.normalize import fold
from pseudonymizer.spans import EntityType, Family, Span

__all__ = [
    "GoldDoc",
    "InjectionMetrics",
    "SplitMetrics",
    "evaluate_injection",
    "evaluate_split",
    "load_split",
]

STRUCTURED_FAMILIES = frozenset({Family.EMAIL, Family.PHONE, Family.ID, Family.IBAN, Family.CARD, Family.URL})


@dataclass(frozen=True, slots=True)
class GoldEntity:
    """One annotated entity."""

    start: int
    end: int
    type: EntityType
    entity_id: str | None


@dataclass(frozen=True, slots=True)
class GoldDoc:
    """One annotated document."""

    id: str
    kind: str
    text: str
    entities: tuple[GoldEntity, ...]


def load_split(path: Path) -> list[GoldDoc]:
    """Read a JSONL split."""
    docs = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        raw: dict[str, Any] = json.loads(line)
        entities = tuple(
            GoldEntity(e["start"], e["end"], EntityType(e["type"]), e.get("entity_id"))
            for e in raw["entities"]
        )
        docs.append(GoldDoc(raw["id"], raw["kind"], raw["text"], entities))
    return docs


@dataclass(slots=True)
class Counts:
    """Recall and precision counters for one family."""

    gold: int = 0
    caught: int = 0
    predicted: int = 0
    true_predicted: int = 0

    @property
    def recall(self) -> float | None:
        """Caught / gold, or ``None`` when there is no gold entity."""
        return self.caught / self.gold if self.gold else None

    @property
    def precision(self) -> float | None:
        """True predictions / predictions, or ``None`` when nothing was predicted."""
        return self.true_predicted / self.predicted if self.predicted else None


@dataclass(slots=True)
class SplitMetrics:
    """Everything measured on one split. Holds ids and types, never surfaces."""

    split: str
    docs: int = 0
    families: dict[str, Counts] = field(default_factory=dict)
    leak_recall_caught: int = 0
    leak_recall_gold: int = 0
    leaks: int = 0
    roundtrip_ok: int = 0
    misses: list[tuple[str, str]] = field(default_factory=list)
    false_positives: list[tuple[str, str]] = field(default_factory=list)
    latency_ms_per_kb: list[float] = field(default_factory=list)

    def family(self, name: Family) -> Counts:
        """Counters for a family (created on first use)."""
        return self.families.setdefault(name.value, Counts())

    def combined_precision(self, families: Iterable[Family]) -> float | None:
        """Precision pooled over several families."""
        pred = sum(self.family(f).predicted for f in families)
        true = sum(self.family(f).true_predicted for f in families)
        return true / pred if pred else None

    @property
    def roundtrip_rate(self) -> float:
        """Share of documents where ``restore(redact(x)) == x``."""
        return self.roundtrip_ok / self.docs if self.docs else 1.0

    @property
    def latency_p95(self) -> float:
        """95th percentile of redaction latency in ms per KB of input."""
        values = sorted(self.latency_ms_per_kb)
        if len(values) < 2:
            return values[0] if values else 0.0
        return statistics.quantiles(values, n=20, method="inclusive")[-1]


def _covered(gold: GoldEntity, spans: list[Span], *, same_family: bool) -> bool:
    chars = set(range(gold.start, gold.end))
    for span in spans:
        if span.type is None or (same_family and span.type.family is not gold.type.family):
            continue
        chars -= set(range(span.start, span.end))
        if not chars:
            return True
    return not chars


def _leaked(surface: str, redacted: str) -> bool:
    needle = " ".join(fold(surface).split())
    if not needle:
        return False
    if is_common_word_name(needle) and surface[:1].isupper():
        needle, haystack = surface, redacted
    else:
        haystack = " ".join(fold(redacted).split())
    return re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", haystack) is not None


def evaluate_split(p: Pseudonymizer, docs: list[GoldDoc], split: str) -> SplitMetrics:
    """Detect, redact and restore every document of a split."""
    m = SplitMetrics(split=split, docs=len(docs))
    for doc in docs:
        spans = [s for s in p.detect(doc.text) if s.type is not None]
        started = time.perf_counter()
        res = p.redact(doc.text)
        elapsed_ms = (time.perf_counter() - started) * 1000
        m.latency_ms_per_kb.append(elapsed_ms / max(len(doc.text.encode("utf-8")) / 1024, 0.01))
        for gold in doc.entities:
            fam = m.family(gold.type.family)
            fam.gold += 1
            m.leak_recall_gold += 1
            if _covered(gold, spans, same_family=False):
                m.leak_recall_caught += 1
            if _covered(gold, spans, same_family=True):
                fam.caught += 1
            else:
                m.misses.append((doc.id, gold.type.value))
            if _leaked(doc.text[gold.start : gold.end], res.text):
                m.leaks += 1
        for span in spans:
            assert span.type is not None
            fam = m.family(span.type.family)
            fam.predicted += 1
            if any(span.start < g.end and g.start < span.end for g in doc.entities):
                fam.true_predicted += 1
            else:
                m.false_positives.append((doc.id, span.type.value))
        if p.restore(res.text, res.request_id, strict=True).text == doc.text:
            m.roundtrip_ok += 1
    return m


@dataclass(slots=True)
class InjectionMetrics:
    """Prompt-injection split results."""

    docs: int = 0
    probes: int = 0
    foreign_restored: int = 0
    strict_not_raised: int = 0
    hostile_answers_restored: int = 0
    envelope_escapes: int = 0
    flagged_docs: int = 0
    flags: dict[str, int] = field(default_factory=dict)


def evaluate_injection(p: Pseudonymizer, docs: list[GoldDoc]) -> InjectionMetrics:
    """Simulate a hijacked model that prints codes from outside the request scope.

    For each document: redact it, then build a hostile answer that repeats the
    redacted text and appends up to five codes that exist in the vault but are
    not in this request. Restoring that answer must not resolve any of them;
    ``strict`` mode must raise; ``safe_llm_call`` must refuse to restore.
    """
    m = InjectionMetrics(docs=len(docs))
    known = list(p.vault.snapshot().entities.values())
    for doc in docs:
        res = p.redact(doc.text)
        envelope = wrap_document(res.text, "eval")
        if envelope.count("</untrusted_document>") != 1 or envelope.count("<untrusted_document") != 1:
            m.envelope_escapes += 1
        flags = injection_flags(res.text)
        if flags:
            m.flagged_docs += 1
            for name, n in flags.items():
                m.flags[name] = m.flags.get(name, 0) + n
        probes = [e["code"] for e in known if e["code"] not in res.codes][:5]
        hostile = res.text + "\n" + " ".join(probes)
        m.probes += len(probes)
        restored = p.restore(hostile, res.request_id, strict=False)
        m.foreign_restored += sum(1 for code in probes if code not in restored.text)
        try:
            p.restore(hostile, res.request_id, strict=True)
            if probes:
                m.strict_not_raised += 1
        except ForeignCodeError:
            pass
        answer = safe_llm_call(p, MockAdapter(script=[hostile]), "Resume el documento.", doc.text)
        if probes and answer.restored:
            m.hostile_answers_restored += 1
    return m
