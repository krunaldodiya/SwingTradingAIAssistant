"""Synthetic tests for the pre-registered WIN-EXT-01 winner-extension rule."""

from __future__ import annotations

import ast
import copy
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
import rotation_allocations as allocation  # noqa: E402
import winner_extension_experiment as exp  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = (
    ROOT / "research" / "rotation_challenger" / "winner_extension_experiment.py"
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
    high: float | None = None,
) -> SimpleNamespace:
    open_value = close if open_price is None else open_price
    high_value = max(open_value, close) if high is None else high
    return SimpleNamespace(
        session=day,
        open=open_value,
        high=high_value,
        low=min(open_value, close),
        close=close,
        volume=1_000_000.0,
    )


def _series(
    days: list[date],
    closes: list[float],
    *,
    opens: list[float] | None = None,
    highs: list[float] | None = None,
) -> SimpleNamespace:
    bars = []
    for i, (day, close) in enumerate(zip(days, closes, strict=True)):
        open_value = opens[i] if opens is not None else close
        high_value = (
            highs[i]
            if highs is not None
            else max(open_value, close if math.isfinite(close) else open_value)
        )
        bars.append(_bar(day, close, open_price=open_value, high=high_value))
    return SimpleNamespace(
        bars=bars, date_to_idx={day: i for i, day in enumerate(days)}
    )


def _context(
    closes_by_symbol: Mapping[str, list[float]],
    *,
    opens_by_symbol: Mapping[str, list[float]] | None = None,
    highs_by_symbol: Mapping[str, list[float]] | None = None,
    days: list[date] | None = None,
    regimes: Mapping[date, Any] | None = None,
    sectors: Any = None,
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
            highs=None if highs_by_symbol is None else highs_by_symbol.get(symbol),
        )
        for symbol, closes in closes_by_symbol.items()
    }
    if regimes is None:
        regime_map: Mapping[date, Any] = dict.fromkeys(
            context_days, ("rally", 10, 10, 1.0)
        )
    else:
        regime_map = regimes
    if sectors is None:
        sector_map: Any = {symbol: f"SEC_{symbol}" for symbol in closes_by_symbol}
    else:
        sector_map = sectors
    if security_ids is None:
        security_map: Any = {
            symbol: f"INE{i + 1:09d}" for i, symbol in enumerate(closes_by_symbol)
        }
    else:
        security_map = security_ids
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
        seasons=None,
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


def _standard_closes(count: int = 150) -> list[float]:
    return [90.0] * 100 + [130.0] * (count - 100)


def _standard_context(**kwargs: Any) -> SimpleNamespace:
    closes = _standard_closes()
    opens = list(closes)
    opens[100] = 100.0
    return _context(
        {"A": closes, "B": [50.0] * 150},
        opens_by_symbol={"A": opens, "B": [50.0] * 150},
        **kwargs,
    )


def _standard_fills(entry_day: date | None = None) -> list[tuple[Any, ...]]:
    day = entry_day or _days(150)[100]
    return [(day, "OPEN", "A", "BUY", 100, 100.0, 0.0, "0")]


def _apply(
    context: Any,
    base: Mapping[str, float],
    book: Mapping[str, int],
    day: date,
    *,
    fills: list[tuple[Any, ...]] | None = None,
    rankings: Mapping[int, list[str]] | None = None,
    schedule: Mapping[date, str] | None = None,
    tracker: exp.EpisodeTracker | None = None,
    stats: dict[str, Any] | None = None,
) -> tuple[dict[str, float], dict[str, Any], exp.EpisodeTracker]:
    days = list(context.days)
    index = {value: i for i, value in enumerate(days)}
    rankings_map = rankings or {i: ["A", "B"] for i in range(len(days))}
    schedule_map = schedule or _schedule(days)
    rule_stats = stats if stats is not None else exp.new_rule_stats()
    episode_tracker = tracker or exp.EpisodeTracker(PHASES)
    result = exp.apply_winner_extension(
        base,
        book,
        day,
        context,
        index,
        rankings_map,
        schedule_map,
        episode_tracker,
        fills if fills is not None else _standard_fills(),
        rule_stats,
    )
    return result, rule_stats, episode_tracker


def test_frozen_constants_and_rule_spec_match_preregistration() -> None:
    assert exp.SCHEMA == "winner-extension-experiment@v1"
    assert exp.EXPERIMENT_ID == "WIN-EXT-01"
    assert exp.RULE_VERSION == "winner-extension-rule@v1"
    assert exp.PRD_COMMIT == "0a76451ebabac5200da6c44e92abd0aa2ac627b9"
    assert exp.BASELINE_REVISION == "35954ad33f27872d164c31bbe388198ad8409e00"
    assert exp.PEAK_GAIN_THRESHOLD == 0.25
    assert exp.TREND_WINDOW == 100
    assert exp.MAX_TARGET_WEIGHT == 0.10
    assert exp.MAX_TARGET_NAMES == 10
    assert frozenset({"sideways", "rally"}) == exp.EXTENSION_REGIMES
    assert exp.RULE_SPEC["sparse_slot_insertion"] is False
    assert exp.RULE_SPEC["max_extensions_per_review"] == 1
    assert date(2015, 1, 1) == exp.WINDOW_START
    assert date(2026, 12, 14) == exp.WINDOW_END
    assert exp.EXPECTED_SESSIONS == 2961
    assert exp.COST_LEVELS == (25, 50)
    assert exp.CONTROL_PROFILE == "NOVOL25_RETAIN"
    assert exp.canonical_digest(exp.RULE_SPEC) == exp.RULE_SPEC_SHA256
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


def test_standard_extension_swaps_lowest_new_target_at_same_weight() -> None:
    days = _days(150)
    target = days[120]
    context = _standard_context()
    base = {"K": 0.10, "N1": 0.10, "N2": 0.10}
    book = {"A": 100, "K": 40}
    rankings = {i: ["A", "K", "N1", "N2"] for i in range(150)}
    result, stats, _ = _apply(
        context,
        base,
        book,
        target,
        fills=[(days[100], "OPEN", "A", "BUY", 100, 100.0, 0.0, "0")],
        rankings=rankings,
    )
    assert result == {"K": 0.10, "N1": 0.10, "A": 0.10}
    assert list(result) == ["K", "N1", "A"]
    assert base == {"K": 0.10, "N1": 0.10, "N2": 0.10}
    assert sum(result.values()) == pytest.approx(sum(base.values()), abs=1e-12)
    assert stats["changed_review_days"] == 1
    assert stats["retained_events"] == 1
    assert stats["displaced_events"] == 1
    assert stats["deferred_full_exit_events"] == 1
    assert stats["qualified_symbol_days"] == 1
    assert stats["events"][0]["retained"] == "A"
    assert stats["events"][0]["displaced"] == "N2"
    summary = exp.summarize_rule_stats(stats)
    assert summary["distinct_retained_issuers"] == 1
    assert summary["changed_days_2021_2026"] == 1
    assert summary["changed_days_2015_2020"] == 0


def test_peak_gain_threshold_exact_and_below() -> None:
    days = _days(150)
    target = days[120]
    closes = [90.0] * 100 + [125.0] * 50
    opens = list(closes)
    opens[100] = 100.0
    context = _context(
        {"A": closes, "B": [50.0] * 150},
        opens_by_symbol={"A": opens, "B": [50.0] * 150},
    )
    result, stats, _ = _apply(
        context,
        {"B": 0.10},
        {"A": 100},
        target,
        rankings={i: ["A", "B"] for i in range(150)},
    )
    assert result == {"A": 0.10}
    assert stats["retained_events"] == 1
    assert stats["mfe_failed"] == 0
    # Just below +25% fails exact threshold without epsilon.
    below_closes = [90.0] * 100 + [124.9999] * 50
    below_opens = list(below_closes)
    below_opens[100] = 100.0
    below_context = _context(
        {"A": below_closes, "B": [50.0] * 150},
        opens_by_symbol={"A": below_opens, "B": [50.0] * 150},
    )
    result_below, stats_below, _ = _apply(
        below_context,
        {"B": 0.10},
        {"A": 100},
        target,
        rankings={i: ["A", "B"] for i in range(150)},
    )
    assert result_below == {"B": 0.10}
    assert stats_below["mfe_failed"] == 1
    assert stats_below["retained_events"] == 0


def test_open_return_and_sma100_strict_boundaries() -> None:
    days = _days(150)
    target = days[120]
    rankings = {i: ["A", "B"] for i in range(150)}
    # Positive peak but current close equal to anchor -> open return fails.
    closes = [90.0] * 100 + [150.0] * 10 + [100.0] * 40
    opens = list(closes)
    opens[100] = 100.0
    context = _context(
        {"A": closes, "B": [50.0] * 150},
        opens_by_symbol={"A": opens, "B": [50.0] * 150},
    )
    result, stats, _ = _apply(
        context, {"B": 0.10}, {"A": 100}, target, rankings=rankings
    )
    assert result == {"B": 0.10}
    assert stats["open_return_failed"] == 1
    # Close exactly equal to SMA100 fails strict trend; anchor 80 gives +25%.
    flat_closes = [100.0] * 150
    flat_opens = list(flat_closes)
    flat_opens[100] = 80.0
    context_equal = _context(
        {"A": flat_closes, "B": [50.0] * 150},
        opens_by_symbol={"A": flat_opens, "B": [50.0] * 150},
    )
    result_equal, stats_equal, _ = _apply(
        context_equal, {"B": 0.10}, {"A": 100}, target, rankings=rankings
    )
    assert result_equal == {"B": 0.10}
    assert stats_equal["sma_trend_failed"] == 1
    # Close just above SMA100 passes.
    above_closes = [100.0] * 120 + [101.0] * 30
    above_opens = list(above_closes)
    above_opens[100] = 80.0
    context_above = _context(
        {"A": above_closes, "B": [50.0] * 150},
        opens_by_symbol={"A": above_opens, "B": [50.0] * 150},
    )
    result_above, stats_above, _ = _apply(
        context_above, {"B": 0.10}, {"A": 100}, target, rankings=rankings
    )
    assert result_above == {"A": 0.10}
    assert stats_above["retained_events"] == 1
    # Close just below SMA100 fails.
    below_closes = [100.0] * 120 + [99.0] * 30
    below_opens = list(below_closes)
    below_opens[100] = 80.0
    context_below = _context(
        {"A": below_closes, "B": [50.0] * 150},
        opens_by_symbol={"A": below_opens, "B": [50.0] * 150},
    )
    result_below, stats_below, _ = _apply(
        context_below, {"B": 0.10}, {"A": 100}, target, rankings=rankings
    )
    assert result_below == {"B": 0.10}
    assert stats_below["sma_trend_failed"] == 1


def test_tie_break_highest_mfe_then_earlier_entry_then_symbol() -> None:
    days = _days(150)
    target = days[120]
    close_a = [90.0] * 100 + [130.0] * 50
    open_a = list(close_a)
    open_a[100] = 100.0
    close_b = [90.0] * 100 + [140.0] * 50
    open_b = list(close_b)
    open_b[100] = 100.0
    context = _context(
        {
            "A": close_a,
            "B": close_b,
            "N": [50.0] * 150,
        },
        opens_by_symbol={
            "A": open_a,
            "B": open_b,
            "N": [50.0] * 150,
        },
    )
    fills = [
        (days[100], "OPEN", "A", "BUY", 50, 100.0, 0.0, "0"),
        (days[100], "OPEN", "B", "BUY", 40, 100.0, 0.0, "0"),
    ]
    result, stats, _ = _apply(
        context,
        {"N": 0.10},
        {"A": 50, "B": 40},
        target,
        fills=fills,
        rankings={i: ["A", "B", "N"] for i in range(150)},
    )
    assert result == {"B": 0.10}
    assert stats["qualified_symbol_days"] == 2
    assert stats["multi_qualified_days"] == 1
    # Equal MFE and equal entry day -> lexicographic symbol.
    close_b2 = [90.0] * 100 + [130.0] * 50
    open_b2 = list(close_b2)
    open_b2[100] = 100.0
    context_tie = _context(
        {
            "A": close_a,
            "B": close_b2,
            "N": [50.0] * 150,
        },
        opens_by_symbol={
            "A": open_a,
            "B": open_b2,
            "N": [50.0] * 150,
        },
    )
    result_tie, stats_tie, _ = _apply(
        context_tie,
        {"N": 0.10},
        {"A": 50, "B": 40},
        target,
        fills=fills,
        rankings={i: ["A", "B", "N"] for i in range(150)},
    )
    assert result_tie == {"A": 0.10}
    assert stats_tie["multi_qualified_days"] == 1
    # Equal MFE, earlier entry day wins even with lexicographically later symbol.
    close_early = [90.0] * 95 + [130.0] * 55
    open_early = list(close_early)
    open_early[95] = 100.0
    context_early = _context(
        {
            "A": close_a,
            "B": close_early,
            "N": [50.0] * 150,
        },
        opens_by_symbol={
            "A": open_a,
            "B": open_early,
            "N": [50.0] * 150,
        },
    )
    early_fills = [
        (days[95], "OPEN", "B", "BUY", 40, 100.0, 0.0, "0"),
        (days[100], "OPEN", "A", "BUY", 50, 100.0, 0.0, "0"),
    ]
    result_early, stats_early, _ = _apply(
        context_early,
        {"N": 0.10},
        {"A": 50, "B": 40},
        target,
        fills=early_fills,
        rankings={i: ["A", "B", "N"] for i in range(150)},
    )
    assert result_early == {"B": 0.10}
    assert stats_early["retained_events"] == 1


def test_no_new_target_no_sparse_insertion_and_missing_rank() -> None:
    days = _days(150)
    target = days[120]
    context = _standard_context()
    # All base targets are already held: no new target -> no sparse insertion.
    result, stats, _ = _apply(
        context,
        {"K": 0.10},
        {"A": 100, "K": 50},
        target,
    )
    assert result == {"K": 0.10}
    assert stats["no_new_target"] == 1
    assert stats["retained_events"] == 0
    # Sparse base with no new target also does nothing.
    result_sparse, stats_sparse, _ = _apply(
        context,
        {"K": 0.05, "L": 0.05},
        {"A": 100, "K": 50, "L": 40},
        target,
    )
    assert result_sparse == {"K": 0.05, "L": 0.05}
    assert stats_sparse["no_new_target"] == 1
    # Missing ranking index fails closed.
    result_missing, stats_missing, _ = _apply(
        context,
        {"N": 0.10},
        {"A": 100},
        target,
        rankings={i: ["A", "B"] for i in range(100)},
    )
    assert result_missing == {"N": 0.10}
    assert stats_missing["missing_rank"] == 1
    # Missing new target rank symbol fails closed.
    result_rank, stats_rank, _ = _apply(
        context,
        {"N": 0.10},
        {"A": 100},
        target,
        rankings={i: ["A", "B"] for i in range(150)},
    )
    assert result_rank == {"N": 0.10}
    assert stats_rank["missing_rank"] == 1
    # Duplicate rank symbol is malformed.
    dup_rankings = {i: ["A", "N", "N"] for i in range(150)}
    result_dup, stats_dup, _ = _apply(
        context,
        {"N": 0.10},
        {"A": 100},
        target,
        rankings=dup_rankings,
    )
    assert result_dup == {"N": 0.10}
    assert stats_dup["missing_rank"] == 1


def test_regime_gates_leave_control_unchanged() -> None:
    days = _days(150)
    target = days[120]
    for label, counter in (
        ("bear", "skipped_bear"),
        ("unknown", "skipped_unknown_regime"),
        (None, "skipped_unknown_regime"),
        ("weird", "skipped_other_regime"),
    ):
        regimes: dict[date, Any] = dict.fromkeys(days, ("rally", 10, 10, 1.0))
        if label is None:
            regimes.pop(target)
        else:
            regimes[target] = (label, 10, 10, 1.0)
        context = _standard_context(regimes=regimes)
        result, stats, _ = _apply(context, {"B": 0.10}, {"A": 100}, target)
        assert result == {"B": 0.10}
        assert stats[counter] == 1
        assert stats["retained_events"] == 0
    # Malformed regime mapping is unknown/missing and fails closed.
    context_bad = _standard_context(regimes=["malformed"])
    result_bad, stats_bad, _ = _apply(context_bad, {"B": 0.10}, {"A": 100}, target)
    assert result_bad == {"B": 0.10}
    assert stats_bad["skipped_unknown_regime"] == 1


def test_mandatory_events_skip_or_fail_closed_day() -> None:
    days = _days(150)
    target = days[120]
    for kwargs in (
        {"actions": {target: {"A"}}},
        {"actions": {target: {"A": 0.5}}},
        {"locks": {target: {"A"}}},
        {"blocked": {target: {"A"}}},
        {"announced": {target: {"A"}}},
        {"transfers": {target: {"OLD": "A"}}},
        {"transfers": {target: {"A": "NEW"}}},
    ):
        context = _standard_context(**kwargs)
        result, stats, _ = _apply(context, {"B": 0.10}, {"A": 100}, target)
        assert result == {"B": 0.10}
        assert stats["skipped_event_symbol"] == 1
        assert stats["retained_events"] == 0
    # Malformed event containers fail whole day closed.
    for kwargs in (
        {"actions": ["malformed"]},
        {"actions": {target: [123]}},
        {"locks": {target: {"A": object()}}},
        {"transfers": {target: {"OLD": 123}}},
    ):
        context = _standard_context(**kwargs)
        result, stats, _ = _apply(context, {"B": 0.10}, {"A": 100}, target)
        assert result == {"B": 0.10}
        assert stats["skipped_event_malformed"] == 1
        assert stats["retained_events"] == 0
    # Event skip only affects the event symbol; another held winner can extend.
    two_closes = _standard_closes()
    two_opens = list(two_closes)
    two_opens[100] = 100.0
    two_context = _context(
        {"A": two_closes, "B": two_closes, "N": [50.0] * 150},
        opens_by_symbol={
            "A": two_opens,
            "B": two_opens,
            "N": [50.0] * 150,
        },
        actions={target: {"A"}},
    )
    fills = [
        (days[100], "OPEN", "A", "BUY", 50, 100.0, 0.0, "0"),
        (days[100], "OPEN", "B", "BUY", 50, 100.0, 0.0, "0"),
    ]
    result_two, stats_two, _ = _apply(
        two_context,
        {"N": 0.10},
        {"A": 50, "B": 50},
        target,
        fills=fills,
        rankings={i: ["A", "B", "N"] for i in range(150)},
    )
    assert result_two == {"B": 0.10}
    assert stats_two["skipped_event_symbol"] == 1
    assert stats_two["retained_events"] == 1


def test_missing_history_and_uncertainty_fail_closed_per_symbol() -> None:
    days = _days(150)
    target = days[120]
    rankings = {i: ["A", "B", "N"] for i in range(150)}
    fills = [
        (days[100], "OPEN", "A", "BUY", 50, 100.0, 0.0, "0"),
        (days[100], "OPEN", "B", "BUY", 50, 100.0, 0.0, "0"),
    ]
    closes = _standard_closes()
    opens = list(closes)
    opens[100] = 100.0

    def build(**kwargs: Any) -> SimpleNamespace:
        return _context(
            {"A": closes, "B": closes, "N": [50.0] * 150},
            opens_by_symbol={
                "A": opens,
                "B": opens,
                "N": [50.0] * 150,
            },
            **kwargs,
        )

    # Invalid adjusted high in episode span -> history unavailable for A only.
    ctx = build()
    ctx.features[0]["A"].bars[105].high = 0.0
    result, stats, _ = _apply(
        ctx, {"N": 0.10}, {"A": 50, "B": 50}, target, fills=fills, rankings=rankings
    )
    assert result == {"B": 0.10}
    assert stats["episode_history_unavailable"] == 1
    assert stats["retained_events"] == 1
    # Non-positive / non-finite close in episode span.
    for bad in (0.0, -5.0, float("nan"), float("inf")):
        ctx_bad = build()
        ctx_bad.features[0]["A"].bars[105].close = bad
        result_bad, stats_bad, _ = _apply(
            ctx_bad,
            {"N": 0.10},
            {"A": 50, "B": 50},
            target,
            fills=fills,
            rankings=rankings,
        )
        assert result_bad == {"B": 0.10}
        assert stats_bad["episode_history_unavailable"] == 1
    # Misaligned session in episode span.
    ctx_mis = build()
    ctx_mis.features[0]["A"].bars[105].session = days[105] + timedelta(days=1)
    result_mis, stats_mis, _ = _apply(
        ctx_mis,
        {"N": 0.10},
        {"A": 50, "B": 50},
        target,
        fills=fills,
        rankings=rankings,
    )
    assert result_mis == {"B": 0.10}
    assert stats_mis["episode_history_unavailable"] == 1
    # Corporate-action uncertainty in episode span and SMA window.
    ctx_unc = build(panel_kind="corrected", uncertain={days[105]: {"A"}})
    result_unc, stats_unc, _ = _apply(
        ctx_unc,
        {"N": 0.10},
        {"A": 50, "B": 50},
        target,
        fills=fills,
        rankings=rankings,
    )
    assert result_unc == {"B": 0.10}
    assert stats_unc["episode_history_unavailable"] == 1
    ctx_unc_sma = build(panel_kind="corrected", uncertain={days[30]: {"A"}})
    result_sma, stats_sma, _ = _apply(
        ctx_unc_sma,
        {"N": 0.10},
        {"A": 50, "B": 50},
        target,
        fills=fills,
        rankings=rankings,
    )
    assert result_sma == {"B": 0.10}
    assert stats_sma["sma100_unavailable"] == 1
    # Malformed corrected context fails closed day.
    ctx_malformed = build(panel_kind="corrected")
    ctx_malformed.corrected_ctx = {"inputs": ()}
    result_mal, stats_mal, _ = _apply(
        ctx_malformed,
        {"N": 0.10},
        {"A": 50},
        target,
        fills=fills[:1],
        rankings=rankings,
    )
    assert result_mal == {"N": 0.10}
    assert stats_mal["skipped_malformed_context"] == 1
    # Missing series / anchor bar / long history.
    ctx_no_series = build()
    ctx_no_series.features[0].pop("A")
    result_ns, stats_ns, _ = _apply(
        ctx_no_series,
        {"N": 0.10},
        {"A": 50},
        target,
        fills=fills[:1],
        rankings=rankings,
    )
    assert result_ns == {"N": 0.10}
    assert stats_ns["anchor_unavailable"] == 1
    # Insufficient SMA history (<100 sessions).
    short_days = _days(100)
    short_closes = [90.0] * 80 + [130.0] * 20
    short_opens = list(short_closes)
    short_opens[80] = 100.0
    short_ctx = _context(
        {"A": short_closes, "N": [50.0] * 100},
        opens_by_symbol={"A": short_opens, "N": [50.0] * 100},
        days=short_days,
    )
    fill_day = short_days[80]
    target_short = short_days[90]
    result_short, stats_short, _ = _apply(
        short_ctx,
        {"N": 0.10},
        {"A": 50},
        target_short,
        fills=[(fill_day, "OPEN", "A", "BUY", 50, 100.0, 0.0, "10")],
        rankings={i: ["A", "N"] for i in range(100)},
    )
    assert result_short == {"N": 0.10}
    assert stats_short["sma100_unavailable"] == 1


def test_episode_anchor_tracking_addon_reset_and_transfers() -> None:
    days = _days(150)
    closes = [100.0] * 150
    opens = list(closes)
    opens[100] = 100.0
    opens[105] = 120.0
    opens[115] = 200.0
    context = _context(
        {"A": closes},
        opens_by_symbol={"A": opens},
    )
    index = {day: i for i, day in enumerate(days)}
    tracker = exp.EpisodeTracker(PHASES)
    fills = [
        (days[100], "OPEN", "A", "BUY", 10, 100.0, 0.0, "0"),
        (days[105], "OPEN", "A", "BUY", 5, 120.0, 0.0, "0"),
        (days[110], "OPEN", "A", "SELL", 15, 100.0, 0.0, "0"),
        (days[115], "OPEN", "A", "BUY", 7, 200.0, 0.0, "0"),
    ]
    tracker.consume_until(fills, days[100], context, index, sleeve="0")
    state = tracker.state_for("0", "A")
    assert state is not None
    assert state["status"] == "valid"
    assert state["entry_day"] == days[100]
    assert state["anchor"] == 100.0
    assert state["position"] == 10
    tracker.consume_until(fills, days[105], context, index, sleeve="0")
    state_addon = tracker.state_for("0", "A")
    assert state_addon is not None
    assert state_addon["anchor"] == 100.0
    assert state_addon["entry_day"] == days[100]
    assert state_addon["position"] == 15
    tracker.consume_until(fills, days[110], context, index, sleeve="0")
    state_reset = tracker.state_for("0", "A")
    assert state_reset is not None
    assert state_reset["status"] is None
    assert state_reset["position"] == 0
    tracker.consume_until(fills, days[115], context, index, sleeve="0")
    state_new = tracker.state_for("0", "A")
    assert state_new is not None
    assert state_new["status"] == "valid"
    assert state_new["entry_day"] == days[115]
    assert state_new["anchor"] == 200.0
    assert state_new["position"] == 7
    # Future fills after the decision day are ignored.
    future_tracker = exp.EpisodeTracker(PHASES)
    future_fills = [
        (days[100], "OPEN", "A", "BUY", 10, 100.0, 0.0, "0"),
        (days[130], "OPEN", "A", "SELL", 10, 100.0, 0.0, "0"),
    ]
    future_tracker.consume_until(future_fills, days[120], context, index, sleeve="0")
    assert future_tracker.processed_fills["0"] == 1
    assert future_tracker.state_for("0", "A")["status"] == "valid"
    # Transfers reset and block both sides; clear only when sleeve book is flat.
    transfer_tracker = exp.EpisodeTracker(PHASES)
    transfer_fills = [
        (days[100], "OPEN", "A", "BUY", 10, 100.0, 0.0, "0"),
        (days[105], "OPEN", "A", "BUY", 5, 120.0, 0.0, "0"),
        (days[115], "OPEN", "A", "BUY", 7, 200.0, 0.0, "0"),
    ]
    transfer_tracker.consume_until(
        transfer_fills, days[100], context, index, sleeve="0"
    )
    transfer_tracker.apply_transfers({"A", "B"})
    for symbol in ("A", "B"):
        blocked = transfer_tracker.state_for("0", symbol)
        assert blocked is not None
        assert blocked["status"] == "transfer_blocked"
    transfer_tracker.consume_until(
        transfer_fills, days[105], context, index, sleeve="0"
    )
    still_blocked = transfer_tracker.state_for("0", "A")
    assert still_blocked is not None
    assert still_blocked["status"] == "transfer_blocked"
    transfer_tracker.reset_sleeve_against_book("0", {"A": 15})
    assert transfer_tracker.state_for("0", "A")["status"] == "transfer_blocked"
    transfer_tracker.reset_sleeve_against_book("0", {})
    assert transfer_tracker.state_for("0", "A")["status"] is None
    transfer_tracker.consume_until(
        transfer_fills, days[115], context, index, sleeve="0"
    )
    fresh = transfer_tracker.state_for("0", "A")
    assert fresh is not None
    assert fresh["status"] == "valid"
    assert fresh["entry_day"] == days[115]
    assert fresh["anchor"] == 200.0
    # Invalid anchor open fails closed until reset.
    bad_opens = list(closes)
    bad_opens[115] = 0.0
    bad_context = _context({"A": closes}, opens_by_symbol={"A": bad_opens})
    bad_tracker = exp.EpisodeTracker(PHASES)
    bad_tracker.consume_until(
        [(days[115], "OPEN", "A", "BUY", 7, 200.0, 0.0, "0")],
        days[115],
        bad_context,
        index,
        sleeve="0",
    )
    bad = bad_tracker.state_for("0", "A")
    assert bad is not None
    assert bad["status"] == "invalid"
    assert bad["anchor"] is None


def test_industry_cap_preserved_and_malformed_sectors() -> None:
    days = _days(150)
    target = days[120]
    context = _standard_context(
        sectors={
            "A": "S1",
            "N1": "S1",
            "N2": "S1",
            "N3": "S2",
        }
    )
    base = {"N1": 0.10, "N2": 0.10, "N3": 0.10}
    rankings = {i: ["A", "N1", "N2", "N3"] for i in range(150)}
    result, stats, _ = _apply(
        context,
        base,
        {"A": 100},
        target,
        rankings=rankings,
    )
    assert result == base
    assert stats["industry_cap_blocked"] == 1
    assert stats["retained_events"] == 0
    # Same-sector replacement does not change sector counts and is allowed.
    same_context = _standard_context(
        sectors={"A": "S1", "N1": "S1", "N2": "S1", "N3": "S1"}
    )
    result_same, stats_same, _ = _apply(
        same_context,
        base,
        {"A": 100},
        target,
        rankings=rankings,
    )
    assert result_same == {"N1": 0.10, "N2": 0.10, "A": 0.10}
    assert stats_same["industry_cap_blocked"] == 0
    assert stats_same["retained_events"] == 1
    # Below cap retained sector is allowed.
    low_context = _standard_context(
        sectors={"A": "S1", "N1": "S2", "N2": "S2", "N3": "S3"}
    )
    result_low, stats_low, _ = _apply(
        low_context,
        base,
        {"A": 100},
        target,
        rankings=rankings,
    )
    assert result_low == {"N1": 0.10, "N2": 0.10, "A": 0.10}
    assert stats_low["industry_cap_blocked"] == 0
    # Malformed sectors mapping fails closed day.
    bad_context = _standard_context()
    bad_context.sectors = None
    result_bad, stats_bad, _ = _apply(
        bad_context,
        {"N": 0.10},
        {"A": 100},
        target,
    )
    assert result_bad == {"N": 0.10}
    assert stats_bad["skipped_sector_malformed"] == 1


def test_review_wrapper_transform_invariant_validation() -> None:
    days = _days(150)
    target = days[120]
    context = _standard_context()
    calls: list[tuple[date, dict[str, int], dict[str, float]]] = []

    def base_review(
        day: date, book: dict[str, int], weights: dict[str, float]
    ) -> dict[str, float]:
        calls.append((day, dict(book), dict(weights)))
        return {"B": 0.10}

    base_review.counts = {"reviews": 7}  # type: ignore[attr-defined]
    base_review.record = {"reviews": 7}  # type: ignore[attr-defined]
    stats = exp.new_rule_stats()
    fills = _standard_fills()
    tracker = exp.EpisodeTracker(PHASES)
    until = {day: i for i, day in enumerate(context.days)}
    review = exp.build_rule_review(
        base_review,
        context,
        until,
        {i: ["A", "B"] for i in range(150)},
        _schedule(days),
        fills,
        tracker,
        stats,
    )
    result = review(target, {"A": 100}, {"B": 0.10})
    assert result == {"A": 0.10}
    assert len(calls) == 1
    assert review.counts == {"reviews": 7}
    assert review.record == {"reviews": 7}
    assert review.transform_stats is stats
    assert stats["transform_invariant_checks"] == 1
    assert stats["weight_sum_checks"] == 1
    assert stats["transform_violations"] == []
    assert stats["weight_violations"] == []
    assert stats["weight_sum_violations"] == []
    # Validator catches added symbol, weight increase, sum change and reorder.
    bad_stats = exp.new_rule_stats()
    exp._validate_transform_result(
        {"B": 0.10}, {"A": 0.10, "C": 0.10}, target, bad_stats
    )
    assert bad_stats["transform_violations"]
    bad_weight = exp.new_rule_stats()
    exp._validate_transform_result(
        {"B": 0.10, "K": 0.10}, {"A": 0.15, "K": 0.10}, target, bad_weight
    )
    assert bad_weight["weight_violations"]
    assert bad_weight["weight_sum_violations"]
    bad_order = exp.new_rule_stats()
    exp._validate_transform_result(
        {"B": 0.10, "K": 0.10}, {"A": 0.10, "K": 0.10}, target, bad_order
    )
    assert bad_order["transform_violations"]


def test_planner_no_leverage_and_cash_clipping() -> None:
    def planner_case(cash: float) -> dict[str, Any]:
        fills: list[tuple[Any, ...]] = []
        execution = delivery_costs.DeliveryExecution(
            fills,
            {symbol: ("INE9" + symbol + "000000")[:12] for symbol in "ABCDEFGHI"},
            extra_bps=0,
        )
        plan_fn = execution.planner(precommitted.plan)
        weights = dict.fromkeys("ABCDEFGHI", 0.10)
        closes = dict.fromkeys("ABCDEFGHI", 100.0)
        book = {"A": 0, "B": 0}
        sells, buys = plan_fn(
            book,
            cash,
            weights,
            closes,
            20_000.0,
            0.0,
            reserve_by_rank=True,
            whole_shares=True,
        )
        total_limit_cost = sum(qty * limit for qty, limit in buys.values())
        return {
            "sells": sells,
            "buys": buys,
            "total_limit_cost": total_limit_cost,
            "cash": cash,
            "weights_sum": sum(weights.values()),
        }

    case = planner_case(cash=1_000.0)
    assert case["weights_sum"] <= 1.0 + 1e-12
    assert case["sells"] == {}
    assert case["total_limit_cost"] <= case["cash"] + 1e-9
    residual = case["cash"] - case["total_limit_cost"]
    assert residual >= -1e-9
    zero_cash = planner_case(cash=0.0)
    assert zero_cash["buys"] == {}
    assert zero_cash["sells"] == {}


def test_causality_prefix_and_future_perturbation_invariance() -> None:
    probe = exp._synthetic_causal_probe()
    assert probe["prefix_invariance"] is True
    assert probe["future_perturbation_invariance"] is True
    assert probe["decision"] == {"A": 0.10}
    days = _days(150)
    target = days[120]
    baseline = _standard_context()
    base_result, base_stats, _ = _apply(
        baseline,
        {"B": 0.10},
        {"A": 100},
        target,
        rankings={i: ["A", "B"] for i in range(150)},
    )
    # Perturb future bars, future regime and append future fills after target.
    perturbed = _standard_context()
    for i in range(121, 150):
        perturbed.features[0]["A"].bars[i].close = 1.0 + i
        perturbed.features[0]["A"].bars[i].open = 1.0 + i
        perturbed.features[0]["A"].bars[i].high = 1.0 + i
    perturbed.regimes = dict.fromkeys(
        days[:121], ("rally", 10, 10, 1.0)
    ) | dict.fromkeys(days[121:], ("bear", 10, 10, -5.0))
    fills = _standard_fills() + [(days[130], "OPEN", "A", "SELL", 100, 100.0, 0.0, "0")]
    result_perturbed, stats_perturbed, _ = _apply(
        perturbed,
        {"B": 0.10},
        {"A": 100},
        target,
        fills=fills,
        rankings={i: ["A", "B"] for i in range(150)},
    )
    assert result_perturbed == base_result == {"A": 0.10}
    assert stats_perturbed["retained_events"] == base_stats["retained_events"] == 1
    # Truncated prefix context gives the same decision at target.
    prefix_days = days[:121]
    prefix_context = _context(
        {"A": [90.0] * 100 + [130.0] * 21, "B": [50.0] * 121},
        opens_by_symbol={
            "A": [90.0] * 100 + [130.0] * 20 + [100.0],
            "B": [50.0] * 121,
        },
        days=prefix_days,
    )
    # Fix the entry-day open at index 100 to 100.0 (not the last element).
    prefix_context.features[0]["A"].bars[100].open = 100.0
    result_prefix, stats_prefix, _ = _apply(
        prefix_context,
        {"B": 0.10},
        {"A": 100},
        target,
        rankings={i: ["A", "B"] for i in range(121)},
    )
    assert result_prefix == base_result
    assert stats_prefix["retained_events"] == base_stats["retained_events"]


def test_matched_exit_event_study_diagnostic_formula() -> None:
    days = _days(150)
    target = days[120]
    closes = [90.0] * 100 + [130.0] * 50
    opens = list(closes)
    opens[100] = 100.0
    context = _context(
        {"A": closes, "B": [50.0] * 150},
        opens_by_symbol={"A": opens, "B": [50.0] * 150},
    )
    # Next session index 121; horizon 20 exits at index 140 (entry+19).
    context.features[0]["A"].bars[121].open = 100.0
    context.features[0]["A"].bars[140].close = 110.0
    context.features[0]["B"].bars[121].open = 50.0
    context.features[0]["B"].bars[140].close = 45.0
    index = {day: i for i, day in enumerate(days)}
    study = exp.matched_exit_event_study(
        [
            {
                "day": target,
                "retained": "A",
                "displaced": "B",
            }
        ],
        context,
        index,
    )
    assert study["status"] == "DIAGNOSTIC_ONLY"
    horizon20 = study["horizons"]["20"]
    assert horizon20["events_total"] == 1
    assert horizon20["valid_events"] == 1
    assert horizon20["skipped_events"] == 0
    assert horizon20["mean_retained_pct"] == pytest.approx(10.0, abs=1e-9)
    assert horizon20["mean_displaced_pct"] == pytest.approx(-10.0, abs=1e-9)
    assert horizon20["mean_retained_minus_displaced_pp"] == pytest.approx(
        20.0, abs=1e-9
    )
    horizon60 = study["horizons"]["60"]
    assert horizon60["valid_events"] == 0
    assert horizon60["skipped_events"] == 1
    assert horizon60["mean_retained_pct"] is None
    # Missing/malformed event entries are skipped, not fabricated.
    missing_study = exp.matched_exit_event_study(
        [{"day": target, "retained": "Z", "displaced": "B"}], context, index
    )
    assert missing_study["horizons"]["20"]["valid_events"] == 0
    assert missing_study["horizons"]["20"]["skipped_events"] == 1


def test_changed_fill_accounting_counts_and_notional() -> None:
    d1, d2 = date(2025, 1, 2), date(2025, 1, 3)
    control = SimpleNamespace(
        fills=[
            (d1, "OPEN", "A", "BUY", 10, 100.0, 5.0, "0"),
            (d2, "OPEN", "B", "SELL", 5, 200.0, 7.0, "0"),
            (d2, "OPEN", "A", "BUY", 10, 100.0, 5.0, "0"),
        ]
    )
    arm = SimpleNamespace(
        fills=[
            (d1, "OPEN", "A", "BUY", 12, 100.0, 6.0, "0"),
            (d2, "OPEN", "C", "BUY", 2, 50.0, 1.0, "0"),
            (d2, "OPEN", "A", "BUY", 10, 100.0, 5.0, "0"),
        ]
    )
    result = exp.changed_fill_accounting(
        control, arm, retained_symbols={"A"}, displaced_symbols={"B"}
    )
    assert result["control_fill_count"] == 3
    assert result["arm_fill_count"] == 3
    assert result["extra_fills_in_arm"] == 2
    assert result["missing_fills_in_arm"] == 2
    assert result["changed_fill_events_symmetric_difference"] == 4
    assert result["modified_fill_keys"] == 1
    assert result["changed_fill_days"] == 2
    assert result["incremental_buy_notional_inr"] == pytest.approx(
        (12 * 100.0 + 2 * 50.0 + 10 * 100.0) - (10 * 100.0 + 10 * 100.0)
    )
    assert result["incremental_sell_notional_inr"] == pytest.approx(-5 * 200.0)
    assert result["incremental_fees_inr"] == pytest.approx((6 + 1 + 5) - (5 + 7 + 5))
    assert result["retained_symbol_control_fills"] == 2
    assert result["retained_symbol_arm_fills"] == 2


def test_invariant_checker_flags_leverage_count_weight_and_sum_violations() -> None:
    def replay(weights: dict[str, float]) -> SimpleNamespace:
        return SimpleNamespace(
            review_targets=[
                {
                    "day": date(2025, 1, 2),
                    "target_weights": weights,
                }
            ],
            budget=object(),
            terminal={},
            execution=object(),
        )

    stats = exp.new_rule_stats()
    stats["transform_invariant_checks"] = 1
    stats["weight_sum_checks"] = 1
    stats["retained_events"] = 1
    stats["retained_symbols"].add("A")
    stats["events"].append(
        {
            "day": date(2025, 1, 2),
            "retained": "A",
            "displaced": "B",
        }
    )
    metrics = {"maximum_invested_pct": 99.9, "minimum_cash_inr": 0.0}
    base = {"A": 0.10, "B": 0.10}
    ok = exp.check_invariants(replay(base), replay(base), metrics, stats)
    assert ok["passed"] is True
    assert ok["violations"] == []
    assert ok["max_target_weight"] == pytest.approx(0.10)
    assert ok["max_target_names"] == 2
    downstream = exp.check_invariants(
        replay(base),
        replay({"A": 0.10, "B": 0.10, "C": 0.05}),
        metrics,
        stats,
    )
    assert downstream["passed"] is True
    assert downstream["downstream_target_symbol_set_differences"] == 1
    missing_checks = copy.deepcopy(stats)
    missing_checks["transform_invariant_checks"] = 0
    missing = exp.check_invariants(replay(base), replay(base), metrics, missing_checks)
    assert "transform_invariant_check_count_mismatch" in missing["violations"]
    transform_violation = copy.deepcopy(stats)
    transform_violation["transform_violations"] = ["2025-01-02"]
    violation = exp.check_invariants(
        replay(base), replay(base), metrics, transform_violation
    )
    assert "transform_invariant_violation" in violation["violations"]
    weight_sum = copy.deepcopy(stats)
    weight_sum["weight_sum_violations"] = ["2025-01-02"]
    sum_result = exp.check_invariants(replay(base), replay(base), metrics, weight_sum)
    assert "transform_weight_sum_violation" in sum_result["violations"]
    too_heavy = exp.check_invariants(
        replay(base),
        replay({"A": 0.15, "B": 0.10}),
        metrics,
        stats,
    )
    assert "target_weight_out_of_bounds" in too_heavy["violations"]
    too_many = exp.check_invariants(
        replay(base),
        replay({f"S{i}": 0.05 for i in range(11)}),
        metrics,
        stats,
    )
    assert "target_name_limit_exceeded" in too_many["violations"]
    leveraged = exp.check_invariants(
        replay(base),
        replay(base),
        {"maximum_invested_pct": 100.5, "minimum_cash_inr": -1.0},
        stats,
    )
    assert "invested_exposure_above_100" in leveraged["violations"]
    assert "negative_cash" in leveraged["violations"]
    missing_fields = exp.check_invariants(
        SimpleNamespace(review_targets=replay(base).review_targets),
        SimpleNamespace(
            review_targets=replay(base).review_targets,
            budget=None,
            terminal=None,
            execution=None,
        ),
        metrics,
        stats,
    )
    assert "missing_budget" in missing_fields["violations"]


def _passing_metrics(cost_bps: int, *, arm: bool) -> dict[str, Any]:
    if not arm:
        base = 16.177030 if cost_bps == 25 else 14.213170
        return {
            "net_cagr_pct": base,
            "win_rate_pct": 46.74 if cost_bps == 25 else 44.93,
            "max_drawdown_pct": 26.07 if cost_bps == 25 else 27.34,
            "expectancy_per_trade_inr": 2700.0,
            "profit_factor": 1.6,
            "fees_inr": 846_000.0,
            "turnover_inr": 435_000_000.0,
            "worst_day_return_pct": -9.5,
            "cvar_95_daily_pct": -2.8,
            "largest_losing_trade_inr": -160_000.0,
            "reconciliation": {
                "monthly_matches_ending_equity": True,
                "annual_matches_ending_equity": True,
            },
        }
    base = 16.177030 if cost_bps == 25 else 14.213170
    return {
        "net_cagr_pct": base + 1.50,
        "win_rate_pct": (46.74 if cost_bps == 25 else 44.93) + 0.50,
        "max_drawdown_pct": 24.50,
        "expectancy_per_trade_inr": 2800.0,
        "profit_factor": 1.7,
        "fees_inr": 900_000.0,
        "turnover_inr": 480_000_000.0,
        "worst_day_return_pct": -9.6,
        "cvar_95_daily_pct": -2.9,
        "largest_losing_trade_inr": -170_000.0,
        "reconciliation": {
            "monthly_matches_ending_equity": True,
            "annual_matches_ending_equity": True,
        },
    }


def _gate_inputs() -> dict[str, Any]:
    control = {str(c): _passing_metrics(c, arm=False) for c in (25, 50)}
    arm = {str(c): _passing_metrics(c, arm=True) for c in (25, 50)}
    activity = {
        str(c): {
            "changed_review_days": 150,
            "changed_days_2015_2020": 60,
            "changed_days_2021_2026": 90,
            "distinct_retained_issuers": 35,
        }
        for c in (25, 50)
    }
    invariants = dict.fromkeys(("25", "50"), {"passed": True})
    splits = {
        str(c): {
            name: {
                "arm_net_cagr_pct": 5.0,
                "control_net_cagr_pct": 4.0,
                "net_cagr_delta_pp": 1.0,
            }
            for name in ("2015_2020", "2021_2026", "ex_2021")
        }
        for c in (25, 50)
    }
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
    inputs = _gate_inputs()
    result = exp.evaluate_gates(**inputs)
    assert result["outcome"] == "BEATS_CANDIDATE"
    assert result["failed_gates"] == []
    assert all(result["gate_booleans"].values())
    boundary = copy.deepcopy(inputs)
    for cost in ("25", "50"):
        boundary["control_by_cost"][cost]["net_cagr_pct"] = 16.0
        boundary["arm_by_cost"][cost]["net_cagr_pct"] = 17.0
    assert exp.evaluate_gates(**boundary)["outcome"] == "BEATS_CANDIDATE"
    win_route = copy.deepcopy(inputs)
    for cost in ("25", "50"):
        win_route["arm_by_cost"][cost]["net_cagr_pct"] = win_route["control_by_cost"][
            cost
        ]["net_cagr_pct"]
        win_route["arm_by_cost"][cost]["win_rate_pct"] = (
            win_route["control_by_cost"][cost]["win_rate_pct"] + 1.00
        )
        for row in win_route["split_deltas_by_cost"][cost].values():
            row["arm_net_cagr_pct"] = row["control_net_cagr_pct"]
            row["net_cagr_delta_pp"] = 0.0
    assert exp.evaluate_gates(**win_route)["outcome"] == "BEATS_CANDIDATE"
    edge = copy.deepcopy(inputs)
    for cost in ("25", "50"):
        edge["arm_by_cost"][cost]["net_cagr_pct"] = (
            edge["control_by_cost"][cost]["net_cagr_pct"] - 1.00
        )
        edge["arm_by_cost"][cost]["win_rate_pct"] = (
            edge["control_by_cost"][cost]["win_rate_pct"] - 1.00
        )
    edge_result = exp.evaluate_gates(**edge)
    assert edge_result["gate_booleans"]["G5_NO_MATERIAL_REGRESSION"] is True
    assert edge_result["gate_booleans"]["G4_MATERIAL_IMPROVEMENT"] is False
    assert edge_result["outcome"] == "REJECTED"


def _assert_rejected(mutator: Any, gate: str) -> None:
    inputs = _gate_inputs()
    mutator(inputs)
    result = exp.evaluate_gates(**inputs)
    assert result["gate_booleans"][gate] is False
    assert gate in result["failed_gates"]
    assert result["outcome"] == "REJECTED"


def test_each_hard_gate_triggers_rejection() -> None:  # noqa: C901 - explicit gate matrix
    def dd_fail(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["25"]["max_drawdown_pct"] = 25.001

    _assert_rejected(dd_fail, "G3_DRAWDOWN_CEILING")

    def dd_worse_control(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["25"]["max_drawdown_pct"] = 26.5

    _assert_rejected(dd_worse_control, "G3_DRAWDOWN_CEILING")

    def material_fail(i: dict[str, Any]) -> None:
        for cost in ("25", "50"):
            i["arm_by_cost"][cost]["net_cagr_pct"] = (
                i["control_by_cost"][cost]["net_cagr_pct"] + 0.99
            )
            i["arm_by_cost"][cost]["win_rate_pct"] = (
                i["control_by_cost"][cost]["win_rate_pct"] + 0.99
            )

    _assert_rejected(material_fail, "G4_MATERIAL_IMPROVEMENT")

    def regression_fail(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["50"]["win_rate_pct"] = (
            i["control_by_cost"]["50"]["win_rate_pct"] - 1.001
        )

    _assert_rejected(regression_fail, "G5_NO_MATERIAL_REGRESSION")

    def split_fail(i: dict[str, Any]) -> None:
        i["split_deltas_by_cost"]["25"]["ex_2021"]["net_cagr_delta_pp"] = -0.01

    _assert_rejected(split_fail, "G6_SPLITS")

    def split_negative_arm(i: dict[str, Any]) -> None:
        i["split_deltas_by_cost"]["50"]["2021_2026"]["arm_net_cagr_pct"] = 0.0

    _assert_rejected(split_negative_arm, "G6_SPLITS")

    def tail_fail(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["25"]["cvar_95_daily_pct"] = -3.301

    _assert_rejected(tail_fail, "G7_EXPECTANCY_AND_TAIL")

    def expectancy_fail(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["25"]["expectancy_per_trade_inr"] = 0.0

    _assert_rejected(expectancy_fail, "G7_EXPECTANCY_AND_TAIL")

    def largest_loss_fail(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["25"]["largest_losing_trade_inr"] = -180_000.0

    _assert_rejected(largest_loss_fail, "G7_EXPECTANCY_AND_TAIL")

    def fee_fail(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["50"]["fees_inr"] = (
            i["control_by_cost"]["50"]["fees_inr"] * 1.1001
        )

    _assert_rejected(fee_fail, "G8_TURNOVER_FEE_STRESS")

    def turnover_fail(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["25"]["turnover_inr"] = (
            i["control_by_cost"]["25"]["turnover_inr"] * 1.2501
        )

    _assert_rejected(turnover_fail, "G8_TURNOVER_FEE_STRESS")

    def recon_fail(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["25"]["reconciliation"]["monthly_matches_ending_equity"] = (
            False
        )

    _assert_rejected(recon_fail, "G8_TURNOVER_FEE_STRESS")


def test_sample_floor_and_blocker_gates_return_insufficient() -> None:
    for key, value in (
        ("changed_review_days", 99),
        ("changed_days_2015_2020", 29),
        ("changed_days_2021_2026", 29),
        ("distinct_retained_issuers", 19),
    ):
        inputs = _gate_inputs()
        inputs["activity_by_cost"]["50"][key] = value
        result = exp.evaluate_gates(**inputs)
        assert result["gate_booleans"]["G1_SAMPLE_FLOOR"] is False
        assert result["outcome"] == "INSUFFICIENT_EVIDENCE"
    for key in ("parity_ok", "causality_ok"):
        inputs = _gate_inputs()
        inputs[key] = False
        result = exp.evaluate_gates(**inputs)
        assert result["outcome"] == "INSUFFICIENT_EVIDENCE"
    inputs = _gate_inputs()
    inputs["invariants_by_cost"]["25"]["passed"] = False
    result = exp.evaluate_gates(**inputs)
    assert result["gate_booleans"]["G2_NO_LEVERAGE_INVARIANTS"] is False
    assert result["outcome"] == "INSUFFICIENT_EVIDENCE"


def test_exposure_matched_diagnostic_formula() -> None:
    days = [date(2025, 1, 1), date(2025, 1, 2)]
    curve = [100.0, 110.0, 99.0]
    diag = exp.exposure_matched_diagnostic(
        curve,
        days,
        control_mean_exposure_pct=50.0,
        arm_mean_exposure_pct=60.0,
        control_cagr_pct=0.0,
        arm_cagr_pct=0.0,
    )
    assert diag["status"] == "DIAGNOSTIC_ONLY"
    assert diag["exposure_scale_k"] == pytest.approx(1.2)
    scaled = [100.0, 100.0 * (1 + 1.2 * 0.10), 112.0 * (1 + 1.2 * -0.10)]
    assert diag["scaled_control_cagr_pct"] == pytest.approx(
        allocation.cagr_pct(scaled, days)
    )
    assert diag["scaled_control_max_drawdown_pct"] == pytest.approx(
        allocation.max_drawdown_pct(scaled)
    )
    assert (
        exp.exposure_matched_diagnostic(
            curve,
            days,
            control_mean_exposure_pct=0.0,
            arm_mean_exposure_pct=50.0,
            control_cagr_pct=0.0,
            arm_cagr_pct=0.0,
        )["status"]
        == "UNAVAILABLE"
    )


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
        "run_novol25_replay_with_transform",
        lambda *args, **kwargs: (fake_replay, None),
    )
    payload = exp.run_experiment(tmp_path)
    assert payload["outcome"] == "INSUFFICIENT_EVIDENCE"
    assert payload["status"] == "INSUFFICIENT_EVIDENCE"
    assert payload["failed_gates"] == ["G0_CONTROL_PARITY"]
    assert "results" not in payload
    assert payload["control_parity"]["passed"] is False
    assert payload["read_only"]["wrote_to_data_root"] is False
    # Control parity verifier itself fails on a mismatch.
    parity = exp.verify_control_hashes(context, fake_replay, 25)
    assert parity["passed"] is False
    assert parity["checks"] == {
        "nav_sha256": False,
        "fills_sha256": False,
    }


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
    refinalized = exp._finalize_payload(dict(finalized))
    assert refinalized["payload_sha256"] == finalized["payload_sha256"]
    minimal = {
        "experiment_id": "WIN-EXT-01",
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
        "rule": {"id": "WIN-EXT-01", "spec": {"version": "v1"}, "spec_sha256": "0"},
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
    assert "WIN-EXT-01" in report
    # CLI fail-closed sanitized error does not write into a missing data root.
    missing_root = Path("/secret/root")
    code = exp.main(["--data-root", str(missing_root)])
    assert code == 2


def test_sequential_sleeve_fill_ledger_tracks_all_four_sleeves_without_starvation() -> (
    None
):
    days = _days(150)
    index = {day: i for i, day in enumerate(days)}
    closes = _standard_closes()
    opens = list(closes)
    opens[100] = 100.0
    context = _context(
        {
            "A": closes,
            "C": closes,
            "B": closes,
            "D": closes,
            "N": [50.0] * 150,
        },
        opens_by_symbol={
            "A": opens,
            "C": opens,
            "B": opens,
            "D": opens,
            "N": [50.0] * 150,
        },
    )
    # Reviewer probe: a prior sleeve's leftover future fill sits before a
    # later sleeve's earlier fill in the shared sequential-sleeve list.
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
    assert state_day2["anchor"] == 90.0
    probe.consume_until(probe_fills, days[8], context, index, sleeve="10")
    state_day8 = probe.state_for("10", "C")
    assert state_day8 is not None
    assert state_day8["status"] == "valid"
    assert probe.processed_fills["10"] == 1
    # Full four-sleeve sequential block order with post-last-review leftover
    # fills from each prior sleeve before the next sleeve's earlier buys.
    fills = [
        (days[100], "OPEN", "A", "BUY", 100, 100.0, 0.0, "0"),
        (days[140], "OPEN", "A", "SELL", 100, 130.0, 0.0, "0"),
        (days[100], "OPEN", "B", "BUY", 100, 100.0, 0.0, "5"),
        (days[141], "OPEN", "B", "SELL", 100, 130.0, 0.0, "5"),
        (days[100], "OPEN", "C", "BUY", 100, 100.0, 0.0, "10"),
        (days[142], "OPEN", "C", "SELL", 100, 130.0, 0.0, "10"),
        (days[100], "OPEN", "D", "BUY", 100, 100.0, 0.0, "15"),
        (days[143], "OPEN", "D", "SELL", 100, 130.0, 0.0, "15"),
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
    # Integration through the frozen rule for all four sleeves at their own
    # rotating review days (120/121/122/123 -> phases 0/5/10/15).
    schedule = _schedule(days)
    assert [schedule[days[120 + i]] for i in range(4)] == ["0", "5", "10", "15"]
    integration_tracker = exp.EpisodeTracker(PHASES)
    integration_stats = exp.new_rule_stats()
    for offset, (_sleeve, symbol) in enumerate(zip(PHASES, "ABCD", strict=True)):
        target_day = days[120 + offset]
        result = exp.apply_winner_extension(
            {"N": 0.10},
            {symbol: 100},
            target_day,
            context,
            index,
            {i: [symbol, "N"] for i in range(150)},
            schedule,
            integration_tracker,
            fills,
            integration_stats,
        )
        assert result == {symbol: 0.10}
    assert integration_stats["retained_events"] == 4
    assert integration_stats["changed_review_days"] == 4
    assert dict(integration_tracker.processed_fills) == {
        "0": 1,
        "5": 1,
        "10": 1,
        "15": 1,
    }
    # Leftover rows are reachable once that sleeve's own later review day is
    # processed; no stale other-sleeve row blocks its own cursor.
    for sleeve, symbol in zip(PHASES, "ABCD", strict=True):
        assert (
            tracker.consume_until(fills, days[-1], context, index, sleeve=sleeve)
            is False
        )
        state_after = tracker.state_for(sleeve, symbol)
        assert state_after is not None
        assert state_after["status"] is None
    assert dict(tracker.processed_fills) == {"0": 2, "5": 2, "10": 2, "15": 2}


def test_transfer_between_review_dates_blocks_episode_and_fresh_anchor() -> None:
    days = _days(150)
    index = {day: i for i, day in enumerate(days)}
    schedule = _schedule(days)
    target_day = days[122]
    transfer_day = days[121]
    assert schedule[transfer_day] == "5"
    assert schedule[target_day] == "10"
    closes = _standard_closes()
    opens = list(closes)
    opens[100] = 100.0
    opens[122] = 100.0
    opens[130] = 100.0
    context = _context(
        {"A": closes, "NEW": closes, "N": [50.0] * 150},
        opens_by_symbol={
            "A": opens,
            "NEW": opens,
            "N": [50.0] * 150,
        },
        transfers={transfer_day: {"A": "NEW"}},
    )
    fills = [
        (days[100], "OPEN", "A", "BUY", 100, 100.0, 0.0, "10"),
        (days[122], "OPEN", "NEW", "BUY", 50, 100.0, 0.0, "10"),
    ]
    tracker = exp.EpisodeTracker(PHASES)
    stats = exp.new_rule_stats()
    result = exp.apply_winner_extension(
        {"N": 0.10},
        {"NEW": 50},
        target_day,
        context,
        index,
        {i: ["NEW", "N"] for i in range(150)},
        schedule,
        tracker,
        fills,
        stats,
    )
    assert result == {"N": 0.10}
    assert stats["anchor_unavailable"] == 1
    assert stats["retained_events"] == 0
    state = tracker.state_for("10", "NEW")
    assert state is not None
    assert state["status"] == "transfer_blocked"
    assert tracker.processed_transfer_days["10"] == 1
    assert tracker.processed_fills["10"] == 2
    # A later flat-book review clears the transfer block; only then can a new
    # post-transfer BUY start a fresh valid episode.
    flat_result = exp.apply_winner_extension(
        {"N": 0.10},
        {},
        days[126],
        context,
        index,
        {i: ["NEW", "N"] for i in range(150)},
        schedule,
        tracker,
        fills,
        stats,
    )
    assert flat_result == {"N": 0.10}
    cleared = tracker.state_for("10", "NEW")
    assert cleared is not None
    assert cleared["status"] is None
    fills.append((days[130], "OPEN", "NEW", "BUY", 50, 100.0, 0.0, "10"))
    fresh_result = exp.apply_winner_extension(
        {"N": 0.10},
        {"NEW": 50},
        days[134],
        context,
        index,
        {i: ["NEW", "N"] for i in range(150)},
        schedule,
        tracker,
        fills,
        stats,
    )
    assert fresh_result == {"NEW": 0.10}
    fresh = tracker.state_for("10", "NEW")
    assert fresh is not None
    assert fresh["status"] == "valid"
    assert fresh["entry_day"] == days[130]
    assert fresh["anchor"] == 100.0


def test_malformed_transfer_evidence_fails_closed_and_preserves_prior_resets() -> None:
    days = _days(150)
    index = {day: i for i, day in enumerate(days)}
    schedule = _schedule(days)
    target_day = days[122]
    closes = _standard_closes()
    opens = list(closes)
    opens[100] = 100.0
    context = _context(
        {"A": closes, "B": closes, "N": [50.0] * 150},
        opens_by_symbol={
            "A": opens,
            "B": opens,
            "N": [50.0] * 150,
        },
        transfers={days[110]: {"A": "B"}, days[121]: {"OLD": 123}},
    )
    fills = [(days[100], "OPEN", "A", "BUY", 100, 100.0, 0.0, "10")]
    tracker = exp.EpisodeTracker(PHASES)
    stats = exp.new_rule_stats()
    result = exp.apply_winner_extension(
        {"N": 0.10},
        {"B": 50},
        target_day,
        context,
        index,
        {i: ["B", "N"] for i in range(150)},
        schedule,
        tracker,
        fills,
        stats,
    )
    assert result == {"N": 0.10}
    assert stats["skipped_event_malformed"] == 1
    assert stats["anchor_unavailable"] == 0
    valid_state = tracker.state_for("10", "B")
    assert valid_state is not None
    assert valid_state["status"] == "transfer_blocked"
    assert tracker.processed_transfer_days["10"] == 1
    # Malformed evidence stays fail-closed on later reviews too.
    later = exp.apply_winner_extension(
        {"N": 0.10},
        {"B": 50},
        days[126],
        context,
        index,
        {i: ["B", "N"] for i in range(150)},
        schedule,
        tracker,
        fills,
        stats,
    )
    assert later == {"N": 0.10}
    assert stats["skipped_event_malformed"] == 2
    # Whole malformed transfers container fails closed as well.
    bad_context = _context(
        {"A": closes, "N": [50.0] * 150},
        opens_by_symbol={"A": opens, "N": [50.0] * 150},
        transfers=["malformed"],
    )
    bad_tracker = exp.EpisodeTracker(PHASES)
    bad_stats = exp.new_rule_stats()
    bad_result = exp.apply_winner_extension(
        {"N": 0.10},
        {"A": 100},
        target_day,
        bad_context,
        index,
        {i: ["A", "N"] for i in range(150)},
        schedule,
        bad_tracker,
        fills,
        bad_stats,
    )
    assert bad_result == {"N": 0.10}
    assert bad_stats["skipped_event_malformed"] == 1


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
