"""XBRL value extraction for NSE financial-results payloads (Plan 98).

Extracts typed values for a frozen concept subset from ``in-bse-fin``
XBRL payloads. Duration semantics are never guessed: when several values
share one concept and period, quarter vs cumulative is resolved only by
cross-file arithmetic against the prior quarter (Plan 96/98 verification);
otherwise values stay ``ambiguous_duration``.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

DURATION_CONCEPTS = frozenset(
    {
        "RevenueFromOperations",
        "OtherIncome",
        "FinanceCosts",
        "DepreciationDepletionAndAmortisationExpense",
        "ProfitBeforeExceptionalItemsAndTax",
        "ExceptionalItemsBeforeTax",
        "ProfitBeforeTax",
        "TaxExpense",
        "ProfitLossForPeriod",
        "BasicEarningsLossPerShareFromContinuingOperations",
        "SegmentRevenue",
        "CashFlowsFromUsedInOperatingActivities",
    }
)
INSTANT_CONCEPTS = frozenset(
    {
        "Assets",
        "CurrentAssets",
        "NoncurrentAssets",
        "EquityAndLiabilities",
        "Equity",
        "EquityShareCapital",
        "OtherEquity",
        "BorrowingsCurrent",
        "BorrowingsNoncurrent",
        "CurrentFinancialLiabilities",
        "NoncurrentFinancialLiabilities",
        "CashAndCashEquivalents",
        "CurrentLiabilities",
        "SegmentAssets",
        "SegmentLiabilities",
    }
)
ALL_CONCEPTS = DURATION_CONCEPTS | INSTANT_CONCEPTS
# Cash-flow statement concepts are cumulative-by-construction in interim
# filings (half-year/full-year statement), never single-quarter.
CUMULATIVE_CONCEPTS = frozenset({"CashFlowsFromUsedInOperatingActivities"})


@dataclass(frozen=True)
class ParsedValue:
    concept: str
    context_id: str
    unit: str
    value: Decimal
    period_kind: str  # instant | quarter | cumulative | ambiguous_duration
    period_start: date | None
    period_end: date | None
    instant: date | None


@dataclass(frozen=True)
class _Context:
    kind: str  # "instant" | "duration"
    start: date | None
    end: date | None
    instant: date | None


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse_date(text: str) -> date | None:
    try:
        return date.fromisoformat(text.strip()[:10])
    except ValueError:
        return None


def _contexts(root: ET.Element) -> dict[str, _Context]:
    contexts: dict[str, _Context] = {}
    for el in root.iter():
        if _local(el.tag) != "context":
            continue
        cid = el.get("id")
        if not cid:
            continue
        start = end = instant = None
        for child in el.iter():
            name = _local(child.tag)
            text = (child.text or "").strip()
            if name == "startDate":
                start = _parse_date(text)
            elif name == "endDate":
                end = _parse_date(text)
            elif name == "instant":
                instant = _parse_date(text)
        kind = "instant" if instant is not None else "duration"
        contexts[cid] = _Context(kind=kind, start=start, end=end, instant=instant)
    return contexts


def _raw_values(
    root: ET.Element, contexts: dict[str, _Context]
) -> list[tuple[str, str, str, Decimal, _Context]]:
    raw: list[tuple[str, str, str, Decimal, _Context]] = []
    for el in root.iter():
        concept = _local(el.tag)
        if concept not in ALL_CONCEPTS:
            continue
        ctx_id = el.get("contextRef")
        if not ctx_id or ctx_id not in contexts:
            continue
        text = (el.text or "").strip()
        if not text:
            continue
        try:
            value = Decimal(text)
        except InvalidOperation:
            continue
        raw.append((concept, ctx_id, el.get("unitRef") or "", value, contexts[ctx_id]))
    return raw


def _duration_kind(
    concept: str,
    relating_to: str,
    group_values: list[Decimal],
    prior_quarter: Mapping[str, Decimal] | None,
    span_days: int | None,
) -> dict[int, str]:
    """Map id(value-entry index within group) -> period_kind (by position)."""
    kinds: dict[int, str] = {}
    if concept in CUMULATIVE_CONCEPTS:
        return dict.fromkeys(range(len(group_values)), "cumulative")
    if len(group_values) == 1:
        if relating_to in ("First Quarter", "Third Quarter"):
            return {0: "quarter"}
        if span_days is not None and span_days <= 100:
            return {0: "quarter"}
        return {0: "cumulative"}
    # Multiple values for one concept+period: resolve only by arithmetic.
    prior = prior_quarter.get(concept) if prior_quarter else None
    if prior is not None:
        for qi, quarter_value in enumerate(group_values):
            for ci, cumulative_value in enumerate(group_values):
                if ci != qi and cumulative_value == prior + quarter_value:
                    kinds[qi] = "quarter"
                    kinds[ci] = "cumulative"
                    return kinds
    return dict.fromkeys(range(len(group_values)), "ambiguous_duration")


def parse_xbrl(
    data: bytes,
    *,
    relating_to: str,
    prior_quarter: Mapping[str, Decimal] | None = None,
) -> tuple[ParsedValue, ...]:
    """Parse one XBRL payload into typed values (never guesses labels)."""
    if b"<!DOCTYPE" in data:
        # Reject DTDs outright: blocks internal-entity expansion attacks.
        # ElementTree additionally never resolves external entities.
        raise ET.ParseError("DOCTYPE declarations are not accepted in XBRL payloads")
    root = ET.fromstring(data)  # noqa: S314 - guarded stdlib parse (see above)
    contexts = _contexts(root)
    raw = _raw_values(root, contexts)

    # Group duration values by (concept, start, end) for kind resolution.
    groups: dict[tuple[str, date | None, date | None], list[int]] = {}
    for idx, (concept, _cid, _unit, _val, ctx) in enumerate(raw):
        if ctx.kind == "duration":
            groups.setdefault((concept, ctx.start, ctx.end), []).append(idx)

    labels: dict[int, str] = {}
    for (concept, start, end), indexes in groups.items():
        span = (end - start).days if start and end else None
        group_values = [raw[i][3] for i in indexes]
        resolved = _duration_kind(
            concept, relating_to, group_values, prior_quarter, span
        )
        for local_idx, raw_idx in enumerate(indexes):
            labels[raw_idx] = resolved.get(local_idx, "ambiguous_duration")

    parsed: list[ParsedValue] = []
    for idx, (concept, cid, unit, value, ctx) in enumerate(raw):
        if ctx.kind == "instant":
            parsed.append(
                ParsedValue(
                    concept, cid, unit, value, "instant", None, None, ctx.instant
                )
            )
        else:
            parsed.append(
                ParsedValue(
                    concept,
                    cid,
                    unit,
                    value,
                    labels.get(idx, "ambiguous_duration"),
                    ctx.start,
                    ctx.end,
                    None,
                )
            )
    return tuple(sorted(parsed, key=lambda v: (v.concept, v.context_id, str(v.value))))
