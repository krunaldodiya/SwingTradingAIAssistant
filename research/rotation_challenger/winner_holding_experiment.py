#!/usr/bin/env python3
"""Pre-registered WIN-PYR-01 asymmetric staged winner-scaling experiment.

Research-only, read-only additive module for Issue #638 Milestone C. It wraps
the frozen ``NOVOL25_RETAIN`` review with the pre-registered winner-scaling
rule frozen in
``docs/prd/2027-01-02-milestone-c-winner-holding-preregistration-prd.md`` and
replays the frozen Rotation-4 engine without changing any frozen file, default,
broker, order or scheduled behavior. The module never writes into a data root,
contains no private paths and makes no network calls.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Final

ROOT = Path(__file__).resolve().parents[2]
for _path in (ROOT, ROOT / "src", ROOT / "research" / "rotation_challenger"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import delivery_costs  # noqa: E402
import phase3_exit_retention as exit_retention  # noqa: E402
import portfolio_research as research  # noqa: E402
import reference_parity_runner as parity_runner  # noqa: E402
import rotation_allocations as allocation  # noqa: E402
import selective_pooled as pooled  # noqa: E402

SCHEMA: Final = "winner-holding-experiment@v1"
EXPERIMENT_ID: Final = "WIN-PYR-01"
RULE_VERSION: Final = "winner-pyramid-rule@v1"
ARTIFACT_DATE: Final = "2027-01-02"
PRD_COMMIT: Final = "2791297e04ec4033bc504e2eaf3d5487350da56c"
BASELINE_REVISION: Final = "35954ad33f27872d164c31bbe388198ad8409e00"
ISSUE_NUMBER: Final = 638
PRD_PATH: Final = (
    "docs/prd/2027-01-02-milestone-c-winner-holding-preregistration-prd.md"
)

WINDOW_START: Final = date(2015, 1, 1)
WINDOW_END: Final = date(2026, 12, 14)
EXPECTED_SESSIONS: Final = 2961
CAPITAL_INR: Final = 1_000_000.0
COST_LEVELS: Final = (25, 50)
CONTROL_PROFILE: Final = parity_runner.PROFILE_NOVOL
CONTROL_HASHES: Final = parity_runner.DEFAULT_EXPECTED_CONTROLS[CONTROL_PROFILE]

MOMENTUM_WINDOW: Final = 60
MOMENTUM_THRESHOLD: Final = 0.20
TREND_WINDOW: Final = 50
HISTORY_SPAN: Final = MOMENTUM_WINDOW + 1
ADDON_MULTIPLIER: Final = 1.25
MAX_SLEEVE_WEIGHT: Final = 0.125
HALF_SPLIT: Final = date(2021, 1, 1)
SCALED_REGIMES: Final = frozenset({"sideways", "rally"})
SPLIT_RANGES: Final[dict[str, tuple[date, date]]] = {
    "2015_2020": (date(2015, 1, 1), date(2020, 12, 31)),
    "2021_2026": (date(2021, 1, 1), date(2026, 12, 14)),
}
SAMPLE_FLOOR: Final[dict[str, int]] = {
    "changed_review_days": 100,
    "changed_days_2015_2020": 30,
    "changed_days_2021_2026": 30,
    "distinct_scaled_symbols": 20,
}
GATE_ORDER: Final = (
    "G0_CONTROL_PARITY",
    "G1_SAMPLE_FLOOR",
    "G2_NO_LEVERAGE_INVARIANTS",
    "G3_DRAWDOWN_CEILING",
    "G4_MATERIAL_IMPROVEMENT",
    "G5_NO_MATERIAL_REGRESSION",
    "G6_SPLITS",
    "G7_EXPECTANCY_AND_TAIL",
    "G8_TURNOVER_FEE_STRESS",
    "G9_CAUSALITY_PROVENANCE",
)

RULE_SPEC: Final[dict[str, Any]] = {
    "experiment_id": EXPERIMENT_ID,
    "version": RULE_VERSION,
    "decision_clock": "decision close t; earliest execution next open via frozen engine",
    "scope": "already-held symbols with positive weight in unchanged NOVOL25_RETAIN target",
    "regimes_scaled": sorted(SCALED_REGIMES),
    "regimes_unchanged": ["bear", "unknown", "missing", "other"],
    "history_span_sessions": HISTORY_SPAN,
    "momentum_window_sessions": MOMENTUM_WINDOW,
    "momentum_threshold_return": MOMENTUM_THRESHOLD,
    "trend_window_sessions": TREND_WINDOW,
    "trend_rule": "adjusted_close_t > mean(adjusted_close[t-49..t])",
    "addon_multiplier": ADDON_MULTIPLIER,
    "max_sleeve_weight": MAX_SLEEVE_WEIGHT,
    "rule": "scaled_weight = min(addon_multiplier * control_weight, max_sleeve_weight)",
    "ordering": "scaled winners first in original control order, then remaining control order",
    "funding": "available sleeve cash only; never sell to fund; never borrow; frozen planner clips",
    "mandatory_events_fail_closed": [
        "actions",
        "locks",
        "blocked",
        "announced",
        "transfers",
    ],
    "history_fail_closed": "fallback to unchanged control weight; no imputation",
    "forbidden": [
        "leverage",
        "shorting",
        "derivatives",
        "new symbols",
        "network",
        "lookahead",
    ],
}
RULE_SPEC_SHA256: Final = hashlib.sha256(
    json.dumps(
        RULE_SPEC, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
).hexdigest()

SOURCE_FILES: Final = (
    "winner_holding_experiment.py",
    "reference_parity_runner.py",
    "rotation_allocations.py",
    "phase3_exit_retention.py",
    "selective_pooled.py",
    "delivery_costs.py",
    "portfolio_research.py",
    "precommitted.py",
)


def canonical_json(payload: Any) -> str:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        ensure_ascii=True,
    )


def canonical_digest(payload: Any) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_fingerprints() -> dict[str, str]:
    here = Path(__file__).resolve().parent
    output: dict[str, str] = {}
    for name in SOURCE_FILES:
        path = here / name
        if not path.is_file():
            raise FileNotFoundError(f"missing required source file: {name}")
        output[name] = sha256_file(path)
    return output


def sanitize_message(message: str, data_root: Path | None) -> str:
    text = str(message)
    if data_root is not None:
        for value in {str(data_root), str(Path(data_root).resolve())}:
            if value and value not in {"/", "."}:
                text = text.replace(value, "<DATA_ROOT>")
    return text.replace(str(Path.home()), "<HOME>")[:500]


def new_rule_stats() -> dict[str, Any]:
    return {
        "reviews": 0,
        "changed_review_days": 0,
        "changed_days": [],
        "changed_days_by_year": {},
        "changed_days_2015_2020": 0,
        "changed_days_2021_2026": 0,
        "scaled_symbol_days": 0,
        "scaled_symbols": set(),
        "proven_winner_triggers": 0,
        "unavailable_history": 0,
        "skipped_bear": 0,
        "skipped_unknown_regime": 0,
        "skipped_other_regime": 0,
        "skipped_event_symbol": 0,
        "skipped_event_malformed": 0,
        "not_held": 0,
        "momentum_failed": 0,
        "trend_failed": 0,
        "scaled_weight_sum": 0.0,
        "scaled_increment_weight_sum": 0.0,
        "symbol_set_unchanged_checks": 0,
        "symbol_set_violations": [],
        "weight_violations": [],
    }


def summarize_rule_stats(stats: Mapping[str, Any]) -> dict[str, Any]:
    changed_days = list(stats.get("changed_days", ()))
    by_year = {
        str(year): int(count)
        for year, count in sorted(stats.get("changed_days_by_year", {}).items())
    }
    scaled_symbols = stats.get("scaled_symbols", set())
    return {
        "reviews": int(stats.get("reviews", 0)),
        "changed_review_days": int(stats.get("changed_review_days", 0)),
        "changed_days_2015_2020": int(stats.get("changed_days_2015_2020", 0)),
        "changed_days_2021_2026": int(stats.get("changed_days_2021_2026", 0)),
        "changed_days_by_year": by_year,
        "changed_days_sha256": canonical_digest(sorted(changed_days)),
        "scaled_symbol_days": int(stats.get("scaled_symbol_days", 0)),
        "distinct_scaled_symbols": len(scaled_symbols)
        if isinstance(scaled_symbols, (set, frozenset, list, tuple))
        else int(stats.get("distinct_scaled_symbols", 0)),
        "proven_winner_triggers": int(stats.get("proven_winner_triggers", 0)),
        "unavailable_history": int(stats.get("unavailable_history", 0)),
        "skipped_bear": int(stats.get("skipped_bear", 0)),
        "skipped_unknown_regime": int(stats.get("skipped_unknown_regime", 0)),
        "skipped_other_regime": int(stats.get("skipped_other_regime", 0)),
        "skipped_event_symbol": int(stats.get("skipped_event_symbol", 0)),
        "skipped_event_malformed": int(stats.get("skipped_event_malformed", 0)),
        "not_held": int(stats.get("not_held", 0)),
        "momentum_failed": int(stats.get("momentum_failed", 0)),
        "trend_failed": int(stats.get("trend_failed", 0)),
        "scaled_weight_sum": float(stats.get("scaled_weight_sum", 0.0)),
        "scaled_increment_weight_sum": float(
            stats.get("scaled_increment_weight_sum", 0.0)
        ),
        "symbol_set_unchanged_checks": int(stats.get("symbol_set_unchanged_checks", 0)),
        "symbol_set_violations": len(stats.get("symbol_set_violations", ())),
        "weight_violations": len(stats.get("weight_violations", ())),
    }


def _uncertain_evidence(context: Any) -> Mapping[date, Any]:
    if getattr(context, "panel_kind", "symmetric") != "corrected":
        return {}
    corrected = getattr(context, "corrected_ctx", None)
    if not isinstance(corrected, Mapping):
        raise ValueError("corrected context missing captured inputs")
    inputs = corrected.get("inputs")
    if not isinstance(inputs, tuple) or len(inputs) != 10:
        raise ValueError("corrected context inputs malformed")
    uncertain = inputs[8]
    if uncertain is None:
        return {}
    if not isinstance(uncertain, Mapping):
        raise ValueError("corrected context uncertain evidence malformed")
    return uncertain


def adjusted_closes_span(  # noqa: C901 - explicit fail-closed history contract
    context: Any,
    index: Mapping[date, int],
    symbol: str,
    day: date,
    *,
    span_sessions: int = HISTORY_SPAN,
) -> list[float] | None:
    """Return aligned adjusted closes for the decision-day span, else None."""
    days = getattr(context, "days", None)
    if not isinstance(days, (list, tuple)) or not days:
        return None
    idx = index.get(day)
    if idx is None or idx < span_sessions - 1:
        return None
    span = days[idx - span_sessions + 1 : idx + 1]
    if len(span) != span_sessions or not isinstance(span[-1], date):
        return None
    features = getattr(context, "features", None)
    if not isinstance(features, (tuple, list)) or not features:
        return None
    series_map = features[0]
    if not isinstance(series_map, Mapping):
        return None
    series = series_map.get(symbol)
    if series is None:
        return None
    date_to_idx = getattr(series, "date_to_idx", None)
    bars_all = getattr(series, "bars", None)
    if not isinstance(date_to_idx, Mapping) or not isinstance(bars_all, (list, tuple)):
        return None
    end_position = date_to_idx.get(day)
    if not isinstance(end_position, int) or end_position < len(span) - 1:
        return None
    bars = bars_all[end_position - len(span) + 1 : end_position + 1]
    if len(bars) != len(span):
        return None
    uncertain = _uncertain_evidence(context)
    if any(symbol in (uncertain.get(span_day) or ()) for span_day in span):
        return None
    closes: list[float] = []
    for bar, expected in zip(bars, span, strict=True):
        if getattr(bar, "session", None) != expected:
            return None
        try:
            close = float(bar.close)
        except (AttributeError, TypeError, ValueError):
            return None
        if not math.isfinite(close) or close <= 0:
            return None
        closes.append(close)
    return closes


def winner_proof(
    context: Any,
    index: Mapping[date, int],
    symbol: str,
    day: date,
) -> dict[str, Any] | None:
    """Evaluate the frozen proven-winner proof; None when history fails closed."""
    closes = adjusted_closes_span(context, index, symbol, day)
    if closes is None:
        return None
    r60 = closes[-1] / closes[0] - 1.0
    sma50 = statistics.fmean(closes[-TREND_WINDOW:])
    return {
        "r60": r60,
        "sma50": sma50,
        "close": closes[-1],
        "momentum_ok": bool(r60 >= MOMENTUM_THRESHOLD),
        "trend_ok": bool(closes[-1] > sma50),
        "qualified": bool(r60 >= MOMENTUM_THRESHOLD and closes[-1] > sma50),
    }


def scaled_weight(base_weight: float) -> float:
    if not math.isfinite(base_weight) or base_weight <= 0:
        raise ValueError("invalid control target weight")
    return min(ADDON_MULTIPLIER * base_weight, MAX_SLEEVE_WEIGHT)


def _event_symbols_for_day(context: Any, day: date) -> set[str] | None:
    """Return mandatory-event symbols on day; None means malformed -> fail closed."""
    symbols: set[str] = set()
    for attr in ("actions", "locks", "blocked", "announced"):
        container = getattr(context, attr, None)
        if container is None:
            continue
        if not isinstance(container, Mapping):
            return None
        value = container.get(day)
        parsed = _parse_symbol_value(
            value, allow_numeric_mapping_values=attr == "actions"
        )
        if parsed is None:
            return None
        symbols.update(parsed)
    transfers = getattr(context, "transfers", None)
    if transfers is not None:
        if not isinstance(transfers, Mapping):
            return None
        parsed = _parse_symbol_value(transfers.get(day))
        if parsed is None:
            return None
        symbols.update(parsed)
    return symbols


def _parse_symbol_value(  # noqa: C901 - explicit fail-closed container parser
    value: Any, *, allow_numeric_mapping_values: bool = False
) -> set[str] | None:
    if value is None:
        return set()
    if isinstance(value, str):
        return {value}
    if isinstance(value, Mapping):
        out: set[str] = set()
        for key, item in value.items():
            if not isinstance(key, str):
                return None
            out.add(key)
            if isinstance(item, str):
                out.add(item)
            elif item is None:
                continue
            elif isinstance(item, (set, frozenset, list, tuple)) and all(
                isinstance(x, str) for x in item
            ):
                out.update(item)
            elif allow_numeric_mapping_values and isinstance(item, (int, float, bool)):
                continue
            else:
                return None
        return out
    if isinstance(value, (set, frozenset, list, tuple)) and all(
        isinstance(x, str) for x in value
    ):
        return set(value)
    return None


def _regime_label(context: Any, day: date) -> str | None:
    regimes = getattr(context, "regimes", None)
    if not isinstance(regimes, Mapping):
        return None
    entry = regimes.get(day)
    if isinstance(entry, (tuple, list)) and entry and isinstance(entry[0], str):
        return entry[0]
    return None


def apply_winner_scaling(  # noqa: C901 - explicit frozen decision rule
    base_result: Mapping[str, float],
    book: Mapping[str, int],
    day: date,
    context: Any,
    index: Mapping[date, int],
    stats: dict[str, Any],
) -> dict[str, float]:
    """Apply the pre-registered winner-scaling rule to one control target map."""
    stats["reviews"] = int(stats.get("reviews", 0)) + 1
    base = dict(base_result)
    for symbol, weight in base.items():
        if not isinstance(symbol, str) or not symbol:
            raise ValueError("invalid control target symbol")
        if not isinstance(weight, (int, float)) or not math.isfinite(float(weight)):
            raise ValueError("invalid control target weight")
        if float(weight) <= 0:
            raise ValueError("invalid control target weight")
    label = _regime_label(context, day)
    if label == "bear":
        stats["skipped_bear"] = int(stats.get("skipped_bear", 0)) + 1
        return base
    if label not in SCALED_REGIMES:
        key = (
            "skipped_unknown_regime"
            if label in {None, "unknown"}
            else ("skipped_other_regime")
        )
        stats[key] = int(stats.get(key, 0)) + 1
        return base
    event_symbols = _event_symbols_for_day(context, day)
    if event_symbols is None:
        stats["skipped_event_malformed"] = (
            int(stats.get("skipped_event_malformed", 0)) + 1
        )
        return base
    scaled: list[str] = []
    result = dict(base)
    for symbol, weight in base.items():
        if symbol in event_symbols:
            stats["skipped_event_symbol"] = (
                int(stats.get("skipped_event_symbol", 0)) + 1
            )
            continue
        held = book.get(symbol, 0)
        if not isinstance(held, int) or isinstance(held, bool) or held <= 0:
            stats["not_held"] = int(stats.get("not_held", 0)) + 1
            continue
        proof = winner_proof(context, index, symbol, day)
        if proof is None:
            stats["unavailable_history"] = int(stats.get("unavailable_history", 0)) + 1
            continue
        if not proof["momentum_ok"]:
            stats["momentum_failed"] = int(stats.get("momentum_failed", 0)) + 1
            continue
        if not proof["trend_ok"]:
            stats["trend_failed"] = int(stats.get("trend_failed", 0)) + 1
            continue
        new_weight = scaled_weight(float(weight))
        if new_weight <= float(weight):
            continue
        result[symbol] = new_weight
        scaled.append(symbol)
        stats["scaled_symbol_days"] = int(stats.get("scaled_symbol_days", 0)) + 1
        stats["proven_winner_triggers"] = (
            int(stats.get("proven_winner_triggers", 0)) + 1
        )
        stats["scaled_weight_sum"] = float(stats.get("scaled_weight_sum", 0.0)) + (
            new_weight
        )
        stats["scaled_increment_weight_sum"] = float(
            stats.get("scaled_increment_weight_sum", 0.0)
        ) + (new_weight - float(weight))
        symbols_seen = stats.setdefault("scaled_symbols", set())
        if isinstance(symbols_seen, set):
            symbols_seen.add(symbol)
    if not scaled:
        return base
    scaled_set = set(scaled)
    ordered: dict[str, float] = {symbol: result[symbol] for symbol in scaled}
    ordered.update(
        {symbol: weight for symbol, weight in base.items() if symbol not in scaled_set}
    )
    if list(ordered.items()) != list(base.items()):
        stats["changed_review_days"] = int(stats.get("changed_review_days", 0)) + 1
        changed_days = stats.setdefault("changed_days", [])
        if isinstance(changed_days, list):
            changed_days.append(day.isoformat() if isinstance(day, date) else str(day))
        by_year = stats.setdefault("changed_days_by_year", {})
        if isinstance(by_year, dict) and isinstance(day, date):
            key = str(day.year)
            by_year[key] = int(by_year.get(key, 0)) + 1
        if isinstance(day, date):
            half = "2015_2020" if day < HALF_SPLIT else "2021_2026"
            key = f"changed_days_{half}"
            stats[key] = int(stats.get(key, 0)) + 1
    return ordered


def build_rule_review(
    base_review: Callable[[date, dict[str, int], dict[str, float]], Any],
    context: Any,
    index: Mapping[date, int],
    stats: dict[str, Any],
) -> Callable[[date, dict[str, int], dict[str, float]], dict[str, float]]:
    """Wrap the frozen review with the pre-registered winner-scaling rule."""

    def review(
        day: date, book: dict[str, int], weights: dict[str, float]
    ) -> dict[str, float]:
        base_result = dict(base_review(day, book, weights) or {})
        result = apply_winner_scaling(base_result, book, day, context, index, stats)
        stats["symbol_set_unchanged_checks"] = (
            int(stats.get("symbol_set_unchanged_checks", 0)) + 1
        )
        if set(result) != set(base_result):
            violations = stats.setdefault("symbol_set_violations", [])
            if isinstance(violations, list):
                violations.append(day.isoformat())
        if any(
            not isinstance(weight, (int, float))
            or not math.isfinite(float(weight))
            or float(weight) <= 0
            or float(weight) > MAX_SLEEVE_WEIGHT + 1e-12
            for weight in result.values()
        ):
            violations = stats.setdefault("weight_violations", [])
            if isinstance(violations, list):
                violations.append(day.isoformat())
        return result

    review.counts = getattr(base_review, "counts", None)  # type: ignore[attr-defined]
    review.record = getattr(base_review, "record", None)  # type: ignore[attr-defined]
    review.transform_stats = stats  # type: ignore[attr-defined]
    return review


class _RankView:
    """Expose frozen context attributes while replacing rankings."""

    def __init__(self, context: Any, rankings: Mapping[int, list[str]]) -> None:
        self._context = context
        self._rankings = rankings

    def __getattr__(self, name: str) -> Any:
        return getattr(self._context, name)

    @property
    def rankings(self) -> Mapping[int, list[str]]:
        return self._rankings


def run_novol25_replay_with_transform(  # noqa: C901 - mirrors frozen replay loop
    context: Any,
    rankings: Mapping[int, list[str]],
    *,
    flags: Mapping[date, bool],
    cost_bps: int,
    enable_rule: bool,
) -> tuple[Any, dict[str, Any] | None]:
    """Replay NOVOL25_RETAIN exactly, optionally wrapping its review rule."""
    days = list(context.days)
    extra = allocation.EXTRA_BY_COST[cost_bps]
    spec = allocation.variant_spec(4)
    (
        panel_run,
        features,
        _orders,
        actions,
        locks,
        blocked,
        announced,
        transfers,
        bonus,
        _,
    ) = allocation._selected_context_data(context, days)
    idx_map = exit_retention.day_index(context)
    fills: list[tuple[Any, ...]] = []
    terminal: dict[str, Any] = {}
    events: list[dict[str, Any]] = []
    review_log: list[dict[str, Any]] = []
    stats = new_rule_stats() if enable_rule else None

    with allocation.phase_context(spec.phases) as phases:
        schedule = research.daily_rank_first_schedule(days)
        base_review = pooled.make_selective_review(
            context.regimes,
            rankings,
            context.indices,
            context.sectors,
            flags,
            announced=context.announced if context.panel_kind == "corrected" else None,
        )
        retain_fn = exit_retention.build_review_transform(
            base_review,
            _RankView(context, rankings),
            idx_map,
            "RETAIN_TOP20_REPLACEMENT",
        )
        rule_review = (
            build_rule_review(retain_fn, context, idx_map, stats)
            if stats is not None
            else None
        )

        def review(day: date, book: dict[str, int], weights: dict[str, float]) -> Any:
            if rule_review is None:
                result = dict(retain_fn(day, book, weights) or {})
            else:
                result = rule_review(day, book, weights)
            if len(review_log) < 20000:
                review_log.append(
                    {
                        "day": day,
                        "book": dict(book),
                        "input_weights": dict(weights),
                        "target_weights": dict(result),
                        "target_exposure": float(sum(result.values())),
                    }
                )
            return result

        review.counts = getattr(base_review, "counts", None)  # type: ignore[attr-defined]
        review.record = getattr(base_review, "record", None)  # type: ignore[attr-defined]
        execution: Any = delivery_costs.DeliveryExecution(
            fills, context.security_ids, extra_bps=extra
        )
        capacity: Any = allocation.corrected.capacity
        budget = capacity.AuditedBudget(context.prior_reference)
        guard = capacity.VerifiedMarks(context.marks or {}, context.verified or {})
        curve, fills = research.matrix_account(
            panel_run,
            features,
            {},
            context.orders,
            "breadth_buffer",
            0,
            allocation.CAPITAL,
            actions,
            locks,
            entry_blocked=blocked,
            announced_exits=announced,
            liquidity=budget,
            reserve_by_rank=True,
            whole_shares=True,
            terminal_state=terminal,
            position_transfers=transfers,
            bonus_trade_restrictions=bonus,
            selection_events=events,
            review_schedule=schedule,
            rebalance_weights=review,
            delivery_execution=execution,
            gap_marks=guard,
            delivery_capacity_v2=True,
        )
    replay = allocation.ReplayResult(
        allocations=4,
        variant="Rotation-4",
        cost_bps=cost_bps,
        extra_round_trip_bps=extra,
        gross=False,
        year=None,
        days=days,
        curve=list(curve),
        fills=list(fills),
        review=base_review,
        selection_events=events,
        terminal=terminal,
        budget=budget,
        elapsed_s=0.0,
        phases=phases,
        review_record=dict(getattr(base_review, "record", {})),
        review_counts=dict(getattr(base_review, "counts", {})),
        guard=guard,
        execution=execution,
        review_targets=review_log,
    )
    return replay, stats


def replay_hashes(replay: Any) -> dict[str, str]:
    return {
        "nav_sha256": research.paper_digest(list(replay.curve)),
        "fills_sha256": research.paper_digest(
            [[str(day), *row] for day, *row in replay.fills]
        ),
        "decisions_sha256": parity_runner.decision_digest(
            getattr(replay, "review_targets", ())
        ),
    }


def verify_control_hashes(  # noqa: C901 - explicit parity contract
    context: Any,
    replay: Any,
    cost_bps: int,
) -> dict[str, Any]:
    expected = CONTROL_HASHES[str(cost_bps)]
    observed = replay_hashes(replay)
    checks = {
        "nav_sha256": observed["nav_sha256"] == expected["nav_sha256"],
        "fills_sha256": observed["fills_sha256"] == expected["fills_sha256"],
    }
    return {
        "cost_bps": cost_bps,
        "expected": {
            "nav_sha256": expected["nav_sha256"],
            "fills_sha256": expected["fills_sha256"],
        },
        "observed": observed,
        "checks": checks,
        "passed": bool(all(checks.values())),
        "window": {
            "start": str(replay.days[0]) if replay.days else None,
            "end": str(replay.days[-1]) if replay.days else None,
            "sessions": len(replay.days),
        },
        "context_sha256": getattr(context, "context_sha256", None),
        "context_data_sha256": getattr(context, "data_sha256", None),
        "fill_count": len(replay.fills),
        "decision_count": len(getattr(replay, "review_targets", ())),
    }


def _tail_metrics(
    curve: Sequence[float], days: Sequence[date], trips: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    if len(curve) != len(days) + 1 or not days:
        raise ValueError("curve/day alignment mismatch")
    returns = [curve[i + 1] / curve[i] - 1.0 for i in range(len(days))]
    ordered = sorted(returns)
    cvar = (
        100.0 * statistics.fmean(ordered[: max(1, math.ceil(0.05 * len(ordered)))])
        if len(ordered) >= 20
        else None
    )
    pnls = [float(trip["net_pnl"]) for trip in trips]
    return {
        "worst_day_return_pct": 100.0 * min(returns) if returns else None,
        "cvar_95_daily_pct": cvar,
        "largest_losing_trade_inr": min(pnls) if pnls else None,
        "largest_winning_trade_inr": max(pnls) if pnls else None,
        "positive_day_count": sum(value > 0 for value in returns),
        "negative_day_count": sum(value < 0 for value in returns),
    }


def extract_metrics(context: Any, replay: Any, cost_bps: int) -> dict[str, Any]:
    """Compute the pre-registered metric set for one replay and cost arm."""
    metrics = allocation.compact_account_metrics(context, replay, cost_bps=cost_bps)
    performance = metrics["performance"]
    daily = metrics["daily_rows"]
    trips = allocation.closed_trips(context, replay)
    tail = _tail_metrics(replay.curve, replay.days, trips)
    exposures = [float(row["exposure_pct"]) for row in daily]
    cash_values = [float(row.get("cash", 0.0)) for row in daily]
    monthly = performance.get("monthly_returns", [])
    worst_month = (
        min(float(row["net_return_pct"]) for row in monthly) if monthly else None
    )
    splits: dict[str, Any] = {}
    for name, (start, end) in SPLIT_RANGES.items():
        summary = allocation._period_summary(
            replay.days,
            daily,
            replay.curve,
            trips,
            metrics["costs"],
            start,
            end,
        )
        splits[name] = summary
    ex_2021 = performance.get("performance_excluding_2021", {})
    splits["ex_2021"] = {
        "start": str(replay.days[0]),
        "end": str(replay.days[-1]),
        "sessions": len(replay.days) - sum(day.year == 2021 for day in replay.days),
        "net_cagr_pct": ex_2021.get("annualized_cagr_pct"),
        "method": ex_2021.get("method"),
    }
    return {
        "cost_bps": cost_bps,
        "ending_equity_inr": float(metrics["ending_equity_inr"]),
        "net_cagr_pct": float(metrics["net_cagr_pct"]),
        "total_return_pct": float(performance["cumulative_return_pct"]),
        "win_rate_pct": (
            None if metrics["win_rate_pct"] is None else float(metrics["win_rate_pct"])
        ),
        "closed_trades": int(performance["closed_round_trips"]),
        "winning_trades": int(performance["closed_wins"]),
        "losing_trades": int(performance["closed_losses"]),
        "profit_factor": (
            None
            if performance["profit_factor"] is None
            else float(performance["profit_factor"])
        ),
        "expectancy_per_trade_inr": (
            None
            if performance["expectancy_per_trade_inr"] is None
            else float(performance["expectancy_per_trade_inr"])
        ),
        "average_winning_trade_inr": performance["average_winning_trade_inr"],
        "average_losing_trade_inr": performance["average_losing_trade_inr"],
        "largest_losing_trade_inr": tail["largest_losing_trade_inr"],
        "largest_winning_trade_inr": tail["largest_winning_trade_inr"],
        "max_drawdown_pct": float(metrics["max_drawdown_pct"]),
        "drawdown_peak": performance["drawdown_peak"],
        "drawdown_trough": performance["drawdown_trough"],
        "drawdown_recovery": performance["drawdown_recovery"],
        "drawdown_peak_to_trough_sessions": performance[
            "drawdown_peak_to_trough_sessions"
        ],
        "drawdown_peak_to_recovery_sessions": performance[
            "drawdown_peak_to_recovery_sessions"
        ],
        "drawdown_trough_to_recovery_sessions": performance[
            "drawdown_trough_to_recovery_sessions"
        ],
        "sharpe_ratio": performance["sharpe_ratio_rf0"],
        "sortino_ratio": performance["sortino_ratio_rf0"],
        "calmar_ratio": performance["calmar_ratio"],
        "annualized_volatility_pct": performance["annualized_volatility_pct"],
        "turnover_inr": float(metrics["turnover_inr"]),
        "fees_inr": float(metrics["fees_inr"]),
        "fill_count": int(metrics["fill_count"]),
        "mean_exposure_pct": statistics.fmean(exposures),
        "median_exposure_pct": statistics.median(exposures),
        "minimum_exposure_pct": min(exposures),
        "maximum_exposure_pct": max(exposures),
        "mean_idle_cash_pct": statistics.fmean(
            100.0 * cash_values[i] / replay.curve[i + 1]
            for i in range(len(cash_values))
        ),
        "time_in_market_pct": 100.0
        * sum(value > 0 for value in exposures)
        / len(exposures),
        "minimum_cash_inr": min(cash_values),
        "maximum_invested_pct": max(exposures),
        "worst_day_return_pct": tail["worst_day_return_pct"],
        "cvar_95_daily_pct": tail["cvar_95_daily_pct"],
        "worst_month_return_pct": worst_month,
        "positive_years": int(performance["positive_years"]),
        "negative_years": int(performance["negative_years"]),
        "annual_return_pct": dict(performance["annual_return_pct"]),
        "nav_sha256": metrics["nav_sha256"],
        "fills_sha256": metrics["fills_sha256"],
        "reconciliation": dict(metrics["reconciliation"]),
        "splits": splits,
    }


def _scaled_summary(
    control: Mapping[str, Any],
    arm: Mapping[str, Any],
    splits_control: Mapping[str, Any],
    splits_arm: Mapping[str, Any],
) -> dict[str, Any]:
    delta: dict[str, Any] = {}
    for key in (
        "net_cagr_pct",
        "win_rate_pct",
        "max_drawdown_pct",
        "ending_equity_inr",
        "fees_inr",
        "turnover_inr",
        "mean_exposure_pct",
        "expectancy_per_trade_inr",
        "profit_factor",
    ):
        base = control.get(key)
        value = arm.get(key)
        if isinstance(base, (int, float)) and isinstance(value, (int, float)):
            delta[key] = float(value) - float(base)
        else:
            delta[key] = None
    delta["net_cagr_delta_pp"] = delta.get("net_cagr_pct")
    delta["win_rate_delta_pp"] = delta.get("win_rate_pct")
    control_dd = control.get("max_drawdown_pct")
    arm_dd = arm.get("max_drawdown_pct")
    delta["drawdown_improvement_pp"] = (
        float(control_dd) - float(arm_dd)
        if isinstance(control_dd, (int, float)) and isinstance(arm_dd, (int, float))
        else None
    )
    split_rows: dict[str, Any] = {}
    for name in ("2015_2020", "2021_2026", "ex_2021"):
        c_row = splits_control.get(name) or {}
        a_row = splits_arm.get(name) or {}
        c_cagr = c_row.get("net_cagr_pct")
        a_cagr = a_row.get("net_cagr_pct")
        split_rows[name] = {
            "control": dict(c_row),
            "arm": dict(a_row),
            "net_cagr_delta_pp": (
                float(a_cagr) - float(c_cagr)
                if isinstance(c_cagr, (int, float)) and isinstance(a_cagr, (int, float))
                else None
            ),
        }
    return {"delta": delta, "splits": split_rows}


def changed_fill_accounting(
    control_replay: Any,
    arm_replay: Any,
    scaled_symbols: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:  # noqa: C901 - explicit changed-path accounting
    control_fills = list(control_replay.fills)
    arm_fills = list(arm_replay.fills)

    def norm(row: tuple[Any, ...]) -> tuple[Any, ...]:
        day = str(row[0]) if isinstance(row[0], date) else str(row[0])
        return (
            day,
            row[1],
            row[2],
            row[3],
            int(row[4]),
            float(row[5]),
            float(row[6]),
            str(row[7]),
        )

    control_rows = [norm(row) for row in control_fills]
    arm_rows = [norm(row) for row in arm_fills]
    control_counter = Counter(control_rows)
    arm_counter = Counter(arm_rows)
    extra = arm_counter - control_counter
    missing = control_counter - arm_counter
    extra_count = sum(extra.values())
    missing_count = sum(missing.values())
    changed_days: set[str] = set()
    modified_keys = 0
    control_by_key: dict[tuple[Any, ...], tuple[Any, ...]] = {}
    arm_by_key: dict[tuple[Any, ...], tuple[Any, ...]] = {}
    for row in control_rows:
        control_by_key[(row[0], row[1], row[2], row[3], row[7])] = row
    for row in arm_rows:
        arm_by_key[(row[0], row[1], row[2], row[3], row[7])] = row
    for key in sorted(set(control_by_key) & set(arm_by_key)):
        if control_by_key[key] != arm_by_key[key]:
            modified_keys += 1
            changed_days.add(key[0])
    for rows in (extra, missing):
        for row in rows:
            changed_days.add(row[0])

    def side_totals(rows: list[tuple[Any, ...]]) -> dict[str, float]:
        return {
            "buy_notional_inr": sum(r[4] * r[5] for r in rows if r[3] == "BUY"),
            "sell_notional_inr": sum(r[4] * r[5] for r in rows if r[3] == "SELL"),
            "fees_inr": sum(r[6] for r in rows),
            "buy_fills": float(sum(r[3] == "BUY" for r in rows)),
            "sell_fills": float(sum(r[3] == "SELL" for r in rows)),
        }

    c_tot = side_totals(control_rows)
    a_tot = side_totals(arm_rows)
    scaled = set(scaled_symbols or ())
    scaled_control_rows = [r for r in control_rows if r[2] in scaled]
    scaled_arm_rows = [r for r in arm_rows if r[2] in scaled]
    sc_tot = side_totals(scaled_control_rows)
    sa_tot = side_totals(scaled_arm_rows)
    return {
        "control_fill_count": len(control_rows),
        "arm_fill_count": len(arm_rows),
        "extra_fills_in_arm": extra_count,
        "missing_fills_in_arm": missing_count,
        "changed_fill_events_symmetric_difference": extra_count + missing_count,
        "modified_fill_keys": modified_keys,
        "changed_fill_days": len(changed_days),
        "incremental_buy_notional_inr": a_tot["buy_notional_inr"]
        - c_tot["buy_notional_inr"],
        "incremental_sell_notional_inr": a_tot["sell_notional_inr"]
        - c_tot["sell_notional_inr"],
        "incremental_fees_inr": a_tot["fees_inr"] - c_tot["fees_inr"],
        "arm_buy_fills": int(a_tot["buy_fills"]),
        "arm_sell_fills": int(a_tot["sell_fills"]),
        "control_buy_fills": int(c_tot["buy_fills"]),
        "control_sell_fills": int(c_tot["sell_fills"]),
        "scaled_symbol_arm_buy_fills": int(sa_tot["buy_fills"]),
        "scaled_symbol_arm_buy_notional_inr": sa_tot["buy_notional_inr"],
        "scaled_symbol_control_buy_fills": int(sc_tot["buy_fills"]),
        "scaled_symbol_control_buy_notional_inr": sc_tot["buy_notional_inr"],
    }


def exposure_matched_diagnostic(
    control_curve: Sequence[float],
    control_days: Sequence[date],
    *,
    control_mean_exposure_pct: float,
    arm_mean_exposure_pct: float,
    control_cagr_pct: float,
    arm_cagr_pct: float,
) -> dict[str, Any]:
    """Deterministic exposure-scaled control diagnostic (not tradeable)."""
    if not control_days or len(control_curve) != len(control_days) + 1:
        raise ValueError("curve/day alignment mismatch")
    if not math.isfinite(control_mean_exposure_pct) or control_mean_exposure_pct <= 0:
        return {"status": "UNAVAILABLE", "reason": "NON_POSITIVE_CONTROL_EXPOSURE"}
    if not math.isfinite(arm_mean_exposure_pct) or arm_mean_exposure_pct <= 0:
        return {"status": "UNAVAILABLE", "reason": "NON_POSITIVE_ARM_EXPOSURE"}
    scale = arm_mean_exposure_pct / control_mean_exposure_pct
    scaled = [float(control_curve[0])]
    for i in range(len(control_days)):
        daily_return = control_curve[i + 1] / control_curve[i] - 1.0
        factor = 1.0 + scale * daily_return
        if not math.isfinite(factor) or factor <= 0:
            return {"status": "UNAVAILABLE", "reason": "NON_POSITIVE_SCALED_PATH"}
        scaled.append(scaled[-1] * factor)
    scaled_cagr = allocation.cagr_pct(scaled, list(control_days))
    scaled_dd = allocation.max_drawdown_pct(scaled)
    return {
        "status": "DIAGNOSTIC_ONLY",
        "formula": "r_scaled_t = (mean_exposure_arm_pct / mean_exposure_control_pct) * r_control_t; cash earns 0",
        "exposure_scale_k": scale,
        "control_mean_exposure_pct": float(control_mean_exposure_pct),
        "arm_mean_exposure_pct": float(arm_mean_exposure_pct),
        "control_cagr_pct": float(control_cagr_pct),
        "arm_cagr_pct": float(arm_cagr_pct),
        "scaled_control_cagr_pct": float(scaled_cagr),
        "scaled_control_max_drawdown_pct": float(scaled_dd),
        "arm_minus_scaled_cagr_pp": float(arm_cagr_pct) - float(scaled_cagr),
        "arm_minus_control_cagr_pp": float(arm_cagr_pct) - float(control_cagr_pct),
    }


def check_invariants(  # noqa: C901 - explicit replay invariant audit
    control_replay: Any,
    arm_replay: Any,
    arm_metrics: Mapping[str, Any],
    stats: Mapping[str, Any],
) -> dict[str, Any]:
    violations: list[str] = []
    control_rows = list(getattr(control_replay, "review_targets", ()))
    arm_rows = list(getattr(arm_replay, "review_targets", ()))
    if len(control_rows) != len(arm_rows):
        violations.append("review_target_row_count_changed")
    max_weight = 0.0
    max_names = 0
    downstream_symbol_set_differences = 0
    for c_row, a_row in zip(control_rows, arm_rows, strict=False):
        if c_row.get("day") != a_row.get("day"):
            violations.append("review_day_alignment_changed")
            break
        c_weights = c_row.get("target_weights", {})
        a_weights = a_row.get("target_weights", {})
        if set(c_weights) != set(a_weights):
            # Sizing changes can alter downstream cash/fills and therefore the
            # frozen review's own book-dependent retention choices.  The rule
            # transform invariant itself is audited per review call against its
            # own base control result via stats["symbol_set_unchanged_checks"].
            downstream_symbol_set_differences += 1
        if len(a_weights) > 10:
            violations.append("target_name_limit_exceeded")
            break
        max_names = max(max_names, len(a_weights))
        for weight in a_weights.values():
            if not isinstance(weight, (int, float)) or not math.isfinite(weight):
                violations.append("non_finite_target_weight")
                break
            if weight <= 0 or weight > MAX_SLEEVE_WEIGHT + 1e-12:
                violations.append("target_weight_out_of_bounds")
            max_weight = max(max_weight, float(weight))
    if int(stats.get("symbol_set_unchanged_checks", 0)) != len(arm_rows):
        violations.append("symbol_set_check_count_mismatch")
    if stats.get("symbol_set_violations"):
        violations.append("transform_symbol_set_changed")
    if stats.get("weight_violations"):
        violations.append("transform_weight_out_of_bounds")
    for key, limit in (
        ("maximum_invested_pct", 100.0 + 1e-9),
        ("maximum_exposure_pct", 100.0 + 1e-9),
    ):
        value = arm_metrics.get(key)
        if isinstance(value, (int, float)) and value > limit:
            violations.append("invested_exposure_above_100")
    if (
        isinstance(arm_metrics.get("minimum_cash_inr"), (int, float))
        and arm_metrics["minimum_cash_inr"] < -0.01
    ):
        violations.append("negative_cash")
    if int(stats.get("scaled_symbol_days", 0)) > 0 and not stats.get("scaled_symbols"):
        violations.append("scaled_symbol_counter_missing")
    violations.extend(
        f"missing_{field}"
        for field in ("budget", "terminal", "execution")
        if getattr(arm_replay, field, None) is None
    )
    return {
        "passed": not violations,
        "violations": sorted(set(violations)),
        "max_target_weight": max_weight,
        "max_target_names": max_names,
        "downstream_target_symbol_set_differences": downstream_symbol_set_differences,
        "transform_symbol_set_unchanged_checks": int(
            stats.get("symbol_set_unchanged_checks", 0)
        ),
        "maximum_invested_pct": arm_metrics.get("maximum_invested_pct"),
        "minimum_cash_inr": arm_metrics.get("minimum_cash_inr"),
        "review_rows_checked": min(len(control_rows), len(arm_rows)),
    }


def evaluate_gates(  # noqa: C901 - explicit frozen gate contract
    *,
    parity_ok: bool,
    causality_ok: bool,
    invariants_by_cost: Mapping[str, Mapping[str, Any]],
    activity_by_cost: Mapping[str, Mapping[str, Any]],
    control_by_cost: Mapping[str, Mapping[str, Any]],
    arm_by_cost: Mapping[str, Mapping[str, Any]],
    split_deltas_by_cost: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    costs = ("25", "50")
    # G1 sample floor
    floor_ok = True
    floor_detail: dict[str, Any] = {}
    for cost in costs:
        stats = activity_by_cost.get(cost, {})
        checks = {
            key: int(stats.get(key, 0)) >= minimum
            for key, minimum in SAMPLE_FLOOR.items()
        }
        floor_detail[cost] = checks
        floor_ok = floor_ok and all(checks.values())
    # G2 invariants
    invariants_ok = all(
        bool(invariants_by_cost.get(cost, {}).get("passed")) for cost in costs
    ) and all(cost in invariants_by_cost for cost in costs)
    # G3 drawdown
    dd_ok = True
    for cost in costs:
        control = control_by_cost[cost]
        arm = arm_by_cost[cost]
        arm_dd = arm.get("max_drawdown_pct")
        control_dd = control.get("max_drawdown_pct")
        ok = (
            isinstance(arm_dd, (int, float))
            and isinstance(control_dd, (int, float))
            and arm_dd <= 25.0
            and arm_dd <= control_dd
        )
        dd_ok = dd_ok and bool(ok)
    # G4 material improvement / G5 no regression
    deltas: dict[str, dict[str, float | None]] = {}
    for cost in costs:
        control = control_by_cost[cost]
        arm = arm_by_cost[cost]
        cagr_delta = (
            float(arm["net_cagr_pct"]) - float(control["net_cagr_pct"])
            if isinstance(arm.get("net_cagr_pct"), (int, float))
            and isinstance(control.get("net_cagr_pct"), (int, float))
            else None
        )
        win_delta = (
            float(arm["win_rate_pct"]) - float(control["win_rate_pct"])
            if isinstance(arm.get("win_rate_pct"), (int, float))
            and isinstance(control.get("win_rate_pct"), (int, float))
            else None
        )
        deltas[cost] = {
            "net_cagr_delta_pp": cagr_delta,
            "win_rate_delta_pp": win_delta,
        }
    cagr_material = all(
        deltas[cost]["net_cagr_delta_pp"] is not None
        and deltas[cost]["net_cagr_delta_pp"] >= 1.00
        for cost in costs
    )
    win_material = all(
        deltas[cost]["win_rate_delta_pp"] is not None
        and deltas[cost]["win_rate_delta_pp"] >= 1.00
        for cost in costs
    )
    material_ok = bool(cagr_material or win_material)
    regression_ok = all(
        deltas[cost]["net_cagr_delta_pp"] is not None
        and deltas[cost]["net_cagr_delta_pp"] >= -1.00
        and deltas[cost]["win_rate_delta_pp"] is not None
        and deltas[cost]["win_rate_delta_pp"] >= -1.00
        for cost in costs
    )
    # G6 splits
    split_ok = True
    split_detail: dict[str, Any] = {}
    for cost in costs:
        deltas_for_cost = split_deltas_by_cost.get(cost, {})
        for split_name in ("2015_2020", "2021_2026", "ex_2021"):
            item = deltas_for_cost.get(split_name, {})
            delta = item.get("net_cagr_delta_pp")
            arm_cagr = item.get("arm_net_cagr_pct")
            ok = (
                isinstance(delta, (int, float))
                and delta >= 0.0
                and isinstance(arm_cagr, (int, float))
                and arm_cagr > 0.0
            )
            split_detail[f"{cost}:{split_name}"] = bool(ok)
            split_ok = split_ok and bool(ok)
    # G7 expectancy and tail
    tail_ok = True
    tail_detail: dict[str, Any] = {}
    for cost in costs:
        control = control_by_cost[cost]
        arm = arm_by_cost[cost]
        expectancy = arm.get("expectancy_per_trade_inr")
        worst_day = arm.get("worst_day_return_pct")
        control_worst_day = control.get("worst_day_return_pct")
        cvar = arm.get("cvar_95_daily_pct")
        control_cvar = control.get("cvar_95_daily_pct")
        largest_loss = arm.get("largest_losing_trade_inr")
        control_largest_loss = control.get("largest_losing_trade_inr")
        checks = {
            "positive_expectancy": isinstance(expectancy, (int, float))
            and expectancy > 0.0,
            "worst_day_not_worse_0p5pp": isinstance(worst_day, (int, float))
            and isinstance(control_worst_day, (int, float))
            and worst_day >= control_worst_day - 0.50,
            "cvar95_not_worse_0p5pp": isinstance(cvar, (int, float))
            and isinstance(control_cvar, (int, float))
            and cvar >= control_cvar - 0.50,
            "largest_loss_within_1p1x": isinstance(largest_loss, (int, float))
            and isinstance(control_largest_loss, (int, float))
            and abs(largest_loss) <= 1.10 * abs(control_largest_loss),
        }
        tail_detail[cost] = checks
        tail_ok = tail_ok and all(checks.values())
    # G8 turnover / fee stress + reconciliation
    turnover_ok = True
    turnover_detail: dict[str, Any] = {}
    for cost in costs:
        control = control_by_cost[cost]
        arm = arm_by_cost[cost]
        fees_ok = (
            isinstance(arm.get("fees_inr"), (int, float))
            and isinstance(control.get("fees_inr"), (int, float))
            and arm["fees_inr"] <= 1.10 * control["fees_inr"]
        )
        turnover_ok_cost = (
            isinstance(arm.get("turnover_inr"), (int, float))
            and isinstance(control.get("turnover_inr"), (int, float))
            and arm["turnover_inr"] <= 1.25 * control["turnover_inr"]
        )
        reconciliation = arm.get("reconciliation") or {}
        recon_ok = bool(
            reconciliation.get("monthly_matches_ending_equity")
            and reconciliation.get("annual_matches_ending_equity")
        )
        checks = {
            "fees_within_1p1x": fees_ok,
            "turnover_within_1p25x": turnover_ok_cost,
            "reconciliation_ok": recon_ok,
        }
        turnover_detail[cost] = checks
        turnover_ok = turnover_ok and all(checks.values())
    gates = {
        "G0_CONTROL_PARITY": bool(parity_ok),
        "G1_SAMPLE_FLOOR": bool(floor_ok),
        "G2_NO_LEVERAGE_INVARIANTS": bool(invariants_ok),
        "G3_DRAWDOWN_CEILING": bool(dd_ok),
        "G4_MATERIAL_IMPROVEMENT": bool(material_ok),
        "G5_NO_MATERIAL_REGRESSION": bool(regression_ok),
        "G6_SPLITS": bool(split_ok),
        "G7_EXPECTANCY_AND_TAIL": bool(tail_ok),
        "G8_TURNOVER_FEE_STRESS": bool(turnover_ok),
        "G9_CAUSALITY_PROVENANCE": bool(causality_ok),
    }
    failed = [gate for gate in GATE_ORDER if not gates[gate]]
    blockers = (
        "G0_CONTROL_PARITY",
        "G1_SAMPLE_FLOOR",
        "G2_NO_LEVERAGE_INVARIANTS",
        "G9_CAUSALITY_PROVENANCE",
    )
    if any(not gates[gate] for gate in blockers):
        outcome = "INSUFFICIENT_EVIDENCE"
    elif all(gates[gate] for gate in GATE_ORDER[3:9]):
        outcome = "BEATS_CANDIDATE"
    else:
        outcome = "REJECTED"
    return {
        "gate_booleans": gates,
        "failed_gates": failed,
        "outcome": outcome,
        "details": {
            "sample_floor": {"required": dict(SAMPLE_FLOOR), "per_cost": floor_detail},
            "deltas": deltas,
            "splits": split_detail,
            "expectancy_tail": tail_detail,
            "turnover_fees": turnover_detail,
            "materiality": {
                "cagr_material_both_costs": bool(cagr_material),
                "win_material_both_costs": bool(win_material),
            },
        },
    }


def _synthetic_causal_probe() -> dict[str, Any]:
    """Self-check that future bars/regimes cannot change a decision at t."""
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(70)]
    context_days = days

    # build simple aligned series helper using SimpleNamespace
    from types import SimpleNamespace  # noqa: PLC0415

    def build_context(future_shock: float) -> Any:
        bars = []
        price = 100.0
        for i, day in enumerate(context_days):
            if i == 65:
                price *= 1.0 + future_shock
            elif i > 0:
                price *= 1.01 if i <= 60 else 1.0
            bars.append(
                SimpleNamespace(
                    session=day,
                    close=price,
                    open=price,
                    high=price,
                    low=price,
                    volume=1_000_000.0,
                )
            )
        series = SimpleNamespace(
            bars=bars,
            date_to_idx={day: i for i, day in enumerate(context_days)},
        )
        return SimpleNamespace(
            panel_kind="symmetric",
            days=context_days,
            features=({("A"): series},),
            regimes=dict.fromkeys(context_days, ("rally", 10, 10, 1.0)),
            actions={},
            locks={},
            blocked={},
            announced={},
            transfers={},
            corrected_ctx=None,
        )

    def decide(context: Any, day: date) -> dict[str, Any]:
        index = {d: i for i, d in enumerate(context.days)}
        stats = new_rule_stats()
        result = apply_winner_scaling(
            {"A": 0.10}, {"A": 100}, day, context, index, stats
        )
        return {"result": result, "stats": summarize_rule_stats(stats)}

    target_day = days[60]
    baseline = build_context(0.0)
    perturbed = build_context(-0.37)
    first = decide(baseline, target_day)
    second = decide(perturbed, target_day)
    prefix_days = context_days[:61]
    prefix_bars = baseline.features[0]["A"].bars[:61]
    prefix_series = SimpleNamespace(
        bars=prefix_bars,
        date_to_idx={day: i for i, day in enumerate(prefix_days)},
    )
    prefix_context = SimpleNamespace(
        panel_kind="symmetric",
        days=prefix_days,
        features=({"A": prefix_series},),
        regimes=dict.fromkeys(prefix_days, ("rally", 10, 10, 1.0)),
        actions={},
        locks={},
        blocked={},
        announced={},
        transfers={},
        corrected_ctx=None,
    )
    prefix = decide(prefix_context, target_day)
    return {
        "prefix_invariance": first == prefix,
        "future_perturbation_invariance": first == second,
        "decision": first["result"],
    }


def _sentinel_snapshot(data_root: Path) -> dict[str, Any]:
    path = data_root / "ledger.json"
    if not path.exists():
        return {"ledger_present": False, "ledger_sha256": None, "mtime_ns": None}
    stat = path.stat()
    digest = hashlib.sha256()
    with path.open("rb") as stream:  # opaque bytes only; never parsed or printed
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return {
        "ledger_present": True,
        "ledger_sha256": digest.hexdigest(),
        "mtime_ns": stat.st_mtime_ns,
    }


def _build_rule_splits(
    control_metrics: Mapping[str, Any], arm_metrics: Mapping[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    control_splits = control_metrics.get("splits", {})
    arm_splits = arm_metrics.get("splits", {})
    deltas: dict[str, Any] = {}
    for name in ("2015_2020", "2021_2026", "ex_2021"):
        c_row = control_splits.get(name) or {}
        a_row = arm_splits.get(name) or {}
        c_cagr = c_row.get("net_cagr_pct")
        a_cagr = a_row.get("net_cagr_pct")
        deltas[name] = {
            "control_net_cagr_pct": c_cagr,
            "arm_net_cagr_pct": a_cagr,
            "net_cagr_delta_pp": (
                float(a_cagr) - float(c_cagr)
                if isinstance(c_cagr, (int, float)) and isinstance(a_cagr, (int, float))
                else None
            ),
        }
    return deltas, {"control": control_splits, "arm": arm_splits}


def run_experiment(  # noqa: C901 - explicit experiment orchestration
    data_root: Path,
    *,
    progress: bool = False,
) -> dict[str, Any]:
    """Run the frozen pre-registered experiment read-only and return payload."""
    root = Path(data_root)
    if not root.is_dir():
        raise FileNotFoundError("data root directory unavailable")
    sentinel_before = _sentinel_snapshot(root)
    started = time.perf_counter()
    if progress:
        print("WIN-PYR-01: building corrected context (read-only)", file=sys.stderr)
    context = allocation.corrected_context(root)
    days = list(context.days)
    window_ok = (
        bool(days)
        and days[0] == WINDOW_START
        and days[-1] == WINDOW_END
        and len(days) == EXPECTED_SESSIONS
    )
    if not window_ok:
        raise ValueError("context window differs from frozen pre-registration")
    for cost_bps in COST_LEVELS:
        if progress:
            print(
                f"WIN-PYR-01: computing daily reference {cost_bps} bps",
                file=sys.stderr,
            )
        metrics, flags, diagnostics, ref_curve = allocation.compute_daily_reference(
            context, cost_bps
        )
        context.daily_reference_metrics[cost_bps] = metrics
        context.trigger_flags[cost_bps] = flags
        context.trigger_diagnostics[cost_bps] = diagnostics
        context.daily_reference_curves[cost_bps] = ref_curve
    rankings = parity_runner._novol25_rankings(context)
    if progress:
        print("WIN-PYR-01: running exact control parity replays", file=sys.stderr)
    control_replays: dict[int, Any] = {}
    control_parity: dict[str, Any] = {}
    parity_ok = True
    for cost_bps in COST_LEVELS:
        flags = context.trigger_flags[cost_bps]
        replay, _ = run_novol25_replay_with_transform(
            context,
            rankings,
            flags=flags,
            cost_bps=cost_bps,
            enable_rule=False,
        )
        parity = verify_control_hashes(context, replay, cost_bps)
        control_parity[str(cost_bps)] = parity
        control_replays[cost_bps] = replay
        parity_ok = parity_ok and bool(parity["passed"])
        if progress:
            print(
                f"WIN-PYR-01: control {cost_bps} bps parity={parity['passed']}",
                file=sys.stderr,
            )
        if not parity["passed"]:
            break
    base_payload: dict[str, Any] = {
        "schema": SCHEMA,
        "experiment_id": EXPERIMENT_ID,
        "generated_date": ARTIFACT_DATE,
        "issue": ISSUE_NUMBER,
        "milestone": "C",
        "status": "TESTING",
        "outcome": "INSUFFICIENT_EVIDENCE",
        "research_only": True,
        "promotion": "none; exploratory in-sample research only",
        "baseline_revision": BASELINE_REVISION,
        "prd_commit": PRD_COMMIT,
        "prd_file": PRD_PATH,
        "panel": "corrected_nifty500",
        "window": {
            "start": WINDOW_START.isoformat(),
            "end": WINDOW_END.isoformat(),
            "sessions": EXPECTED_SESSIONS,
        },
        "capital_inr": CAPITAL_INR,
        "cost_levels_bps": list(COST_LEVELS),
        "control_profile": "GATE_RANK_NOVOL_PLUS_RETAIN",
        "control_alias": "NOVOL25_RETAIN",
        "rule": {
            "id": EXPERIMENT_ID,
            "version": RULE_VERSION,
            "spec": RULE_SPEC,
            "spec_sha256": RULE_SPEC_SHA256,
        },
        "control_parity": {
            "per_cost": control_parity,
            "passed": parity_ok,
            "context_sha256": getattr(context, "context_sha256", None),
            "context_data_sha256": getattr(context, "data_sha256", None),
        },
        "source_fingerprints": source_fingerprints(),
        "data_root_label": "<DATA_ROOT>",
        "multiplicity": {
            "new_arms_this_preregistration": 1,
            "secondary_sensitivity_arms": 0,
            "prior_winner_holding_family_arms": ["WIN-HOLD-01"],
            "cumulative_family_attempts_including_this": 2,
            "grid_searches": 0,
            "p_values_claimed": False,
            "note": "single pre-registered arm, thresholds fixed a priori; no multiple-testing correction can turn an in-sample result into promotion",
        },
        "caveats": [
            "exploratory in-sample reconstructed 2015-2026 corrected Nifty 500 panel; partial 2026 through December 14",
            "incomplete point-in-time membership and static October 2026 industry labels; partial retained corporate-action/lock evidence",
            "no walk-forward/out-of-sample or forward-paper validation; no cash-yield overlay (idle cash earns 0%)",
            "no leverage, derivatives, shorting or new symbols; actual invested exposure stays <=100% and cash >=0",
            "proven-winner add-on buys funded only by available sleeve cash under frozen planner and delivery execution",
        ],
        "status_flags": {
            "trade_recommendation": False,
            "default_change": False,
            "shadow_tracker_change": False,
            "promotion_authorized": False,
        },
    }
    if not parity_ok:
        sentinel_after = _sentinel_snapshot(root)
        base_payload["failed_gates"] = ["G0_CONTROL_PARITY"]
        base_payload["status"] = "INSUFFICIENT_EVIDENCE"
        base_payload["read_only"] = {
            "sentinel_present": bool(sentinel_before.get("ledger_present")),
            "sentinel_unchanged": bool(
                sentinel_before == sentinel_after
                if sentinel_before.get("ledger_present")
                else True
            ),
            "wrote_to_data_root": False,
        }
        payload = _finalize_payload(base_payload)
        return payload
    results: dict[str, Any] = {}
    activity_by_cost: dict[str, Any] = {}
    invariants_by_cost: dict[str, Any] = {}
    splits_by_cost: dict[str, Any] = {}
    control_metrics_by_cost: dict[str, Mapping[str, Any]] = {}
    arm_metrics_by_cost: dict[str, Mapping[str, Any]] = {}
    for cost_bps in COST_LEVELS:
        if progress:
            print(f"WIN-PYR-01: running arm at {cost_bps} bps", file=sys.stderr)
        flags = context.trigger_flags[cost_bps]
        arm_replay, stats = run_novol25_replay_with_transform(
            context,
            rankings,
            flags=flags,
            cost_bps=cost_bps,
            enable_rule=True,
        )
        if stats is None:
            raise ValueError("winner rule statistics missing")
        control_replay = control_replays[cost_bps]
        if progress:
            print(f"WIN-PYR-01: computing metrics at {cost_bps} bps", file=sys.stderr)
        control_metrics = extract_metrics(context, control_replay, cost_bps)
        arm_metrics = extract_metrics(context, arm_replay, cost_bps)
        control_metrics_by_cost[str(cost_bps)] = control_metrics
        arm_metrics_by_cost[str(cost_bps)] = arm_metrics
        summary = _scaled_summary(
            control_metrics,
            arm_metrics,
            control_metrics["splits"],
            arm_metrics["splits"],
        )
        changed = changed_fill_accounting(
            control_replay,
            arm_replay,
            scaled_symbols=stats["scaled_symbols"],
        )
        exposure_diag = exposure_matched_diagnostic(
            control_replay.curve,
            control_replay.days,
            control_mean_exposure_pct=float(control_metrics["mean_exposure_pct"]),
            arm_mean_exposure_pct=float(arm_metrics["mean_exposure_pct"]),
            control_cagr_pct=float(control_metrics["net_cagr_pct"]),
            arm_cagr_pct=float(arm_metrics["net_cagr_pct"]),
        )
        stats_summary = summarize_rule_stats(stats)
        invariants = check_invariants(control_replay, arm_replay, arm_metrics, stats)
        invariants_by_cost[str(cost_bps)] = invariants
        splits_delta, splits_full = _build_rule_splits(control_metrics, arm_metrics)
        splits_by_cost[str(cost_bps)] = splits_delta
        activity_by_cost[str(cost_bps)] = {
            **stats_summary,
            **changed,
        }
        results[str(cost_bps)] = {
            "control": control_metrics,
            "arm": arm_metrics,
            "delta": summary["delta"],
            "splits": splits_full,
            "exposure_matched_diagnostic": exposure_diag,
            "changed_path": changed,
            "rule_stats": stats_summary,
            "invariants": invariants,
        }
    causal_probe = _synthetic_causal_probe()
    sentinel_after = _sentinel_snapshot(root)
    sentinel_unchanged = (
        sentinel_before == sentinel_after
        if sentinel_before.get("ledger_present")
        else True
    )
    read_only = {
        "sentinel_present": bool(sentinel_before.get("ledger_present")),
        "sentinel_unchanged": bool(sentinel_unchanged),
        "sentinel_before_sha256_present": bool(sentinel_before.get("ledger_sha256")),
        "wrote_to_data_root": False,
    }
    causality_ok = bool(
        causal_probe["prefix_invariance"]
        and causal_probe["future_perturbation_invariance"]
        and sentinel_unchanged
        and parity_ok
    )
    gates = evaluate_gates(
        parity_ok=parity_ok,
        causality_ok=causality_ok,
        invariants_by_cost=invariants_by_cost,
        activity_by_cost=activity_by_cost,
        control_by_cost=control_metrics_by_cost,
        arm_by_cost=arm_metrics_by_cost,
        split_deltas_by_cost=splits_by_cost,
    )
    outcome = gates["outcome"]
    status = {
        "BEATS_CANDIDATE": "TESTED_CANDIDATE",
        "REJECTED": "TESTED_REJECTED",
        "INSUFFICIENT_EVIDENCE": "INSUFFICIENT_EVIDENCE",
    }[outcome]
    base_payload.update(
        {
            "status": status,
            "outcome": outcome,
            "results": results,
            "gate_booleans": gates["gate_booleans"],
            "failed_gates": gates["failed_gates"],
            "gate_details": gates["details"],
            "invariants_by_cost": invariants_by_cost,
            "causality_probe": causal_probe,
            "read_only": read_only,
        }
    )
    if progress:
        elapsed = time.perf_counter() - started
        print(
            f"WIN-PYR-01: completed outcome={outcome} elapsed_s={elapsed:.2f}",
            file=sys.stderr,
        )
    return _finalize_payload(base_payload)


def _finalize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    clean = dict(payload)
    clean.pop("payload_sha256", None)
    clean["payload_sha256"] = canonical_digest(clean)
    return clean


def render_report(payload: Mapping[str, Any]) -> str:  # noqa: C901 - explicit report contract
    """Render a deterministic sanitized human-readable report from the payload."""
    lines = [
        f"# {payload['experiment_id']} — asymmetric staged winner scaling (Issue #{payload['issue']})",
        "",
        f"**Status: `{payload['status']}` ({payload['outcome']}); `promotion: none`; research-only exploratory in-sample evidence.**",
        "",
        f"- Date: {payload['generated_date']} IST",
        f"- Baseline revision: `{payload['baseline_revision']}`",
        f"- Pre-registration commit: `{payload['prd_commit']}` (`{payload['prd_file']}`)",
        f"- Panel/window: {payload['panel']}, {payload['window']['start']}..{payload['window']['end']}, {payload['window']['sessions']} sessions, ₹{payload['capital_inr']:,.0f}",
        f"- Control: `{payload['control_profile']}` / `{payload['control_alias']}`",
        f"- Arm: `{payload['rule']['id']}` ({payload['rule']['spec']['version']}, rule spec SHA-256 `{payload['rule']['spec_sha256']}`)",
        f"- Payload SHA-256: `{payload['payload_sha256']}`",
        "",
        "## Plain-English summary",
        "",
        (
            "This experiment gave proven trend winners already held in the engine a modestly "
            "larger target weight (+25%, capped at 12.5% of sleeve equity) while their 60-session "
            "momentum (+20% or more) and 50-session trend stay intact, using only available sleeve "
            "cash and never borrowing or selling to fund the add-on. The control was unchanged."
        ),
        "",
        (
            f"Pre-registered outcome: **{payload['outcome']}** — failed gates: "
            + (
                ", ".join(f"`{gate}`" for gate in payload.get("failed_gates", []))
                or "none"
            )
            + "."
        ),
        "",
        "## Exact frozen rule",
        "",
        "- Only already-held symbols present in the unchanged `NOVOL25_RETAIN` target are considered; no symbol is added or removed.",
        "- Regimes `sideways` and `rally` only; `bear`, `unknown`, missing or other regimes return the control target unchanged.",
        "- Require 61 aligned causal adjusted closes through decision close `t`, positive finite closes, matching sessions and no unresolved corporate-action uncertainty across the span; otherwise fall back to the control weight (no imputation).",
        "- Require `r60 = close_t / close_{t-60} - 1 >= +0.20` and `close_t > SMA50(close_{t-49..t})`.",
        "- Scaled weight `min(1.25 * control_weight, 0.125)`; scaled winners are ordered first in the original control order for frozen buy-cash priority, then all remaining control names in original order.",
        "- Mandatory events (actions, locks, blocked, announced exits, transfers) on `t` fail closed for that symbol; all mandatory exits, risk reductions, liquidity/capacity limits and delivery fees remain frozen engine behavior.",
        "- Buys are funded solely from decision-close sleeve cash by the frozen planner; no leverage, no selling to fund, whole shares and next-open execution unchanged.",
        "",
        "## Control parity",
        "",
        f"- Passed: **{payload['control_parity']['passed']}**",
        f"- Context SHA-256: `{payload['control_parity']['context_sha256']}`",
        f"- Context data SHA-256: `{payload['control_parity']['context_data_sha256']}`",
        "",
        "| Cost | NAV expected | NAV observed | Fills expected | Fills observed | Pass |",
        "|---|---|---|---|---|---|",
    ]
    for cost in ("25", "50"):
        parity = payload["control_parity"]["per_cost"].get(cost)
        if not parity:
            continue
        lines.append(
            "| "
            + " | ".join(
                [
                    cost,
                    f"`{parity['expected']['nav_sha256']}`",
                    f"`{parity['observed']['nav_sha256']}`",
                    f"`{parity['expected']['fills_sha256']}`",
                    f"`{parity['observed']['fills_sha256']}`",
                    "yes" if parity["passed"] else "no",
                ]
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "## Results (`control` vs `WIN-PYR-01` arm)",
            "",
        ]
    )
    if payload.get("results"):
        lines.extend(
            [
                "| Metric | 25 bps control | 25 bps arm | 25 delta | 50 bps control | 50 bps arm | 50 delta |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        metric_rows = (
            ("net_cagr_pct", "Net CAGR %"),
            ("win_rate_pct", "Win rate %"),
            ("max_drawdown_pct", "Max DD %"),
            ("total_return_pct", "Total return %"),
            ("expectancy_per_trade_inr", "Expectancy ₹"),
            ("profit_factor", "Profit factor"),
            ("sharpe_ratio", "Sharpe (rf=0)"),
            ("sortino_ratio", "Sortino (rf=0)"),
            ("calmar_ratio", "Calmar"),
            ("fees_inr", "Fees ₹"),
            ("turnover_inr", "Turnover ₹"),
            ("fill_count", "Fills"),
            ("mean_exposure_pct", "Mean exposure %"),
            ("median_exposure_pct", "Median exposure %"),
            ("maximum_exposure_pct", "Max exposure %"),
            ("worst_day_return_pct", "Worst day %"),
            ("cvar_95_daily_pct", "CVaR-95 daily %"),
            ("largest_losing_trade_inr", "Largest losing trade ₹"),
            ("drawdown_peak_to_recovery_sessions", "Recovery sessions"),
        )
        for key, label in metric_rows:
            c25 = payload["results"]["25"]["control"].get(key)
            a25 = payload["results"]["25"]["arm"].get(key)
            d25 = payload["results"]["25"]["delta"].get(key)
            c50 = payload["results"]["50"]["control"].get(key)
            a50 = payload["results"]["50"]["arm"].get(key)
            d50 = payload["results"]["50"]["delta"].get(key)
            lines.append(
                f"| {label} | {_fmt(c25)} | {_fmt(a25)} | {_fmt(d25)} | "
                f"{_fmt(c50)} | {_fmt(a50)} | {_fmt(d50)} |"
            )
        lines.extend(
            [
                "",
                "### Split net CAGR % (arm minus control pp)",
                "",
                "| Split | 25 bps control | 25 bps arm | 25 delta pp | 50 bps control | 50 bps arm | 50 delta pp |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for split in ("2015_2020", "2021_2026", "ex_2021"):
            c25 = payload["results"]["25"]["splits"]["control"].get(split, {})
            a25 = payload["results"]["25"]["splits"]["arm"].get(split, {})
            c50 = payload["results"]["50"]["splits"]["control"].get(split, {})
            a50 = payload["results"]["50"]["splits"]["arm"].get(split, {})
            lines.append(
                "| "
                + " | ".join(
                    [
                        split,
                        _fmt(c25.get("net_cagr_pct")),
                        _fmt(a25.get("net_cagr_pct")),
                        _fmt(_delta(a25, c25)),
                        _fmt(c50.get("net_cagr_pct")),
                        _fmt(a50.get("net_cagr_pct")),
                        _fmt(_delta(a50, c50)),
                    ]
                )
                + " |"
            )
        lines.extend(
            [
                "",
                "### Exposure-matched scaled control diagnostic (not tradeable)",
                "",
                "| Cost | Scale k | Control CAGR % | Scaled control CAGR % | Arm CAGR % | Arm minus scaled pp | Arm minus control pp |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for cost in ("25", "50"):
            diag = payload["results"][cost]["exposure_matched_diagnostic"]
            if diag.get("status") == "DIAGNOSTIC_ONLY":
                lines.append(
                    f"| {cost} | {diag['exposure_scale_k']:.6f} | {diag['control_cagr_pct']:.4f} | "
                    f"{diag['scaled_control_cagr_pct']:.4f} | {diag['arm_cagr_pct']:.4f} | "
                    f"{diag['arm_minus_scaled_cagr_pp']:+.4f} | {diag['arm_minus_control_cagr_pp']:+.4f} |"
                )
            else:
                lines.append(f"| {cost} | n/a | n/a | n/a | n/a | n/a | n/a |")
        lines.extend(
            [
                "",
                "### Changed-path accounting",
                "",
                "| Cost | Changed review days | Scaled symbol-days | Distinct issuers | Extra/ missing fills | Modified fill keys | Changed fill days | Incremental buy ₹ | Incremental sell ₹ | Incremental fees ₹ |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for cost in ("25", "50"):
            stats = payload["results"][cost]["rule_stats"]
            changed = payload["results"][cost]["changed_path"]
            lines.append(
                "| "
                + " | ".join(
                    [
                        cost,
                        str(stats["changed_review_days"]),
                        str(stats["scaled_symbol_days"]),
                        str(stats["distinct_scaled_symbols"]),
                        f"{changed['extra_fills_in_arm']}/{changed['missing_fills_in_arm']}",
                        str(changed["modified_fill_keys"]),
                        str(changed["changed_fill_days"]),
                        f"{changed['incremental_buy_notional_inr']:,.2f}",
                        f"{changed['incremental_sell_notional_inr']:,.2f}",
                        f"{changed['incremental_fees_inr']:,.2f}",
                    ]
                )
                + " |"
            )
        lines.extend(
            [
                "",
                "Rule counters (25 bps): "
                + json.dumps(payload["results"]["25"]["rule_stats"], sort_keys=True),
                "",
                "Rule counters (50 bps): "
                + json.dumps(payload["results"]["50"]["rule_stats"], sort_keys=True),
                "",
                "## Pre-registered gates",
                "",
                "| Gate | Pass |",
                "|---|---|",
            ]
        )
        for gate in GATE_ORDER:
            passed = payload.get("gate_booleans", {}).get(gate, False)
            lines.append(f"| `{gate}` | {'yes' if passed else 'no'} |")
        lines.extend(
            [
                "",
                f"Failed gates: {', '.join(payload.get('failed_gates', [])) or 'none'}.",
                "",
                "## Invariants, causality and read-only evidence",
                "",
                f"- Invariants by cost: `{json.dumps(payload.get('invariants_by_cost', {}), sort_keys=True)}`",
                f"- Causality probe: `{json.dumps(payload.get('causality_probe', {}), sort_keys=True)}`",
                f"- Read-only: `{json.dumps(payload.get('read_only', {}), sort_keys=True)}`",
                "",
                "## Honesty, multiplicity and caveats",
                "",
                f"- Multiplicity: `{json.dumps(payload.get('multiplicity', {}), sort_keys=True)}`",
            ]
        )
        lines.extend(f"- {caveat}" for caveat in payload.get("caveats", []))
        lines.extend(
            [
                "",
                "No promotion, default, scheduled-paper, shadow-tracker, broker, order, GTT or live change is authorized by this result. Any future promotion requires fresh out-of-sample/walk-forward or forward-paper validation, independent functional/domain and security/privacy/provenance reviews, and explicit owner approval.",
                "",
            ]
        )
    else:
        lines.extend(
            [
                "Run stopped before arm evaluation (control parity failed or evidence unavailable).",
                "",
                f"Failed gates: {', '.join(payload.get('failed_gates', [])) or 'none'}.",
                "",
            ]
        )
    return "\n".join(lines) + "\n"


def _fmt(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:,.4f}"
    return f"{value:,}" if isinstance(value, int) else str(value)


def _delta(arm: Mapping[str, Any], control: Mapping[str, Any]) -> float | None:
    a = arm.get("net_cagr_pct")
    c = control.get("net_cagr_pct")
    if isinstance(a, (int, float)) and isinstance(c, (int, float)):
        return float(a) - float(c)
    return None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-root",
        type=Path,
        default=Path.home() / "SwingTradingAIAssistantData",
        help="read-only retained data root (never written)",
    )
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--progress", action="store_true")
    args = parser.parse_args(argv)
    data_root = Path(args.data_root)
    for target in (args.output, args.report):
        if target is not None:
            try:
                if target.resolve().is_relative_to(data_root.resolve()):
                    parser.error("output/report must not be written inside data root")
            except OSError:
                pass
    try:
        payload = run_experiment(data_root, progress=args.progress)
    except Exception as exc:  # noqa: BLE001 - sanitized fail-closed CLI reporting
        message = sanitize_message(f"{type(exc).__name__}: {exc}", data_root)
        error_payload = {
            "schema": SCHEMA,
            "experiment_id": EXPERIMENT_ID,
            "generated_date": ARTIFACT_DATE,
            "status": "INSUFFICIENT_EVIDENCE",
            "outcome": "INSUFFICIENT_EVIDENCE",
            "error": message,
            "failed_gates": ["G0_CONTROL_PARITY"],
            "promotion": "none",
        }
        error_payload = _finalize_payload(error_payload)
        print(canonical_json(error_payload))
        return 2
    encoded = (
        json.dumps(
            payload, sort_keys=True, indent=2, allow_nan=False, ensure_ascii=True
        )
        + "\n"
    )
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(render_report(payload), encoding="utf-8")
    print(canonical_json(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
