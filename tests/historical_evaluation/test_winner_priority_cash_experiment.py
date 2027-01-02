"""Synthetic tests for the pre-registered WIN-CASH-01 winner-priority cash rule."""

from __future__ import annotations

import ast
import math
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from swing_trading_ai_assistant.historical_evaluation import (
    research_profiles as profiles,
)

profiles._ensure_repo_imports()

import delivery_costs  # noqa: E402
import precommitted  # noqa: E402
import winner_priority_cash_experiment as exp  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = (
    ROOT / "research" / "rotation_challenger" / "winner_priority_cash_experiment.py"
)
PHASES = ("0", "5", "10", "15")


def _days(count: int = 150) -> list[date]:
    start = date(2025, 1, 1)
    return [start + timedelta(days=i) for i in range(count)]


def _schedule(days: list[date]) -> dict[date, str]:
    return {day: PHASES[i % 4] for i, day in enumerate(days)}


def _bar(
    day: date,
    close: float,
    *,
    open_price: float | None = None,
) -> SimpleNamespace:
    open_value = close if open_price is None else open_price
    high_value = max(open_value, close if math.isfinite(close) else open_value)
    return SimpleNamespace(
        session=day,
        open=open_value,
        high=high_value,
        low=min(open_value, close if math.isfinite(close) else open_value),
        close=close,
        volume=1_000_000.0,
    )


def _series(
    days: list[date],
    closes: list[float],
    *,
    opens: list[float] | None = None,
) -> SimpleNamespace:
    bars = []
    for i, (day, close) in enumerate(zip(days, closes, strict=True)):
        open_value = opens[i] if opens is not None else close
        bars.append(_bar(day, close, open_price=open_value))
    return SimpleNamespace(
        bars=bars, date_to_idx={day: i for i, day in enumerate(days)}
    )


def _context(
    closes_by_symbol: Mapping[str, list[float]],
    *,
    opens_by_symbol: Mapping[str, list[float]] | None = None,
    days: list[date] | None = None,
    regimes: Mapping[date, Any] | None = None,
    panel_kind: str = "symmetric",
    uncertain: Mapping[date, Any] | None = None,
    actions: Any = None,
    locks: Any = None,
    blocked: Any = None,
    announced: Any = None,
    transfers: Any = None,
    security_ids: Mapping[str, str] | None = None,
) -> SimpleNamespace:
    length = len(next(iter(closes_by_symbol.values())))
    context_days = days or _days(length)
    series_map = {
        symbol: _series(
            context_days,
            closes,
            opens=None if opens_by_symbol is None else opens_by_symbol.get(symbol),
        )
        for symbol, closes in closes_by_symbol.items()
    }
    regime_map: Mapping[date, Any] = (
        dict.fromkeys(context_days, ("rally", 10, 10, 1.0))
        if regimes is None
        else regimes
    )
    sector_map = {symbol: f"SEC_{symbol}" for symbol in closes_by_symbol}
    security_map = (
        {symbol: f"INE{i + 1:09d}" for i, symbol in enumerate(closes_by_symbol)}
        if security_ids is None
        else security_ids
    )
    corrected_ctx = None
    if panel_kind == "corrected":
        corrected_ctx = {
            "inputs": (
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                uncertain or {},
                None,
            )
        }
    return SimpleNamespace(
        panel_kind=panel_kind,
        days=context_days,
        features=(series_map,),
        regimes=regime_map,
        indices={},
        sectors=sector_map,
        security_ids=security_map,
        actions=actions if actions is not None else {},
        locks=locks if locks is not None else {},
        blocked=blocked if blocked is not None else {},
        announced=announced if announced is not None else {},
        transfers=transfers if transfers is not None else {},
        corrected_ctx=corrected_ctx,
    )


def _apply(
    context: Any,
    base: Mapping[str, float],
    book: Mapping[str, Any],
    day: date,
    *,
    fills: list[tuple[Any, ...]] | None = None,
    schedule: Mapping[date, str] | None = None,
    tracker: exp.EpisodeTracker | None = None,
    stats: dict[str, Any] | None = None,
) -> tuple[dict[str, float], dict[str, Any], exp.EpisodeTracker]:
    days = list(context.days)
    index = {value: i for i, value in enumerate(days)}
    schedule_map = _schedule(days) if schedule is None else schedule
    rule_stats = stats if stats is not None else exp.new_rule_stats()
    episode_tracker = tracker or exp.EpisodeTracker(PHASES)
    result = exp.apply_winner_priority_cash(
        base,
        book,
        day,
        context,
        index,
        schedule_map,
        episode_tracker,
        fills if fills is not None else [],
        rule_stats,
    )
    return result, rule_stats, episode_tracker


def _filled_context() -> Any:
    closes = [90.0] * 100 + [120.0] * 50
    opens = list(closes)
    opens[100] = 100.0
    return _context(
        {"W": closes, "L": [90.0] * 150, "N": [50.0] * 150},
        opens_by_symbol={"W": opens, "L": [90.0] * 150, "N": [50.0] * 150},
    )


def _standard_fills(entry_day: date | None = None) -> list[tuple[Any, ...]]:
    day = entry_day or _days(150)[100]
    return [(day, "OPEN", "W", "BUY", 40, 100.0, 0.0, "0")]


def test_frozen_constants_and_rule_spec_match_preregistration() -> None:
    assert exp.SCHEMA == "winner-priority-cash-experiment@v1"
    assert exp.EXPERIMENT_ID == "WIN-CASH-01"
    assert exp.RULE_VERSION == "winner-priority-cash-rule@v1"
    assert exp.PRD_COMMIT == "4ca5876018186c0900718369b569528a1d206b4e"
    assert exp.BASELINE_REVISION == "0c95565e32635a94c388812380924bc30df1c6cf"
    assert exp.MAX_TARGET_WEIGHT == 0.10
    assert exp.MAX_TARGET_NAMES == 10
    assert exp.FORWARD_HORIZON == 20
    assert exp.SAMPLE_FLOOR == {
        "changed_review_days": 100,
        "changed_review_days_2015_2020": 30,
        "changed_review_days_2021_2026": 30,
        "distinct_changed_symbols": 20,
    }
    assert date(2015, 1, 1) == exp.WINDOW_START
    assert date(2026, 12, 14) == exp.WINDOW_END
    assert exp.EXPECTED_SESSIONS == 2961
    assert exp.COST_LEVELS == (25, 50)
    assert exp.CONTROL_PROFILE == "NOVOL25_RETAIN"
    assert exp.canonical_digest(exp.RULE_SPEC) == exp.RULE_SPEC_SHA256
    assert (
        exp.RULE_SPEC["applies_regimes"]
        == "all regimes; no regime gate or regime input read"
    )
    assert exp.RULE_SPEC["thresholds"] == {
        "u_strict_greater_than": 0.0,
        "epsilon": 0.0,
    }
    assert exp.CONTROL_HASHES["25"]["nav_sha256"] == (
        "1f23f68574c31c74bf017b873342175f70c8241fa6cc182b25d68b93ef67f7b4"
    )
    assert exp.CONTROL_HASHES["25"]["fills_sha256"] == (
        "9e63e2e70f5b96a33f325ae05f4901a8814dd3068b7e8b15fef5952d649a88a4"
    )
    assert exp.CONTROL_HASHES["50"]["nav_sha256"] == (
        "843d8751b389526036ab868bd0ee8264215e431d5f652bb696e036f7a0283434"
    )
    assert exp.CONTROL_HASHES["50"]["fills_sha256"] == (
        "1475a5a763917efe12b2ed1aaa67f16172d9c7daecbe9a350368cf4b0ef6c71b"
    )
    fingerprints = exp.source_fingerprints()
    assert set(fingerprints) == set(exp.SOURCE_FILES)
    assert all(len(digest) == 64 for digest in fingerprints.values())


def test_strict_u_positive_boundary_and_stable_bucket_order() -> None:
    days = _days(150)
    target = days[120]
    # u == 0 exactly: close equals anchor -> bucket 2.
    closes_zero = [90.0] * 100 + [100.0] * 50
    opens_zero = list(closes_zero)
    opens_zero[100] = 100.0
    context_zero = _context(
        {"W": closes_zero, "L": [90.0] * 150, "N": [50.0] * 150},
        opens_by_symbol={
            "W": opens_zero,
            "L": [100.0] * 100 + [90.0] * 50,
            "N": [50.0] * 150,
        },
    )
    base = {"N1": 0.10, "L": 0.10, "W": 0.10, "N2": 0.10}
    result, stats, _ = _apply(
        context_zero,
        base,
        {"W": 40, "L": 35},
        target,
        fills=[
            (days[100], "OPEN", "W", "BUY", 40, 100.0, 0.0, "0"),
            (days[100], "OPEN", "L", "BUY", 35, 100.0, 0.0, "0"),
        ],
    )
    assert result == base
    assert list(result) == ["L", "W", "N1", "N2"]
    assert stats["unprofitable_symbol_days"] == 2
    assert stats["bucket1_symbol_days"] == 0
    assert stats["bucket2_symbol_days"] == 2
    assert stats["bucket3_symbol_days"] == 2
    assert stats["order_changed_reviews"] == 1
    assert stats["reorder_violations"] == []

    # Strictly positive u on a non-first held target moves bucket 1 to front
    # while preserving original order inside every bucket.
    context = _filled_context()
    base_mixed = {
        "N1": 0.10,
        "L1": 0.10,
        "W": 0.10,
        "L2": 0.10,
        "N2": 0.10,
    }
    result_positive, stats_positive, _ = _apply(
        context,
        base_mixed,
        {"W": 40, "L1": 35, "L2": 30},
        target,
        fills=[
            (days[100], "OPEN", "W", "BUY", 40, 100.0, 0.0, "0"),
            (days[100], "OPEN", "L1", "BUY", 35, 100.0, 0.0, "0"),
            (days[100], "OPEN", "L2", "BUY", 30, 100.0, 0.0, "0"),
        ],
    )
    assert list(result_positive) == ["W", "L1", "L2", "N1", "N2"]
    assert result_positive == base_mixed
    assert stats_positive["order_changed_reviews"] == 1
    assert stats_positive["bucket1_symbol_days"] == 1
    assert stats_positive["bucket2_symbol_days"] == 2
    assert stats_positive["bucket3_symbol_days"] == 2
    # base mapping is never mutated.
    assert list(base_mixed) == ["N1", "L1", "W", "L2", "N2"]


def test_anchor_uses_entry_adjusted_open_and_first_buy_fill() -> None:
    days = _days(150)
    target = days[120]
    # Entry adjusted open 80.0, close at entry 100.0, current close 100.0:
    # u = 100/80 - 1 = +0.25 > 0 -> bucket 1. If close were used as anchor
    # (100), u would be 0 and bucket 2.
    closes = [90.0] * 100 + [100.0] * 50
    opens = list(closes)
    opens[100] = 80.0
    context = _context(
        {"W": closes, "L": [90.0] * 150, "N": [50.0] * 150},
        opens_by_symbol={"W": opens, "L": [90.0] * 150, "N": [50.0] * 150},
    )
    base = {"N": 0.10, "L": 0.10, "W": 0.10}
    fills = [(days[100], "OPEN", "W", "BUY", 10, 100.0, 0.0, "0")]
    result, stats, tracker = _apply(
        context,
        base,
        {"W": 10, "L": 20},
        target,
        fills=fills,
    )
    assert list(result) == ["W", "L", "N"]
    assert stats["bucket1_symbol_days"] == 1
    state = tracker.state_for("0", "W")
    assert state is not None
    assert state["anchor"] == 80.0
    assert state["entry_day"] == days[100]
    # A second BUY does not reset entry_day or anchor.
    fills.append((days[110], "OPEN", "W", "BUY", 5, 95.0, 0.0, "0"))
    result_add, stats_add, _ = _apply(
        context,
        base,
        {"W": 15, "L": 20},
        target,
        fills=fills,
        tracker=tracker,
        stats=stats,
    )
    assert list(result_add) == ["W", "L", "N"]
    assert stats_add["bucket1_symbol_days"] == 2
    state_after = tracker.state_for("0", "W")
    assert state_after is not None
    assert state_after["entry_day"] == days[100]
    assert state_after["anchor"] == 80.0


def test_episode_resets_on_zero_position_flat_book_and_transfers() -> None:
    days = _days(150)
    target = days[120]
    closes = [90.0] * 100 + [120.0] * 50
    opens = list(closes)
    opens[100] = 100.0
    opens[125] = 100.0
    context = _context(
        {"W": closes, "L": [90.0] * 150, "N": [50.0] * 150},
        opens_by_symbol={"W": opens, "L": [90.0] * 150, "N": [50.0] * 150},
        transfers={days[115]: {"OLD": "W"}},
    )
    base = {"N": 0.10, "L": 0.10, "W": 0.10}
    fills = [(days[100], "OPEN", "W", "BUY", 40, 100.0, 0.0, "0")]
    tracker = exp.EpisodeTracker(PHASES)
    stats = exp.new_rule_stats()
    # Transfer day 115 resets all episode state for W (both sides of map).
    result, stats, tracker = _apply(
        context,
        base,
        {"W": 40, "L": 20},
        target,
        fills=fills,
        tracker=tracker,
        stats=stats,
    )
    assert list(result) == ["L", "W", "N"]
    assert stats["anchor_unavailable_symbol_days"] == 2
    assert stats["bucket1_symbol_days"] == 0
    state = tracker.state_for("0", "W")
    assert state is not None
    assert state["status"] == "transfer_blocked"
    assert tracker.processed_transfer_days["0"] == 1
    # Flat-book review on the sleeve (day index 124 -> phase 0) clears the block.
    flat_result, stats, tracker = _apply(
        context,
        base,
        {},
        days[124],
        fills=fills,
        tracker=tracker,
        stats=stats,
    )
    assert list(flat_result) == ["N", "L", "W"]
    cleared = tracker.state_for("0", "W")
    assert cleared is not None
    assert cleared["status"] is None
    # Fresh post-transfer BUY starts a new valid episode anchored at day 125 open.
    fills.append((days[125], "OPEN", "W", "BUY", 40, 100.0, 0.0, "0"))
    fresh_result, stats, tracker = _apply(
        context,
        base,
        {"W": 40, "L": 20},
        days[128],
        fills=fills,
        tracker=tracker,
        stats=stats,
    )
    assert list(fresh_result) == ["W", "L", "N"]
    fresh = tracker.state_for("0", "W")
    assert fresh is not None
    assert fresh["status"] == "valid"
    assert fresh["entry_day"] == days[125]
    assert fresh["anchor"] == 100.0
    # SELL to zero clears state; next BUY starts a fresh episode.
    sells = [(days[129], "OPEN", "W", "SELL", 40, 120.0, 0.0, "0")]
    fills.extend(sells)
    _apply(
        context,
        base,
        {"L": 20},
        days[132],
        fills=fills,
        tracker=tracker,
        stats=stats,
    )
    after_sell = tracker.state_for("0", "W")
    assert after_sell is not None
    assert after_sell["status"] is None


def test_mandatory_event_symbols_go_to_bucket2_and_malformed_fail_day() -> None:
    days = _days(150)
    target = days[120]
    context_base = _filled_context()
    base = {"N": 0.10, "L": 0.10, "W": 0.10}
    fills = [
        (days[100], "OPEN", "W", "BUY", 40, 100.0, 0.0, "0"),
        (days[100], "OPEN", "L", "BUY", 35, 100.0, 0.0, "0"),
    ]
    for kwargs in (
        {"actions": {target: {"W"}}},
        {"actions": {target: {"W": 0.5}}},
        {"locks": {target: {"W"}}},
        {"blocked": {target: {"W"}}},
        {"announced": {target: {"W"}}},
        {"transfers": {target: {"OLD": "W"}}},
        {"transfers": {target: {"W": "NEW"}}},
    ):
        context = _filled_context()
        for key, value in kwargs.items():
            setattr(context, key, value)
        result, stats, _ = _apply(
            context, base, {"W": 40, "L": 35}, target, fills=fills
        )
        assert result == base
        # W becomes bucket 2; L (missing tracking) is bucket 2; N is bucket 3.
        assert list(result) == ["L", "W", "N"]
        assert stats["event_symbol_days"] == 1
        assert stats["anchor_unavailable_symbol_days"] == 0
        assert stats["unprofitable_symbol_days"] == 1
        assert stats["bucket1_symbol_days"] == 0
        assert stats["order_changed_reviews"] == 1
        assert stats["reorder_violations"] == []
    # Malformed event containers fail the whole day closed to control order.
    for kwargs in (
        {"actions": ["malformed"]},
        {"actions": {target: [123]}},
        {"locks": {target: {"W": object()}}},
        {"transfers": {target: {"OLD": 123}}},
    ):
        context = _filled_context()
        for key, value in kwargs.items():
            setattr(context, key, value)
        result, stats, _ = _apply(
            context,
            {"N": 0.10, "W": 0.10, "L": 0.10},
            {"W": 40, "L": 35},
            target,
            fills=fills,
        )
        assert result == {"N": 0.10, "W": 0.10, "L": 0.10}
        assert list(result) == ["N", "W", "L"]
        assert stats["skipped_event_malformed"] == 1
        assert stats["order_changed_reviews"] == 0
    # Event skip applies per symbol: another held profitable target still leads.
    two = _filled_context()
    two.features[0]["L"].bars = [
        _bar(day, 120.0, open_price=100.0 if i == 100 else 120.0)
        for i, day in enumerate(days)
    ]
    two_opens = [100.0 if i == 100 else 120.0 for i in range(150)]
    for i, bar in enumerate(two.features[0]["L"].bars):
        bar.open = two_opens[i]
    two.actions = {target: {"W"}}
    result_two, stats_two, _ = _apply(
        two,
        {"N": 0.10, "L": 0.10, "W": 0.10},
        {"W": 40, "L": 35},
        target,
        fills=fills,
    )
    assert list(result_two) == ["L", "W", "N"]
    assert stats_two["event_symbol_days"] == 1
    assert stats_two["bucket1_symbol_days"] == 1
    context_base.actions = {}
    assert base == {"N": 0.10, "L": 0.10, "W": 0.10}


def test_missing_or_uncertain_history_falls_to_bucket2_without_raising() -> None:
    days = _days(150)
    target = days[120]
    base = {"N": 0.10, "W": 0.10}
    fills = _standard_fills()
    # Missing series.
    context = _filled_context()
    del context.features[0]["W"]
    result, stats, _ = _apply(context, base, {"W": 40}, target, fills=fills)
    assert result == base
    assert stats["anchor_unavailable_symbol_days"] == 1
    # Non-positive close mid-episode.
    context = _filled_context()
    context.features[0]["W"].bars[110].close = 0.0
    result, stats, _ = _apply(context, base, {"W": 40}, target, fills=fills)
    assert result == base
    assert stats["history_unavailable_symbol_days"] == 1
    # Misaligned session date mid-episode.
    context = _filled_context()
    context.features[0]["W"].bars[110].session = days[109]
    result, stats, _ = _apply(context, base, {"W": 40}, target, fills=fills)
    assert result == base
    assert stats["history_unavailable_symbol_days"] == 1
    # Unresolved uncertainty day in span (corrected context).
    context = _context(
        {
            "W": [90.0] * 100 + [120.0] * 50,
            "N": [50.0] * 150,
        },
        opens_by_symbol={
            "W": [90.0] * 100 + [120.0] * 50,
            "N": [50.0] * 150,
        },
        panel_kind="corrected",
        uncertain={days[110]: {"W"}},
    )
    context.features[0]["W"].bars[100].open = 100.0
    result, stats, _ = _apply(context, base, {"W": 40}, target, fills=fills)
    assert result == base
    assert stats["history_unavailable_symbol_days"] == 1
    # Missing entry bar (anchor unavailable).
    context = _filled_context()
    context.features[0]["W"].date_to_idx.pop(days[100])
    result, stats, _ = _apply(context, base, {"W": 40}, target, fills=fills)
    assert result == base
    assert stats["anchor_unavailable_symbol_days"] == 1
    # Malformed uncertainty mapping fails the whole day closed to control order.
    context = _context(
        {"W": [90.0] * 100 + [120.0] * 50, "N": [50.0] * 150},
        panel_kind="corrected",
        uncertain={days[110]: 123},
    )
    context.features[0]["W"].bars[100].open = 100.0
    malformed_base = {"N": 0.10, "W": 0.10}
    result, stats, _ = _apply(context, malformed_base, {"W": 40}, target, fills=fills)
    assert list(result) == ["N", "W"]
    assert stats["skipped_malformed_context"] == 1
    # Missing schedule day returns control order without error.
    context = _filled_context()
    result, stats, _ = _apply(
        context,
        malformed_base,
        {"W": 40},
        target,
        fills=fills,
        schedule={},
    )
    assert result == malformed_base
    assert list(result) == ["N", "W"]
    assert stats["skipped_unknown_day"] == 1


def test_exact_target_set_weight_invariants_and_validator() -> None:
    days = _days(150)
    target = days[120]
    context = _filled_context()
    base = {"N": 0.10, "L": 0.10, "W": 0.05, "N2": 0.05}
    result, stats, _ = _apply(
        context,
        base,
        {"W": 40, "L": 35},
        target,
        fills=[
            (days[100], "OPEN", "W", "BUY", 40, 100.0, 0.0, "0"),
            (days[100], "OPEN", "L", "BUY", 35, 100.0, 0.0, "0"),
        ],
    )
    assert set(result) == set(base)
    assert len(result) == len(base)
    for symbol, weight in base.items():
        assert result[symbol] == weight
    assert math.fsum(result.values()) == math.fsum(base.values())
    assert list(result) == ["W", "L", "N", "N2"]
    assert stats["reorder_invariant_checks"] == 1
    assert stats["set_equality_checks"] == 1
    assert stats["weight_equality_checks"] == 1
    assert stats["weight_sum_checks"] == 1
    assert stats["reorder_violations"] == []
    assert stats["set_violations"] == []
    assert stats["weight_violations"] == []
    assert stats["weight_sum_violations"] == []

    bad_stats = exp.new_rule_stats()
    exp.validate_reorder_result(
        {"B": 0.10},
        {"A": 0.10, "C": 0.10},
        target,
        bad_stats,
        expected_order=["A", "C"],
    )
    assert bad_stats["set_violations"]
    bad_weight = exp.new_rule_stats()
    exp.validate_reorder_result(
        {"B": 0.10, "K": 0.10},
        {"K": 0.10, "B": 0.15},
        target,
        bad_weight,
        expected_order=["K", "B"],
    )
    assert bad_weight["weight_violations"]
    assert bad_weight["weight_sum_violations"]
    bad_order = exp.new_rule_stats()
    exp.validate_reorder_result(
        {"B": 0.10, "K": 0.10},
        {"B": 0.10, "K": 0.10},
        target,
        bad_order,
        expected_order=["K", "B"],
    )
    assert bad_order["reorder_violations"]
    # Invalid control target is a hard error, never silently repaired.
    with pytest.raises(ValueError):
        _apply(context, {"B": 0.0}, {}, target)
    with pytest.raises(ValueError):
        _apply(context, {"B": float("nan")}, {}, target)


def test_review_wrapper_preserves_counts_record_and_stats() -> None:
    days = _days(150)
    target = days[120]
    context = _filled_context()
    index = {day: i for i, day in enumerate(days)}
    schedule = _schedule(days)
    calls: list[date] = []

    def base_review(
        day: date, book: dict[str, int], weights: dict[str, float]
    ) -> dict[str, float]:
        calls.append(day)
        return {"N": 0.10, "L": 0.10, "W": 0.10}

    base_review.counts = {"reviews": 7}  # type: ignore[attr-defined]
    base_review.record = {"reviews": 7}  # type: ignore[attr-defined]
    stats = exp.new_rule_stats()
    tracker = exp.EpisodeTracker(PHASES)
    fills = _standard_fills()
    wrapped = exp.build_rule_review(
        base_review, context, index, schedule, fills, tracker, stats
    )
    result = wrapped(target, {"W": 40, "L": 35}, {"N": 0.10})
    assert list(result) == ["W", "L", "N"]
    assert result == {"N": 0.10, "L": 0.10, "W": 0.10}
    assert calls == [target]
    assert wrapped.counts == {"reviews": 7}
    assert wrapped.record == {"reviews": 7}
    assert wrapped.transform_stats is stats
    assert stats["reviews"] == 1
    assert stats["reorder_invariant_checks"] == 1
    assert stats["order_changed_reviews"] == 1


def test_planner_no_leverage_cash_clipping_and_ample_cash_equivalence() -> None:
    probe = exp._synthetic_cash_clip_probe()
    assert probe["passed"] is True
    for key, value in probe.items():
        if key != "passed":
            assert value is True, key
    symbols = list("ABCDEFGHIJ")
    fills: list[tuple[Any, ...]] = []
    execution = delivery_costs.DeliveryExecution(
        fills, {s: f"INE9{s}000000" for s in symbols}, extra_bps=0
    )
    plan_fn = execution.planner(precommitted.plan)
    control_weights = dict.fromkeys(symbols, 0.10)
    # Bucket 1 J first, then others in control order.
    reordered = {"J": 0.10, **{s: 0.10 for s in symbols if s != "J"}}
    assert list(reordered) != list(control_weights)
    assert set(reordered) == set(control_weights)
    assert sum(reordered.values()) == pytest.approx(sum(control_weights.values()))
    closes = dict.fromkeys(symbols, 100.0)

    def reserves(weights: Mapping[str, float], cash: float) -> dict[str, Any]:
        requested: dict[str, tuple[int, float]] = {}
        sells, buys = plan_fn(
            {},
            cash,
            dict(weights),
            closes,
            100_000.0,
            0.0,
            reserve_by_rank=True,
            whole_shares=True,
            requested=requested,
        )
        assert sells == {}
        for symbol, (qty, _limit) in buys.items():
            assert isinstance(qty, int) and 0 < qty <= requested[symbol][0]
        total_cost = sum(
            delivery_costs.buy_total(
                delivery_costs.D(str(limit)), int(qty), stress=delivery_costs.ZERO
            )
            for qty, limit in buys.values()
        )
        assert float(total_cost) <= cash + 1e-6
        return {
            "reserved": {s: int(q) for s, (q, _) in buys.items()},
            "order": list(buys),
            "buys": buys,
        }

    scarce_control = reserves(control_weights, 15_000.0)
    scarce_reordered = reserves(reordered, 15_000.0)
    assert scarce_control["reserved"] != scarce_reordered["reserved"]
    assert scarce_reordered["order"][0] == "J"
    assert scarce_control["order"][0] == "A"
    first_control = scarce_control["reserved"].get("A", 0)
    first_reordered = scarce_reordered["reserved"].get("J", 0)
    assert first_control > 0 and first_reordered > 0
    # Ample cash: per-symbol quantities identical, only reservation order differs.
    ample_control = reserves(control_weights, 200_000.0)
    ample_reordered = reserves(reordered, 200_000.0)
    assert ample_control["reserved"] == ample_reordered["reserved"]
    assert ample_control["order"] == [
        s for s in control_weights if s in ample_control["buys"]
    ]
    assert ample_reordered["order"] == [
        s for s in reordered if s in ample_reordered["buys"]
    ]


def test_multi_sleeve_fills_no_starvation_and_chronological_transfers() -> None:
    days = _days(150)
    index = {day: i for i, day in enumerate(days)}
    closes = [90.0] * 100 + [120.0] * 50
    opens = [90.0] * 100 + [120.0] * 50
    opens[100] = 100.0
    context = _context(
        {
            "A": closes,
            "B": closes,
            "C": closes,
            "D": closes,
            "N": [50.0] * 150,
        },
        opens_by_symbol={
            "A": opens,
            "B": opens,
            "C": opens,
            "D": opens,
            "N": [50.0] * 150,
        },
    )
    # Prior sleeve's leftover future fill precedes later sleeve's earlier fill.
    probe_fills = [
        (days[0], "OPEN", "A", "BUY", 100, 90.0, 0.0, "0"),
        (days[9], "OPEN", "A", "SELL", 100, 90.0, 0.0, "0"),
        (days[1], "OPEN", "C", "BUY", 100, 90.0, 0.0, "10"),
    ]
    probe = exp.EpisodeTracker(PHASES)
    probe.consume_until(probe_fills, days[2], context, index, sleeve="10")
    state_day2 = probe.state_for("10", "C")
    assert state_day2 is not None
    assert state_day2["status"] == "valid"
    assert state_day2["entry_day"] == days[1]
    probe.consume_until(probe_fills, days[8], context, index, sleeve="10")
    assert probe.processed_fills["10"] == 1
    fills = [
        (days[100], "OPEN", "A", "BUY", 100, 100.0, 0.0, "0"),
        (days[140], "OPEN", "A", "SELL", 100, 120.0, 0.0, "0"),
        (days[100], "OPEN", "B", "BUY", 100, 100.0, 0.0, "5"),
        (days[141], "OPEN", "B", "SELL", 100, 120.0, 0.0, "5"),
        (days[100], "OPEN", "C", "BUY", 100, 100.0, 0.0, "10"),
        (days[142], "OPEN", "C", "SELL", 100, 120.0, 0.0, "10"),
        (days[100], "OPEN", "D", "BUY", 100, 100.0, 0.0, "15"),
        (days[143], "OPEN", "D", "SELL", 100, 120.0, 0.0, "15"),
    ]
    tracker = exp.EpisodeTracker(PHASES)
    for sleeve, symbol in zip(PHASES, "ABCD", strict=True):
        assert (
            tracker.consume_until(fills, days[120], context, index, sleeve=sleeve)
            is False
        )
        state = tracker.state_for(sleeve, symbol)
        assert state is not None
        assert state["status"] == "valid"
        assert state["entry_day"] == days[100]
        assert state["anchor"] == 100.0
    assert dict(tracker.processed_fills) == {"0": 1, "5": 1, "10": 1, "15": 1}
    # Transfer day between review dates blocks episode until flat-book reset.
    schedule = _schedule(days)
    target_day = days[122]
    transfer_day = days[121]
    assert schedule[transfer_day] == "5"
    assert schedule[target_day] == "10"
    transfer_closes = [90.0] * 100 + [120.0] * 50
    transfer_opens = [90.0] * 100 + [120.0] * 50
    transfer_opens[100] = 100.0
    transfer_opens[122] = 100.0
    transfer_opens[130] = 100.0
    transfer_context = _context(
        {"A": transfer_closes, "NEW": transfer_closes, "N": [50.0] * 150},
        opens_by_symbol={
            "A": transfer_opens,
            "NEW": transfer_opens,
            "N": [50.0] * 150,
        },
        transfers={transfer_day: {"A": "NEW"}},
    )
    transfer_fills = [
        (days[100], "OPEN", "A", "BUY", 100, 100.0, 0.0, "10"),
        (days[122], "OPEN", "NEW", "BUY", 50, 100.0, 0.0, "10"),
    ]
    transfer_tracker = exp.EpisodeTracker(PHASES)
    transfer_stats = exp.new_rule_stats()
    result = exp.apply_winner_priority_cash(
        {"N": 0.10, "NEW": 0.10},
        {"NEW": 50},
        target_day,
        transfer_context,
        index,
        schedule,
        transfer_tracker,
        transfer_fills,
        transfer_stats,
    )
    assert list(result) == ["NEW", "N"]
    assert transfer_stats["anchor_unavailable_symbol_days"] == 1
    assert transfer_stats["bucket1_symbol_days"] == 0
    state_after = transfer_tracker.state_for("10", "NEW")
    assert state_after is not None
    assert state_after["status"] == "transfer_blocked"
    assert transfer_tracker.processed_transfer_days["10"] == 1
    # Malformed transfer evidence fails whole day closed and preserves prior resets.
    bad_context = _context(
        {"A": transfer_closes, "B": transfer_closes, "N": [50.0] * 150},
        opens_by_symbol={
            "A": transfer_opens,
            "B": transfer_opens,
            "N": [50.0] * 150,
        },
        transfers={days[110]: {"A": "B"}, days[121]: {"OLD": 123}},
    )
    bad_tracker = exp.EpisodeTracker(PHASES)
    bad_stats = exp.new_rule_stats()
    bad_result = exp.apply_winner_priority_cash(
        {"N": 0.10, "B": 0.10},
        {"B": 50},
        target_day,
        bad_context,
        index,
        schedule,
        bad_tracker,
        [(days[100], "OPEN", "A", "BUY", 100, 100.0, 0.0, "10")],
        bad_stats,
    )
    assert bad_result == {"N": 0.10, "B": 0.10}
    assert list(bad_result) == ["N", "B"]
    assert bad_stats["skipped_event_malformed"] == 1
    valid_state = bad_tracker.state_for("10", "B")
    assert valid_state is not None
    assert valid_state["status"] == "transfer_blocked"
    assert bad_tracker.processed_transfer_days["10"] == 1


def test_causality_prefix_future_fill_and_determinism_probe() -> None:
    probe = exp._synthetic_causal_probe()
    assert exp._causal_probe_ok(probe) is True
    assert probe["decision"] == {
        "W1": 0.10,
        "L1": 0.10,
        "N1": 0.10,
        "N2": 0.10,
    }
    assert probe["decision_order"] == ["W1", "L1", "N1", "N2"]
    assert probe["prefix_invariance"] is True
    assert probe["future_perturbation_invariance"] is True
    assert probe["future_fill_invariance"] is True
    assert probe["deterministic_repeat"] is True
    assert probe["malformed_event_control_order"] is True
    assert probe["missing_history_bucket2_safe"] is True


def test_review_change_accounting_sample_floor_definition() -> None:
    days = _days(10)
    context = SimpleNamespace(days=days)
    sleeve = "0"

    def event(
        day: date,
        shortlist: tuple[str, ...],
        requested: Mapping[str, int],
        reserved: Mapping[str, int],
    ) -> dict[str, Any]:
        return {
            "review": day,
            "sleeve": sleeve,
            "shortlist": shortlist,
            "requested": dict(requested),
            "reserved": dict(reserved),
        }

    # Day 0: order changed but cash sufficient -> same reservations: not counted.
    c_events = [
        event(days[0], ("A", "B"), {"A": 10, "B": 5}, {"A": 10, "B": 5}),
        event(days[1], ("A", "B"), {"A": 10, "B": 5}, {"A": 10, "B": 0}),
        event(days[2], ("A", "B"), {"A": 10}, {"A": 10}),
    ]
    a_events = [
        event(days[0], ("B", "A"), {"A": 10, "B": 5}, {"A": 10, "B": 5}),
        event(days[1], ("B", "A"), {"A": 10, "B": 5}, {"A": 0, "B": 5}),
        event(days[2], ("B", "A"), {"A": 10}, {"A": 10}),
    ]
    c_fills = [
        (days[1], "OPEN", "A", "BUY", 10, 100.0, 1.0, "0"),
        (days[3], "OPEN", "A", "BUY", 10, 100.0, 1.0, "0"),
    ]
    a_fills = [
        (days[1], "OPEN", "A", "BUY", 10, 100.0, 1.0, "0"),
        (days[3], "OPEN", "A", "BUY", 7, 100.0, 1.0, "0"),
    ]
    control = SimpleNamespace(selection_events=c_events, fills=c_fills)
    arm = SimpleNamespace(selection_events=a_events, fills=a_fills)
    result = exp.review_change_accounting(control, arm, context)
    assert result["alignment_ok"] is True
    assert result["reservation_integrity_ok"] is True
    assert result["review_count"] == 3
    assert result["order_changed_review_days"] == 3
    assert result["changed_cash_clipped_review_days"] == 1
    assert result["changed_fill_review_days"] == 1
    # Day 1 reservation change + day 2 fill change (order changed on day 2).
    assert result["changed_review_days"] == 2
    assert result["changed_review_days_2015_2020"] == 0
    assert result["changed_review_days_2021_2026"] == 2
    assert set(result["changed_review_days_by_year"]) == {"2025"}
    # Day 1 symbols A/B and day 2 symbol A.
    assert result["distinct_changed_symbols"] == 2
    # No-order-change day with differing fills is not counted.
    c_events_same = [event(days[0], ("A", "B"), {"A": 10}, {"A": 10})]
    a_events_same = [event(days[0], ("A", "B"), {"A": 10}, {"A": 7})]
    same = exp.review_change_accounting(
        SimpleNamespace(selection_events=c_events_same, fills=[]),
        SimpleNamespace(selection_events=a_events_same, fills=[]),
        context,
    )
    assert same["order_changed_review_days"] == 0
    assert same["changed_review_days"] == 0
    assert same["reservation_integrity_ok"] is True
    bad_integrity = exp.review_change_accounting(
        SimpleNamespace(
            selection_events=[event(days[0], ("A", "B"), {"A": 10}, {"A": 10})],
            fills=[],
        ),
        SimpleNamespace(
            selection_events=[event(days[0], ("A", "B"), {"A": 10}, {"A": 11})],
            fills=[],
        ),
        context,
    )
    assert bad_integrity["reservation_integrity_ok"] is False
    # Alignment mismatch fails closed.
    bad = exp.review_change_accounting(
        SimpleNamespace(selection_events=c_events[:2], fills=[]),
        SimpleNamespace(selection_events=a_events, fills=[]),
        context,
    )
    assert bad["alignment_ok"] is False


def test_filled_vs_clipped_outcomes_formula_and_forward_attribution() -> None:
    days = _days(140)
    target = days[100]
    closes = [100.0] * 140
    opens = [100.0] * 140
    context = _context(
        {
            "W": closes,
            "L": closes,
            "N": closes,
        },
        opens_by_symbol={"W": opens, "L": opens, "N": opens},
    )
    # Forward 20-session return from day 101 open to day 120 close.
    context.features[0]["W"].bars[101].open = 100.0
    context.features[0]["W"].bars[120].close = 110.0
    context.features[0]["L"].bars[101].open = 100.0
    context.features[0]["L"].bars[120].close = 95.0
    context.features[0]["N"].bars[101].open = 100.0
    context.features[0]["N"].bars[120].close = 105.0
    c_events = [
        {
            "review": target,
            "sleeve": "0",
            "shortlist": ("N", "L", "W"),
            "requested": {"N": 10, "L": 10, "W": 10},
            "reserved": {"N": 5, "L": 5, "W": 0},
        }
    ]
    a_events = [
        {
            "review": target,
            "sleeve": "0",
            "shortlist": ("W", "L", "N"),
            "requested": {"N": 10, "L": 10, "W": 10},
            "reserved": {"W": 10, "L": 5, "N": 0},
        }
    ]
    stats = exp.new_rule_stats()
    stats["events"] = [
        {
            "day": target,
            "sleeve": "0",
            "base_order": ["N", "L", "W"],
            "result_order": ["W", "L", "N"],
            "buckets": {"W": 1, "L": 2, "N": 3},
        }
    ]
    control = SimpleNamespace(selection_events=c_events, fills=[])
    arm = SimpleNamespace(selection_events=a_events, fills=[])
    outcome = exp.filled_vs_clipped_outcomes(control, arm, stats, context)
    assert outcome["status"] == "DIAGNOSTIC_ONLY"
    assert outcome["changed_cash_clipped_review_days"] == 1
    assert outcome["bucket_event_missing"] == 0
    assert outcome["symbol_rows"] == 3
    assert outcome["status_transitions"] == {
        "PARTIAL->NONE": 1,
        "NONE->FULL": 1,
        "PARTIAL->PARTIAL": 1,
    }
    by_bucket = outcome["by_bucket"]
    assert by_bucket["1"]["symbol_days"] == 1
    assert by_bucket["1"]["incremental_reserved_shares"] == 10
    assert by_bucket["1"]["incremental_reserved_notional_inr"] == pytest.approx(1000.0)
    assert by_bucket["2"]["incremental_reserved_shares"] == 0
    assert by_bucket["3"]["incremental_reserved_shares"] == -5
    assert by_bucket["3"]["incremental_reserved_notional_inr"] == pytest.approx(-500.0)
    forward = outcome["forward_20_session_outcomes"]["overall"]
    assert forward["rows_total"] == 2
    assert forward["rows_valid_return"] == 2
    assert forward["mean_increased_reserved_pct"] == pytest.approx(10.0)
    assert forward["mean_decreased_reserved_pct"] == pytest.approx(5.0)
    assert forward["mean_increased_minus_decreased_pp"] == pytest.approx(5.0)
    # Missing span is skipped, never imputed.
    short_context = SimpleNamespace(
        panel_kind="symmetric",
        days=days[:110],
        features=context.features,
        corrected_ctx=None,
    )
    short_outcome = exp.filled_vs_clipped_outcomes(control, arm, stats, short_context)
    short_forward = short_outcome["forward_20_session_outcomes"]["overall"]
    assert short_forward["rows_valid_return"] == 0
    assert short_forward["rows_skipped_return"] == 2
    # Missing bucket event is reported as diagnostic, not fabricated.
    missing_stats = exp.new_rule_stats()
    missing_outcome = exp.filled_vs_clipped_outcomes(
        control, arm, missing_stats, context
    )
    assert missing_outcome["bucket_event_missing"] == 1
    assert missing_outcome["symbol_rows"] == 0


def test_exposure_matched_diagnostic_formula() -> None:
    days = _days(3)
    control_curve = [100.0, 110.0, 99.0, 99.0]
    diag = exp.exposure_matched_diagnostic(
        control_curve,
        days,
        control_mean_exposure_pct=50.0,
        arm_mean_exposure_pct=60.0,
        control_cagr_pct=10.0,
        arm_cagr_pct=12.0,
    )
    assert diag["status"] == "DIAGNOSTIC_ONLY"
    assert diag["exposure_scale_k"] == pytest.approx(1.2)
    scaled = [100.0]
    for i in range(len(days)):
        scaled.append(
            scaled[-1] * (1.0 + 1.2 * (control_curve[i + 1] / control_curve[i] - 1.0))
        )
    assert diag["scaled_control_cagr_pct"] == pytest.approx(
        exp.allocation.cagr_pct(scaled, days)
    )
    assert diag["scaled_control_max_drawdown_pct"] == pytest.approx(
        exp.allocation.max_drawdown_pct(scaled)
    )
    assert diag["arm_minus_scaled_cagr_pp"] == pytest.approx(
        12.0 - diag["scaled_control_cagr_pct"]
    )
    assert diag["arm_minus_control_cagr_pp"] == pytest.approx(2.0)
    bad = exp.exposure_matched_diagnostic(
        control_curve,
        days,
        control_mean_exposure_pct=0.0,
        arm_mean_exposure_pct=50.0,
        control_cagr_pct=1.0,
        arm_cagr_pct=1.0,
    )
    assert bad["status"] == "UNAVAILABLE"


def _passing_metrics(cost_bps: int, *, arm: bool) -> dict[str, Any]:
    base = {
        "cost_bps": cost_bps,
        "net_cagr_pct": 16.1770 if not arm else 18.5,
        "win_rate_pct": 46.7410 if not arm else 47.8,
        "max_drawdown_pct": 20.0,
        "expectancy_per_trade_inr": 1000.0,
        "worst_day_return_pct": -5.0,
        "cvar_95_daily_pct": -2.0,
        "largest_losing_trade_inr": -100_000.0,
        "fees_inr": 1000.0 if not arm else 1000.0,
        "turnover_inr": 10_000.0 if not arm else 10_000.0,
        "reconciliation": {
            "monthly_matches_ending_equity": True,
            "annual_matches_ending_equity": True,
        },
        "splits": {
            "2015_2020": {"net_cagr_pct": 8.0 if not arm else 9.0},
            "2021_2026": {"net_cagr_pct": 20.0 if not arm else 21.0},
            "ex_2021": {"net_cagr_pct": 10.0 if not arm else 11.0},
        },
    }
    return base


def _gate_inputs() -> dict[str, Any]:
    costs = ("25", "50")
    control = {cost: _passing_metrics(int(cost), arm=False) for cost in costs}
    arm = {cost: _passing_metrics(int(cost), arm=True) for cost in costs}
    splits = {}
    for cost in costs:
        splits[cost] = {
            name: {
                "control_net_cagr_pct": control[cost]["splits"][name]["net_cagr_pct"],
                "arm_net_cagr_pct": arm[cost]["splits"][name]["net_cagr_pct"],
                "net_cagr_delta_pp": arm[cost]["splits"][name]["net_cagr_pct"]
                - control[cost]["splits"][name]["net_cagr_pct"],
            }
            for name in ("2015_2020", "2021_2026", "ex_2021")
        }
    activity = {
        cost: {
            "changed_review_days": 150,
            "changed_review_days_2015_2020": 60,
            "changed_review_days_2021_2026": 90,
            "distinct_changed_symbols": 30,
        }
        for cost in costs
    }
    invariants = {cost: {"passed": True} for cost in costs}
    return {
        "parity_ok": True,
        "causality_ok": True,
        "invariants_by_cost": invariants,
        "activity_by_cost": activity,
        "control_by_cost": control,
        "arm_by_cost": arm,
        "split_deltas_by_cost": splits,
    }


def test_gates_boundary_and_outcome_mapping() -> None:
    result = exp.evaluate_gates(**_gate_inputs())
    assert result["outcome"] == "BEATS_CANDIDATE"
    assert result["failed_gates"] == []
    assert all(result["gate_booleans"].values())
    assert result["details"]["materiality"] == {
        "cagr_material_both_costs": True,
        "win_material_both_costs": True,
    }

    # Sample floor unmet -> INSUFFICIENT_EVIDENCE.
    inputs = _gate_inputs()
    inputs["activity_by_cost"]["25"]["changed_review_days"] = 99
    result = exp.evaluate_gates(**inputs)
    assert result["outcome"] == "INSUFFICIENT_EVIDENCE"
    assert "G1_SAMPLE_FLOOR" in result["failed_gates"]

    # Control parity / invariants / causality blockers -> INSUFFICIENT_EVIDENCE.
    for key, gate in (
        ("parity_ok", "G0_CONTROL_PARITY"),
        ("causality_ok", "G9_CAUSALITY_PROVENANCE"),
    ):
        inputs = _gate_inputs()
        inputs[key] = False
        result = exp.evaluate_gates(**inputs)
        assert result["outcome"] == "INSUFFICIENT_EVIDENCE"
        assert gate in result["failed_gates"]
    inputs = _gate_inputs()
    inputs["invariants_by_cost"]["25"] = {"passed": False}
    result = exp.evaluate_gates(**inputs)
    assert result["outcome"] == "INSUFFICIENT_EVIDENCE"
    assert "G2_NO_LEVERAGE_INVARIANTS" in result["failed_gates"]


def _assert_rejected(mutator: Any, gate: str) -> None:
    inputs = _gate_inputs()
    mutator(inputs)
    result = exp.evaluate_gates(**inputs)
    assert result["outcome"] == "REJECTED"
    assert gate in result["failed_gates"]


def test_each_performance_gate_triggers_rejection() -> None:  # noqa: C901 - explicit gate matrix
    def fail_dd(inputs: dict[str, Any]) -> None:
        inputs["arm_by_cost"]["25"]["max_drawdown_pct"] = 25.01

    def fail_dd_vs_control(inputs: dict[str, Any]) -> None:
        inputs["control_by_cost"]["25"]["max_drawdown_pct"] = 19.0

    def fail_material(inputs: dict[str, Any]) -> None:
        inputs["arm_by_cost"]["25"]["net_cagr_pct"] = 16.5
        inputs["arm_by_cost"]["50"]["net_cagr_pct"] = 16.5
        inputs["arm_by_cost"]["25"]["win_rate_pct"] = 46.6
        inputs["arm_by_cost"]["50"]["win_rate_pct"] = 46.6
        for cost in ("25", "50"):
            for name in ("2015_2020", "2021_2026", "ex_2021"):
                control_cagr = inputs["split_deltas_by_cost"][cost][name][
                    "control_net_cagr_pct"
                ]
                inputs["split_deltas_by_cost"][cost][name]["arm_net_cagr_pct"] = (
                    control_cagr
                )
                inputs["split_deltas_by_cost"][cost][name]["net_cagr_delta_pp"] = 0.0

    def fail_regression(inputs: dict[str, Any]) -> None:
        inputs["arm_by_cost"]["25"]["win_rate_pct"] = 45.0

    def fail_splits(inputs: dict[str, Any]) -> None:
        inputs["arm_by_cost"]["25"]["splits"]["2021_2026"]["net_cagr_pct"] = 19.0
        inputs["split_deltas_by_cost"]["25"]["2021_2026"] = {
            "control_net_cagr_pct": 20.0,
            "arm_net_cagr_pct": 19.0,
            "net_cagr_delta_pp": -1.0,
        }

    def fail_tail(inputs: dict[str, Any]) -> None:
        inputs["arm_by_cost"]["25"]["worst_day_return_pct"] = -5.51

    def fail_expectancy(inputs: dict[str, Any]) -> None:
        inputs["arm_by_cost"]["25"]["expectancy_per_trade_inr"] = -1.0

    def fail_largest_loss(inputs: dict[str, Any]) -> None:
        inputs["arm_by_cost"]["25"]["largest_losing_trade_inr"] = -110_001.0

    def fail_turnover(inputs: dict[str, Any]) -> None:
        inputs["arm_by_cost"]["25"]["turnover_inr"] = 12_501.0

    def fail_recon(inputs: dict[str, Any]) -> None:
        inputs["arm_by_cost"]["25"]["reconciliation"][
            "monthly_matches_ending_equity"
        ] = False

    _assert_rejected(fail_dd, "G3_DRAWDOWN_CEILING")
    _assert_rejected(fail_dd_vs_control, "G3_DRAWDOWN_CEILING")
    _assert_rejected(fail_material, "G4_MATERIAL_IMPROVEMENT")
    _assert_rejected(fail_regression, "G5_NO_MATERIAL_REGRESSION")
    _assert_rejected(fail_splits, "G6_SPLITS")
    _assert_rejected(fail_tail, "G7_EXPECTANCY_AND_TAIL")
    _assert_rejected(fail_expectancy, "G7_EXPECTANCY_AND_TAIL")
    _assert_rejected(fail_largest_loss, "G7_EXPECTANCY_AND_TAIL")
    _assert_rejected(fail_turnover, "G8_TURNOVER_FEE_STRESS")
    _assert_rejected(fail_recon, "G8_TURNOVER_FEE_STRESS")


def test_invariant_checker_flags_mismatches_leverage_cash_and_probe() -> None:
    day = date(2025, 1, 2)
    control = SimpleNamespace(
        review_targets=[
            {
                "day": day,
                "target_weights": {"A": 0.10, "B": 0.10},
            }
        ],
        budget=object(),
        terminal=object(),
        execution=object(),
    )
    arm = SimpleNamespace(
        review_targets=[
            {
                "day": day,
                "target_weights": {"B": 0.10, "A": 0.10},
            }
        ],
        budget=object(),
        terminal=object(),
        execution=object(),
    )
    stats = {
        "reorder_invariant_checks": 1,
        "set_equality_checks": 1,
        "weight_equality_checks": 1,
        "weight_sum_checks": 1,
        "reorder_violations": [],
        "set_violations": [],
        "weight_violations": [],
        "weight_sum_violations": [],
    }
    review_changes = {
        "alignment_ok": True,
        "reservation_integrity_ok": True,
        "review_count": 1,
    }
    metrics = {
        "maximum_invested_pct": 99.0,
        "maximum_exposure_pct": 99.0,
        "minimum_cash_inr": 100.0,
    }
    clean = exp.check_invariants(arm, arm, metrics, stats, review_changes, True)
    assert clean["passed"] is True
    assert clean["target_set_mismatches"] == 0
    assert clean["target_weight_mismatches"] == 0
    bad_arm = SimpleNamespace(
        review_targets=[
            {
                "day": day,
                "target_weights": {"A": 0.05, "C": 0.05},
            }
        ],
        budget=object(),
        terminal=object(),
        execution=object(),
    )
    flagged = exp.check_invariants(
        control, bad_arm, metrics, stats, review_changes, True
    )
    # Cross-replay downstream target changes are a truthful book-divergence
    # diagnostic, not a per-call reorder invariant violation.
    assert flagged["passed"] is True
    assert flagged["target_set_mismatches"] == 0
    assert flagged["target_weight_mismatches"] == 0
    assert flagged["downstream_target_set_differences"] == 1
    assert flagged["downstream_target_weight_differences"] == 1
    out_of_bounds = exp.check_invariants(
        control,
        SimpleNamespace(
            review_targets=[
                {
                    "day": day,
                    "target_weights": {"A": 0.15, "B": 0.05},
                }
            ],
            budget=object(),
            terminal=object(),
            execution=object(),
        ),
        metrics,
        stats,
        review_changes,
        True,
    )
    assert out_of_bounds["passed"] is False
    assert "target_weight_out_of_bounds" in out_of_bounds["violations"]
    violated_stats = dict(stats)
    violated_stats["weight_violations"] = [day.isoformat()]
    violated = exp.check_invariants(
        arm, arm, metrics, violated_stats, review_changes, True
    )
    assert violated["passed"] is False
    assert "reorder_weight_violation" in violated["violations"]
    levered = exp.check_invariants(
        arm,
        arm,
        {
            "maximum_invested_pct": 101.0,
            "maximum_exposure_pct": 101.0,
            "minimum_cash_inr": -1.0,
        },
        stats,
        review_changes,
        False,
    )
    assert levered["passed"] is False
    assert "invested_exposure_above_100" in levered["violations"]
    assert "negative_cash" in levered["violations"]
    assert "synthetic_cash_clip_no_leverage_probe_failed" in levered["violations"]
    bad_alignment = exp.check_invariants(
        arm,
        arm,
        metrics,
        stats,
        {
            "alignment_ok": False,
            "reservation_integrity_ok": False,
            "review_count": 0,
        },
        True,
    )
    assert bad_alignment["passed"] is False
    assert "review_selection_event_alignment_changed" in bad_alignment["violations"]


def test_control_parity_fail_closed_before_arm(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    day = date(2025, 1, 2)
    monkeypatch.setattr(exp, "WINDOW_START", day)
    monkeypatch.setattr(exp, "WINDOW_END", day)
    monkeypatch.setattr(exp, "EXPECTED_SESSIONS", 1)
    context = SimpleNamespace(
        days=[day],
        trigger_flags={},
        trigger_diagnostics={},
        daily_reference_metrics={},
        daily_reference_curves={},
        context_sha256="context",
        data_sha256="data",
    )
    monkeypatch.setattr(exp.allocation, "corrected_context", lambda root: context)
    monkeypatch.setattr(
        exp.allocation,
        "compute_daily_reference",
        lambda ctx, cost: ({"m": 1}, {}, {}, [1.0]),
    )
    monkeypatch.setattr(exp.parity_runner, "_novol25_rankings", lambda ctx: {})
    fake_replay = SimpleNamespace(
        curve=[100.0],
        fills=[],
        days=[day],
        review_targets=[],
    )
    monkeypatch.setattr(
        exp,
        "run_novol25_replay_with_priority",
        lambda *args, **kwargs: (fake_replay, None),
    )
    payload = exp.run_experiment(tmp_path)
    assert payload["outcome"] == "INSUFFICIENT_EVIDENCE"
    assert payload["status"] == "INSUFFICIENT_EVIDENCE"
    assert payload["failed_gates"] == ["G0_CONTROL_PARITY"]
    assert "results" not in payload
    assert payload["control_parity"]["passed"] is False
    assert payload["read_only"]["wrote_to_data_root"] is False
    parity = exp.verify_control_hashes(context, fake_replay, 25)
    assert parity["passed"] is False
    assert parity["checks"] == {"nav_sha256": False, "fills_sha256": False}


def test_sanitizer_digest_report_and_cli_error() -> None:
    payload = {
        "b": 2,
        "a": 1,
        "path": exp.sanitize_message("error at /secret/root/x", Path("/secret/root")),
    }
    first = exp.canonical_digest(payload)
    second = exp.canonical_digest({"a": 1, "b": 2, "path": payload["path"]})
    assert first == second
    assert payload["path"].startswith("error at <DATA_ROOT>")
    finalized = exp._finalize_payload({"experiment_id": "X", "value": 1})
    assert finalized["payload_sha256"] == exp.canonical_digest(
        {"experiment_id": "X", "value": 1}
    )
    assert (
        exp._finalize_payload(dict(finalized))["payload_sha256"]
        == (finalized["payload_sha256"])
    )
    minimal = {
        "experiment_id": "WIN-CASH-01",
        "issue": 638,
        "status": "INSUFFICIENT_EVIDENCE",
        "outcome": "INSUFFICIENT_EVIDENCE",
        "generated_date": "2027-01-02",
        "baseline_revision": "base",
        "prd_commit": "prd",
        "prd_file": "docs/prd/x.md",
        "panel": "corrected_nifty500",
        "window": {"start": "2015-01-01", "end": "2026-12-14", "sessions": 2961},
        "capital_inr": 1_000_000.0,
        "control_profile": "GATE_RANK_NOVOL_PLUS_RETAIN",
        "control_alias": "NOVOL25_RETAIN",
        "rule": {"id": "WIN-CASH-01", "spec": {"version": "v1"}, "spec_sha256": "0"},
        "payload_sha256": "0",
        "control_parity": {
            "passed": False,
            "context_sha256": None,
            "context_data_sha256": None,
            "per_cost": {},
        },
        "failed_gates": ["G0_CONTROL_PARITY"],
    }
    report = exp.render_report(minimal)
    assert "Run stopped before arm evaluation" in report
    assert "WIN-CASH-01" in report
    code = exp.main(["--data-root", str(Path("/secret/root"))])
    assert code == 2


def test_production_module_has_no_forbidden_imports_or_private_markers() -> None:
    source = MODULE_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    forbidden = {
        "pickle",
        "unittest",
        "mock",
        "requests",
        "urllib",
        "http",
        "socket",
        "subprocess",
        "ftplib",
        "telnetlib",
    }
    assert not {
        name
        for name in imported
        for bad in forbidden
        if name == bad or name.startswith(f"{bad}.")
    }
    assert "/" + "home" + "/" not in source
    for verb in ("Clo" + "ses", "Fix" + "es", "Resol" + "ves"):
        assert f"{verb} #{exp.ISSUE_NUMBER}" not in source
    assert exp.BASELINE_REVISION in source
    assert exp.PRD_COMMIT in source
