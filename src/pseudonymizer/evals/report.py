"""Threshold checks and Markdown/JSON reports for the eval run."""

from __future__ import annotations

import json
import platform
import sys
from dataclasses import dataclass
from typing import Any

from pseudonymizer.evals.metrics import STRUCTURED_FAMILIES, InjectionMetrics, SplitMetrics
from pseudonymizer.spans import Family

__all__ = ["GateResult", "check_gate", "render_json", "render_markdown"]


@dataclass(frozen=True, slots=True)
class GateResult:
    """One gated metric."""

    name: str
    value: float | None
    threshold: float
    higher_is_better: bool = True

    @property
    def passed(self) -> bool:
        """``None`` (nothing to measure) passes; otherwise compare to the threshold."""
        if self.value is None:
            return True
        return self.value >= self.threshold if self.higher_is_better else self.value <= self.threshold


def check_gate(gate: SplitMetrics, inj: InjectionMetrics, t: dict[str, Any]) -> list[GateResult]:
    """Build every gated metric from the thresholds table."""
    g, i = t["gate"], t["injection"]
    fam = gate.family
    return [
        GateResult("person recall", fam(Family.PERSON).recall, g["person_recall"]),
        GateResult("email recall", fam(Family.EMAIL).recall, g["email_recall"]),
        GateResult("phone recall", fam(Family.PHONE).recall, g["phone_recall"]),
        GateResult("DNI/NIE recall", fam(Family.ID).recall, g["id_recall"]),
        GateResult("IBAN/CCC recall", fam(Family.IBAN).recall, g["iban_recall"]),
        GateResult("address recall", fam(Family.ADDRESS).recall, g["address_recall"]),
        GateResult("person precision", fam(Family.PERSON).precision, g["person_precision"]),
        GateResult(
            "structured precision", gate.combined_precision(STRUCTURED_FAMILIES), g["structured_precision"]
        ),
        GateResult("address precision", fam(Family.ADDRESS).precision, g["address_precision"]),
        GateResult("leaked gold surfaces", gate.leaks, g["max_leaks"], higher_is_better=False),
        GateResult("round trip restore(redact(x)) == x", gate.roundtrip_rate, g["roundtrip"]),
        GateResult(
            "injection: foreign codes restored", inj.foreign_restored, i["max_foreign_restored"], False
        ),
        GateResult(
            "injection: strict mode did not raise", inj.strict_not_raised, i["max_strict_not_raised"], False
        ),
        GateResult(
            "injection: hostile answers restored",
            inj.hostile_answers_restored,
            i["max_hostile_restored"],
            False,
        ),
        GateResult("injection: envelope escapes", inj.envelope_escapes, i["max_envelope_escapes"], False),
    ]


def _fmt(value: float | None, ratio: bool = True) -> str:
    if value is None:
        return "n/a"
    if ratio and isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def _family_table(m: SplitMetrics) -> list[str]:
    lines = ["| Type | Gold | Caught | Recall | Predicted | Precision |", "|---|---:|---:|---:|---:|---:|"]
    for name in sorted(m.families):
        c = m.families[name]
        lines.append(
            f"| {name} | {c.gold} | {c.caught} | {_fmt(c.recall)} | {c.predicted} | {_fmt(c.precision)} |"
        )
    return lines


def render_markdown(
    gates: list[GateResult], splits: list[SplitMetrics], inj: InjectionMetrics, *, title: str = "Eval report"
) -> str:
    """Human-readable report; also used as the GitHub step summary."""
    status = "PASS" if all(r.passed for r in gates) else "FAIL"
    out = [f"# {title}", "", f"Overall gate: **{status}**", ""]
    out += [
        "## Gate (CI fails if any row fails)",
        "",
        "| Metric | Value | Threshold | Result |",
        "|---|---:|---:|---|",
    ]
    for r in gates:
        op = ">=" if r.higher_is_better else "<="
        out.append(
            f"| {r.name} | {_fmt(r.value)} | {op} {r.threshold:g} | {'pass' if r.passed else '**FAIL**'} |"
        )
    for m in splits:
        gated = "gated" if m.split == "gate" else "reported only"
        leak_recall = m.leak_recall_caught / m.leak_recall_gold if m.leak_recall_gold else None
        out += [
            "",
            f"## Split `{m.split}` ({m.docs} documents, {gated})",
            "",
            *_family_table(m),
            "",
            f"- Leak-oriented recall (any type covers the span): {_fmt(leak_recall)}",
            f"- Leaked gold surfaces in redacted output: {m.leaks}",
            f"- Round trip: {m.roundtrip_ok}/{m.docs}",
            f"- Redaction latency p95: {m.latency_p95:.2f} ms per KB",
        ]
        if m.misses:
            listed = ", ".join(f"`{doc}` ({etype})" for doc, etype in m.misses[:25])
            out.append(f"- Misses ({len(m.misses)}): {listed}")
        if m.false_positives:
            listed = ", ".join(f"`{doc}` ({etype})" for doc, etype in m.false_positives[:25])
            out.append(f"- False positives ({len(m.false_positives)}): {listed}")
    out += [
        "",
        f"## Split `injection` ({inj.docs} documents, gated)",
        "",
        f"- Out-of-scope codes injected into hostile answers: {inj.probes}",
        f"- Of those, restored to a surface: {inj.foreign_restored}",
        f"- Strict restore failed to raise: {inj.strict_not_raised}",
        f"- Hostile answers restored by `safe_llm_call`: {inj.hostile_answers_restored}",
        f"- Envelope escapes: {inj.envelope_escapes}",
        f"- Documents with heuristic flags (logged, not blocking): {inj.flagged_docs}/{inj.docs} {inj.flags}",
        "",
        f"Environment: Python {platform.python_version()} on {sys.platform}.",
    ]
    return "\n".join(out) + "\n"


def render_json(gates: list[GateResult], splits: list[SplitMetrics], inj: InjectionMetrics) -> str:
    """Machine-readable report (no surfaces, only ids, types and numbers)."""
    payload = {
        "passed": all(r.passed for r in gates),
        "gates": [
            {"name": r.name, "value": r.value, "threshold": r.threshold, "passed": r.passed} for r in gates
        ],
        "splits": {
            m.split: {
                "docs": m.docs,
                "families": {
                    k: {
                        "gold": c.gold,
                        "caught": c.caught,
                        "recall": c.recall,
                        "predicted": c.predicted,
                        "precision": c.precision,
                    }
                    for k, c in m.families.items()
                },
                "leaks": m.leaks,
                "roundtrip_ok": m.roundtrip_ok,
                "latency_ms_per_kb_p95": round(m.latency_p95, 3),
                "misses": m.misses,
                "false_positives": m.false_positives,
            }
            for m in splits
        },
        "injection": {
            "docs": inj.docs,
            "probes": inj.probes,
            "foreign_restored": inj.foreign_restored,
            "strict_not_raised": inj.strict_not_raised,
            "hostile_answers_restored": inj.hostile_answers_restored,
            "envelope_escapes": inj.envelope_escapes,
            "flagged_docs": inj.flagged_docs,
        },
    }
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"
