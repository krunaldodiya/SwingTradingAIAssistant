"""Synthetic tests for the pre-registered WIN-RATCHET-01 profit-ratchet rule."""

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
import profit_ratchet_experiment as exp  # noqa: E402
import rotation_allocations as allocation  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "research" / "rotation_challenger" / "profit_ratchet_experiment.py"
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
    regimes: Any = None,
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
        regime_map: Any = dict.fromkeys(context_days, ("rally", 10, 10, 1.0))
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


def _profile(
    count: int = 150,
    *,
    entry_idx: int = 100,
    peak_start: int = 105,
    peak_end: int = 109,
    peak: float = 132.0,
    final: float = 115.0,
    anchor_open: float = 100.0,
) -> tuple[list[float], list[float]]:
    closes = [90.0] * count
    for i in range(entry_idx, count):
        if i < peak_start:
            closes[i] = min(125.0, peak)
        elif i <= peak_end:
            closes[i] = peak
        else:
            closes[i] = final
    opens = list(closes)
    if 0 <= entry_idx < count:
        opens[entry_idx] = anchor_open
    return closes, opens


def _standard_context(**kwargs: Any) -> SimpleNamespace:
    closes, opens = _profile()
    return _context(
        {"A": closes, "N": [50.0] * 150},
        opens_by_symbol={"A": opens, "N": [50.0] * 150},
        **kwargs,
    )


def _standard_fills(
    entry_day: date | None = None, *, sleeve: str = "0"
) -> list[tuple[Any, ...]]:
    day = entry_day or _days(150)[100]
    return [(day, "OPEN", "A", "BUY", 100, 100.0, 0.0, sleeve)]


def _apply(
    context: Any,
    base: Mapping[str, float],
    book: Mapping[str, int],
    day: date,
    *,
    fills: list[tuple[Any, ...]] | None = None,
    schedule: Mapping[date, str] | None = None,
    tracker: exp.EpisodeTracker | None = None,
    stats: dict[str, Any] | None = None,
) -> tuple[dict[str, float], dict[str, Any], exp.EpisodeTracker]:
    days = list(context.days)
    index = {value: i for i, value in enumerate(days)}
    schedule_map = schedule or _schedule(days)
    rule_stats = stats if stats is not None else exp.new_rule_stats()
    episode_tracker = tracker or exp.EpisodeTracker(PHASES)
    result = exp.apply_profit_ratchet(
        base,
        book,
        day,
        context,
        index,
        schedule_map,
        episode_tracker,
        fills if fills is not None else _standard_fills(),
        rule_stats,
    )
    return result, rule_stats, episode_tracker


def test_frozen_constants_and_rule_spec_match_preregistration() -> None:
    assert exp.SCHEMA == "profit-ratchet-experiment@v1"
    assert exp.EXPERIMENT_ID == "WIN-RATCHET-01"
    assert exp.RULE_VERSION == "profit-ratchet-rule@v1"
    assert exp.PRD_COMMIT == "78da0399b03dd5003ee4335c8c5581e800412c56"
    assert exp.BASELINE_REVISION == "0c95565e32635a94c388812380924bc30df1c6cf"
    assert exp.PEAK_GAIN_THRESHOLD == 0.25
    assert exp.GIVEBACK_FRACTION == 0.50
    assert exp.MAX_TARGET_WEIGHT == 0.10
    assert exp.MAX_TARGET_NAMES == 10
    assert frozenset({"sideways", "rally"}) == exp.RATCHET_REGIMES
    assert exp.RULE_SPEC["peak_gain_threshold"] == 0.25
    assert exp.RULE_SPEC["giveback_fraction"] == 0.5
    assert exp.RULE_SPEC["multiple_triggers_per_review"] is True
    assert date(2015, 1, 1) == exp.WINDOW_START
    assert date(2026, 12, 14) == exp.WINDOW_END
    assert exp.EXPECTED_SESSIONS == 2961
    assert exp.COST_LEVELS == (25, 50)
    assert exp.CONTROL_PROFILE == "NOVOL25_RETAIN"
    assert exp.SAMPLE_FLOOR == {
        "changed_review_days": 100,
        "changed_days_2015_2020": 30,
        "changed_days_2021_2026": 30,
        "distinct_exited_issuers": 20,
    }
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


def test_standard_ratchet_removes_triggering_held_target_only() -> None:
    days = _days(150)
    target = days[120]
    context = _standard_context()
    base = {"A": 0.10, "N": 0.10}
    result, stats, _ = _apply(context, base, {"A": 100}, target)
    assert result == {"N": 0.10}
    assert list(result) == ["N"]
    assert base == {"A": 0.10, "N": 0.10}
    assert sum(result.values()) < sum(base.values())
    assert stats["reviews"] == 1
    assert stats["changed_review_days"] == 1
    assert stats["exit_events"] == 1
    assert stats["exited_symbol_days"] == 1
    assert stats["exited_symbols"] == {"A"}
    assert len(stats["exited_issuers"]) == 1
    assert stats["exited_weight_sum"] == pytest.approx(0.10)
    assert stats["held_target_symbol_days"] == 1
    assert len(stats["events"]) == 1
    event = stats["events"][0]
    assert event["symbol"] == "A"
    assert event["sleeve"] == "0"
    assert event["anchor"] == pytest.approx(100.0)
    assert event["mfe"] == pytest.approx(0.32)
    assert event["floor"] == pytest.approx(100.0 * (1.0 + 0.5 * 0.32))
    assert event["close"] == pytest.approx(115.0)
    summary = exp.summarize_rule_stats(stats)
    assert summary["distinct_exited_symbols"] == 1
    assert summary["distinct_exited_issuers"] == 1
    assert summary["exited_events_by_year"] == {"2025": 1}
    assert summary["exited_events_by_half"] == {"2015_2020": 0, "2021_2026": 1}
    assert sum(summary["exited_events_by_issuer"].values()) == 1
    assert summary["changed_days_2021_2026"] == 1
    assert summary["changed_days_2015_2020"] == 0
    # A held symbol absent from B is untouched; a symbol not held is not a candidate.
    result_other, stats_other, _ = _apply(
        context,
        {"N": 0.10},
        {"A": 100, "K": 50},
        target,
    )
    assert result_other == {"N": 0.10}
    assert stats_other["exit_events"] == 0
    assert stats_other["held_target_symbol_days"] == 0


def test_peak_gain_threshold_exact_inclusive_and_below() -> None:
    days = _days(150)
    target = days[120]
    exact_closes, exact_opens = _profile(peak=125.0, final=112.5)
    exact_context = _context(
        {"A": exact_closes, "N": [50.0] * 150},
        opens_by_symbol={"A": exact_opens, "N": [50.0] * 150},
    )
    exact_result, exact_stats, _ = _apply(
        exact_context, {"A": 0.10, "N": 0.10}, {"A": 100}, target
    )
    assert 125.0 / 100.0 - 1.0 == 0.25
    assert exact_stats["events"][0]["mfe"] == pytest.approx(0.25)
    assert exact_result == {"N": 0.10}
    assert exact_stats["exit_events"] == 1
    assert exact_stats["mfe_failed"] == 0
    below_closes, below_opens = _profile(peak=124.999999, final=110.0)
    below_context = _context(
        {"A": below_closes, "N": [50.0] * 150},
        opens_by_symbol={"A": below_opens, "N": [50.0] * 150},
    )
    below_result, below_stats, _ = _apply(
        below_context, {"A": 0.10, "N": 0.10}, {"A": 100}, target
    )
    assert below_stats["events"] == []
    assert below_result == {"A": 0.10, "N": 0.10}
    assert below_stats["mfe_failed"] == 1
    assert below_stats["exit_events"] == 0
    assert below_stats["changed_review_days"] == 0


def test_giveback_boundary_exact_equality_and_one_ulp() -> None:
    days = _days(150)
    target = days[120]
    anchor = 100.0
    peak = 132.0
    mfe = peak / anchor - 1.0
    floor = anchor * (1.0 + 0.5 * mfe)
    above = math.nextafter(floor, math.inf)
    below = math.nextafter(floor, -math.inf)
    for final, should_trigger in ((floor, True), (below, True), (above, False)):
        closes, opens = _profile(peak=peak, final=final)
        context = _context(
            {"A": closes, "N": [50.0] * 150},
            opens_by_symbol={"A": opens, "N": [50.0] * 150},
        )
        result, stats, _ = _apply(context, {"A": 0.10, "N": 0.10}, {"A": 100}, target)
        if should_trigger:
            assert result == {"N": 0.10}
            assert stats["exit_events"] == 1
            assert stats["giveback_failed"] == 0
            assert stats["events"][0]["floor"] == floor
            assert stats["events"][0]["close"] == final
        else:
            assert final > floor
            assert result == {"A": 0.10, "N": 0.10}
            assert stats["exit_events"] == 0
            assert stats["giveback_failed"] == 1


def test_anchor_is_first_buy_adjusted_open_and_addon_does_not_reset() -> None:
    days = _days(150)
    target = days[120]
    closes, opens = _profile()
    opens[105] = 999.0
    context = _context(
        {"A": closes, "N": [50.0] * 150},
        opens_by_symbol={"A": opens, "N": [50.0] * 150},
    )
    fills = [
        (days[100], "OPEN", "A", "BUY", 100, 100.0, 0.0, "0"),
        (days[105], "OPEN", "A", "BUY", 25, 999.0, 0.0, "0"),
    ]
    result, stats, _ = _apply(
        context,
        {"A": 0.10, "N": 0.10},
        {"A": 125},
        target,
        fills=fills,
    )
    assert result == {"N": 0.10}
    assert stats["exit_events"] == 1
    event = stats["events"][0]
    assert event["anchor"] == pytest.approx(100.0)
    assert event["entry_day"] == days[100]
    # Using entry-day close (125) or addon open (999) as anchor would not qualify.
    assert event["mfe"] == pytest.approx(0.32)


def test_mfe_updates_on_new_peak() -> None:
    days = _days(150)
    target = days[120]
    # Peak 140 => MFE 0.40, floor 120; final 117.5 triggers.
    high_closes, high_opens = _profile(
        peak_start=106, peak_end=110, peak=140.0, final=117.5
    )
    high_context = _context(
        {"A": high_closes, "N": [50.0] * 150},
        opens_by_symbol={"A": high_opens, "N": [50.0] * 150},
    )
    high_result, high_stats, _ = _apply(
        high_context, {"A": 0.10, "N": 0.10}, {"A": 100}, target
    )
    assert high_result == {"N": 0.10}
    assert high_stats["events"][0]["mfe"] == pytest.approx(0.40)
    assert high_stats["exit_events"] == 1
    # With only peak 130 => MFE 0.30, floor 115; final 117.5 is above floor.
    low_closes, low_opens = _profile(
        peak_start=106, peak_end=110, peak=130.0, final=117.5
    )
    low_context = _context(
        {"A": low_closes, "N": [50.0] * 150},
        opens_by_symbol={"A": low_opens, "N": [50.0] * 150},
    )
    low_result, low_stats, _ = _apply(
        low_context, {"A": 0.10, "N": 0.10}, {"A": 100}, target
    )
    assert low_result == {"A": 0.10, "N": 0.10}
    assert low_stats["giveback_failed"] == 1
    assert low_stats["exit_events"] == 0


def test_regime_gates_leave_control_unchanged() -> None:
    days = _days(150)
    target = days[120]
    for label in ("sideways", "rally"):
        regimes = dict.fromkeys(days, ("rally", 10, 10, 1.0))
        regimes[target] = (label, 10, 10, 1.0)
        context = _standard_context(regimes=regimes)
        result, stats, _ = _apply(context, {"A": 0.10, "N": 0.10}, {"A": 100}, target)
        assert result == {"N": 0.10}
        assert stats["exit_events"] == 1
    for label, counter in (
        ("bear", "skipped_bear"),
        ("unknown", "skipped_unknown_regime"),
        (None, "skipped_unknown_regime"),
        ("weird", "skipped_other_regime"),
    ):
        regimes = dict.fromkeys(days, ("rally", 10, 10, 1.0))
        if label is None:
            regimes.pop(target)
        else:
            regimes[target] = (label, 10, 10, 1.0)
        context = _standard_context(regimes=regimes)
        result, stats, _ = _apply(context, {"A": 0.10, "N": 0.10}, {"A": 100}, target)
        assert result == {"A": 0.10, "N": 0.10}
        assert stats[counter] == 1
        assert stats["exit_events"] == 0
    context_bad = _standard_context(regimes=["malformed"])
    result_bad, stats_bad, _ = _apply(
        context_bad, {"A": 0.10, "N": 0.10}, {"A": 100}, target
    )
    assert result_bad == {"A": 0.10, "N": 0.10}
    assert stats_bad["skipped_unknown_regime"] == 1


def test_mandatory_events_never_overridden_and_malformed_fail_closed() -> None:
    days = _days(150)
    target = days[120]
    for kwargs in (
        {"actions": {target: {"A"}}},
        {"actions": {target: {"A": 0.25}}},
        {"locks": {target: {"A"}}},
        {"blocked": {target: {"A"}}},
        {"announced": {target: {"A"}}},
        {"transfers": {target: {"OLD": "A"}}},
        {"transfers": {target: {"A": "NEW"}}},
    ):
        context = _standard_context(**kwargs)
        result, stats, _ = _apply(context, {"A": 0.10, "N": 0.10}, {"A": 100}, target)
        assert result == {"A": 0.10, "N": 0.10}
        assert stats["skipped_event_symbol"] == 1
        assert stats["exit_events"] == 0
    for kwargs in (
        {"actions": ["malformed"]},
        {"actions": {target: [123]}},
        {"locks": {target: {"A": object()}}},
        {"transfers": {target: {"OLD": 123}}},
    ):
        context = _standard_context(**kwargs)
        result, stats, _ = _apply(context, {"A": 0.10, "N": 0.10}, {"A": 100}, target)
        assert result == {"A": 0.10, "N": 0.10}
        assert stats["skipped_event_malformed"] == 1
        assert stats["exit_events"] == 0
    # Event skip only affects that symbol; another held winner still ratchets.
    closes, opens = _profile()
    two_context = _context(
        {"A": closes, "B": closes, "N": [50.0] * 150},
        opens_by_symbol={"A": opens, "B": opens, "N": [50.0] * 150},
        actions={target: {"A"}},
    )
    fills = [
        (days[100], "OPEN", "A", "BUY", 50, 100.0, 0.0, "0"),
        (days[100], "OPEN", "B", "BUY", 50, 100.0, 0.0, "0"),
    ]
    result_two, stats_two, _ = _apply(
        two_context,
        {"A": 0.10, "B": 0.10, "N": 0.10},
        {"A": 50, "B": 50},
        target,
        fills=fills,
    )
    assert result_two == {"A": 0.10, "N": 0.10}
    assert stats_two["skipped_event_symbol"] == 1
    assert stats_two["exit_events"] == 1
    assert stats_two["events"][0]["symbol"] == "B"


def test_missing_history_uncertainty_and_anchor_fail_closed() -> None:
    days = _days(150)
    target = days[120]
    closes, opens = _profile()

    def build_symbol(**kwargs: Any) -> SimpleNamespace:
        return _context(
            {"A": closes, "B": closes, "N": [50.0] * 150},
            opens_by_symbol={"A": opens, "B": opens, "N": [50.0] * 150},
            **kwargs,
        )

    # No active episode (no fills) -> fail closed anchor unavailable.
    result, stats, _ = _apply(
        build_symbol(), {"A": 0.10, "N": 0.10}, {"A": 100}, target, fills=[]
    )
    assert result == {"A": 0.10, "N": 0.10}
    assert stats["anchor_unavailable"] == 1
    assert stats["exit_events"] == 0
    # Invalid anchor opens.
    for bad_open in (0.0, -5.0, float("nan"), float("inf")):
        bad_opens = list(opens)
        bad_opens[100] = bad_open
        context = _context(
            {"A": closes, "N": [50.0] * 150},
            opens_by_symbol={"A": bad_opens, "N": [50.0] * 150},
        )
        result_bad, stats_bad, _ = _apply(
            context, {"A": 0.10, "N": 0.10}, {"A": 100}, target
        )
        assert result_bad == {"A": 0.10, "N": 0.10}
        assert stats_bad["anchor_unavailable"] == 1
    # Missing series / missing entry bar.
    no_series = build_symbol()
    no_series.features[0].pop("A")
    result_ns, stats_ns, _ = _apply(
        no_series, {"A": 0.10, "N": 0.10}, {"A": 100}, target
    )
    assert result_ns == {"A": 0.10, "N": 0.10}
    assert stats_ns["anchor_unavailable"] == 1
    # Missing/misaligned/non-finite/non-positive bars in episode span.
    for mutation in ("missing", "misaligned", "zero_close", "nan_close", "zero_high"):
        context = build_symbol()
        if mutation == "missing":
            context.features[0]["A"].bars.pop(105)
            context.features[0]["A"].date_to_idx = {
                day: i
                for i, day in enumerate(
                    [bar.session for bar in context.features[0]["A"].bars]
                )
            }
        elif mutation == "misaligned":
            context.features[0]["A"].bars[105].session = days[105] + timedelta(days=1)
        elif mutation == "zero_close":
            context.features[0]["A"].bars[105].close = 0.0
        elif mutation == "nan_close":
            context.features[0]["A"].bars[105].close = float("nan")
        else:
            context.features[0]["A"].bars[105].high = 0.0
        result_m, stats_m, _ = _apply(
            context, {"A": 0.10, "N": 0.10}, {"A": 100}, target
        )
        assert result_m == {"A": 0.10, "N": 0.10}
        assert stats_m["episode_history_unavailable"] == 1
        assert stats_m["exit_events"] == 0
    # Unresolved corporate-action uncertainty in entry..t span.
    context_unc = build_symbol(panel_kind="corrected", uncertain={days[105]: {"A"}})
    result_unc, stats_unc, _ = _apply(
        context_unc, {"A": 0.10, "N": 0.10}, {"A": 100}, target
    )
    assert result_unc == {"A": 0.10, "N": 0.10}
    assert stats_unc["episode_history_unavailable"] == 1
    # Uncertainty outside the needed span does not block the ratchet.
    context_other_unc = build_symbol(
        panel_kind="corrected", uncertain={days[10]: {"A"}}
    )
    result_other, stats_other, _ = _apply(
        context_other_unc, {"A": 0.10, "N": 0.10}, {"A": 100}, target
    )
    assert result_other == {"N": 0.10}
    assert stats_other["exit_events"] == 1
    # Malformed corrected context and malformed uncertainty evidence fail closed.
    context_malformed = build_symbol(panel_kind="corrected")
    context_malformed.corrected_ctx = {"inputs": ()}
    result_mal, stats_mal, _ = _apply(
        context_malformed, {"A": 0.10, "N": 0.10}, {"A": 100}, target
    )
    assert result_mal == {"A": 0.10, "N": 0.10}
    assert stats_mal["skipped_malformed_context"] == 1
    context_bad_unc = build_symbol(
        panel_kind="corrected", uncertain={days[105]: object()}
    )
    result_bu, stats_bu, _ = _apply(
        context_bad_unc, {"A": 0.10, "N": 0.10}, {"A": 100}, target
    )
    assert result_bu == {"A": 0.10, "N": 0.10}
    assert stats_bu["skipped_malformed_context"] == 1
    # One bad-history symbol fails closed while another valid one still triggers.
    context_two = build_symbol()
    context_two.features[0]["B"].bars[105].high = 0.0
    fills = [
        (days[100], "OPEN", "A", "BUY", 50, 100.0, 0.0, "0"),
        (days[100], "OPEN", "B", "BUY", 50, 100.0, 0.0, "0"),
    ]
    result_two, stats_two, _ = _apply(
        context_two,
        {"A": 0.10, "B": 0.10, "N": 0.10},
        {"A": 50, "B": 50},
        target,
        fills=fills,
    )
    assert result_two == {"B": 0.10, "N": 0.10}
    assert stats_two["episode_history_unavailable"] == 1
    assert stats_two["exit_events"] == 1
    assert stats_two["events"][0]["symbol"] == "A"


def test_episode_tracker_addon_reset_and_zero_book() -> None:
    days = _days(150)
    closes = [100.0] * 150
    opens = list(closes)
    opens[105] = 120.0
    opens[115] = 200.0
    context = _context({"A": closes}, opens_by_symbol={"A": opens})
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
    assert state_addon["entry_day"] == days[100]
    assert state_addon["anchor"] == 100.0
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
    # Book-zero review reset clears stale episode state.
    tracker.reset_sleeve_against_book("0", {"A": 0})
    cleared = tracker.state_for("0", "A")
    assert cleared is not None
    assert cleared["status"] is None
    # Future fill after decision day is never read.
    future_tracker = exp.EpisodeTracker(PHASES)
    future_fills = [
        (days[100], "OPEN", "A", "BUY", 10, 100.0, 0.0, "0"),
        (days[130], "OPEN", "A", "SELL", 10, 100.0, 0.0, "0"),
    ]
    future_tracker.consume_until(future_fills, days[120], context, index, sleeve="0")
    assert future_tracker.processed_fills["0"] == 1
    assert future_tracker.state_for("0", "A")["status"] == "valid"


def test_transfer_between_review_dates_blocks_episode_and_fresh_anchor() -> None:
    days = _days(150)
    index = {day: i for i, day in enumerate(days)}
    schedule = _schedule(days)
    target_day = days[122]
    transfer_day = days[121]
    assert schedule[transfer_day] == "5"
    assert schedule[target_day] == "10"
    new_closes = [90.0] * 150
    new_closes[130] = 125.0
    new_closes[131] = 132.0
    new_closes[132] = 132.0
    new_closes[133] = 115.0
    new_closes[134] = 115.0
    new_opens = list(new_closes)
    new_opens[130] = 100.0
    a_closes = [90.0] * 150
    a_opens = list(a_closes)
    context = _context(
        {"A": a_closes, "NEW": new_closes, "N": [50.0] * 150},
        opens_by_symbol={
            "A": a_opens,
            "NEW": new_opens,
            "N": [50.0] * 150,
        },
        transfers={transfer_day: {"A": "NEW"}},
    )
    fills = [
        (days[100], "OPEN", "A", "BUY", 100, 90.0, 0.0, "10"),
        (days[122], "OPEN", "NEW", "BUY", 50, 125.0, 0.0, "10"),
    ]
    tracker = exp.EpisodeTracker(PHASES)
    stats = exp.new_rule_stats()
    result = exp.apply_profit_ratchet(
        {"NEW": 0.10, "N": 0.10},
        {"NEW": 50},
        target_day,
        context,
        index,
        schedule,
        tracker,
        fills,
        stats,
    )
    assert result == {"NEW": 0.10, "N": 0.10}
    assert stats["anchor_unavailable"] == 1
    assert stats["exit_events"] == 0
    state = tracker.state_for("10", "NEW")
    assert state is not None
    assert state["status"] == "transfer_blocked"
    assert tracker.processed_transfer_days["10"] == 1
    assert tracker.processed_fills["10"] == 2
    # A later flat-book review clears the transfer block.
    flat_result = exp.apply_profit_ratchet(
        {"NEW": 0.10, "N": 0.10},
        {},
        days[126],
        context,
        index,
        schedule,
        tracker,
        fills,
        stats,
    )
    assert flat_result == {"NEW": 0.10, "N": 0.10}
    cleared = tracker.state_for("10", "NEW")
    assert cleared is not None
    assert cleared["status"] is None
    # Only then can a post-transfer BUY start a fresh valid episode.
    fills.append((days[130], "OPEN", "NEW", "BUY", 50, 100.0, 0.0, "10"))
    fresh_result = exp.apply_profit_ratchet(
        {"NEW": 0.10, "N": 0.10},
        {"NEW": 50},
        days[134],
        context,
        index,
        schedule,
        tracker,
        fills,
        stats,
    )
    assert fresh_result == {"N": 0.10}
    assert stats["exit_events"] == 1
    fresh = tracker.state_for("10", "NEW")
    assert fresh is not None
    assert fresh["status"] == "valid"
    assert fresh["entry_day"] == days[130]
    assert fresh["anchor"] == 100.0
    fresh_event = stats["events"][-1]
    assert fresh_event["day"] == days[134]
    assert fresh_event["mfe"] == pytest.approx(0.32)


def test_malformed_transfer_evidence_fails_closed_and_preserves_prior_resets() -> None:
    days = _days(150)
    index = {day: i for i, day in enumerate(days)}
    schedule = _schedule(days)
    target_day = days[122]
    closes, opens = _profile()
    context = _context(
        {"A": closes, "B": closes, "N": [50.0] * 150},
        opens_by_symbol={"A": opens, "B": opens, "N": [50.0] * 150},
        transfers={days[110]: {"A": "B"}, days[121]: {"OLD": 123}},
    )
    fills = [(days[100], "OPEN", "A", "BUY", 100, 100.0, 0.0, "10")]
    tracker = exp.EpisodeTracker(PHASES)
    stats = exp.new_rule_stats()
    result = exp.apply_profit_ratchet(
        {"B": 0.10, "N": 0.10},
        {"B": 50},
        target_day,
        context,
        index,
        schedule,
        tracker,
        fills,
        stats,
    )
    assert result == {"B": 0.10, "N": 0.10}
    assert stats["skipped_event_malformed"] == 1
    assert stats["anchor_unavailable"] == 0
    valid_state = tracker.state_for("10", "B")
    assert valid_state is not None
    assert valid_state["status"] == "transfer_blocked"
    assert tracker.processed_transfer_days["10"] == 1
    # Malformed evidence stays fail-closed on later reviews too.
    later = exp.apply_profit_ratchet(
        {"B": 0.10, "N": 0.10},
        {"B": 50},
        days[126],
        context,
        index,
        schedule,
        tracker,
        fills,
        stats,
    )
    assert later == {"B": 0.10, "N": 0.10}
    assert stats["skipped_event_malformed"] == 2
    # Whole malformed transfers container fails closed as well.
    bad_context = _context(
        {"A": closes, "N": [50.0] * 150},
        opens_by_symbol={"A": opens, "N": [50.0] * 150},
        transfers=["malformed"],
    )
    bad_tracker = exp.EpisodeTracker(PHASES)
    bad_stats = exp.new_rule_stats()
    bad_result = exp.apply_profit_ratchet(
        {"A": 0.10, "N": 0.10},
        {"A": 100},
        target_day,
        bad_context,
        index,
        schedule,
        bad_tracker,
        fills,
        bad_stats,
    )
    assert bad_result == {"A": 0.10, "N": 0.10}
    assert bad_stats["skipped_event_malformed"] == 1


def test_multiple_triggers_deterministic_sorted_order_and_weights() -> None:
    days = _days(150)
    target = days[120]
    closes, opens = _profile()
    m_closes = [100.0] * 150
    m_opens = list(m_closes)
    context = _context(
        {
            "A": closes,
            "B": closes,
            "C": closes,
            "M": m_closes,
            "N": [50.0] * 150,
        },
        opens_by_symbol={
            "A": opens,
            "B": opens,
            "C": opens,
            "M": m_opens,
            "N": [50.0] * 150,
        },
    )
    fills = [
        (days[100], "OPEN", "A", "BUY", 100, 100.0, 0.0, "0"),
        (days[100], "OPEN", "B", "BUY", 100, 100.0, 0.0, "0"),
        (days[100], "OPEN", "C", "BUY", 100, 100.0, 0.0, "0"),
        (days[100], "OPEN", "M", "BUY", 100, 100.0, 0.0, "0"),
    ]
    base = {"M": 0.08, "C": 0.10, "A": 0.10, "N": 0.10, "B": 0.07}
    book = {"A": 100, "B": 100, "C": 100, "M": 100}
    result, stats, _ = _apply(context, base, book, target, fills=fills)
    assert result == {"M": 0.08, "N": 0.10}
    assert list(result) == ["M", "N"]
    assert [event["symbol"] for event in stats["events"]] == ["A", "B", "C"]
    assert stats["multi_trigger_days"] == 1
    assert stats["exit_events"] == 3
    assert stats["changed_review_days"] == 1
    assert stats["exited_weight_sum"] == pytest.approx(0.27)
    summary = exp.summarize_rule_stats(stats)
    assert summary["distinct_exited_symbols"] == 3
    assert summary["distinct_exited_issuers"] == 3
    assert summary["exited_events_by_year"] == {"2025": 3}
    # Deterministic repeat gives identical decision and summary.
    result2, stats2, _ = _apply(context, base, book, target, fills=fills)
    assert result2 == result
    assert exp.summarize_rule_stats(stats2) == summary


def test_review_wrapper_and_transform_invariant_validation() -> None:
    days = _days(150)
    target = days[120]
    context = _standard_context()
    calls: list[tuple[date, dict[str, int], dict[str, float]]] = []

    def base_review(
        day: date, book: dict[str, int], weights: dict[str, float]
    ) -> dict[str, float]:
        calls.append((day, dict(book), dict(weights)))
        return {"A": 0.10, "N": 0.10}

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
        _schedule(days),
        fills,
        tracker,
        stats,
    )
    result = review(target, {"A": 100}, {"A": 0.10, "N": 0.10})
    assert result == {"N": 0.10}
    assert len(calls) == 1
    assert review.counts == {"reviews": 7}
    assert review.record == {"reviews": 7}
    assert review.transform_stats is stats
    assert stats["transform_invariant_checks"] == 1
    assert stats["weight_sum_checks"] == 1
    for key in (
        "transform_violations",
        "weight_violations",
        "weight_sum_violations",
        "subset_violations",
        "weight_increase_violations",
        "order_violations",
        "removed_unheld_violations",
        "symbol_count_violations",
    ):
        assert stats[key] == []
    added = exp.new_rule_stats()
    exp._validate_transform_result(
        {"A": 0.10, "N": 0.10}, {"N": 0.10, "Z": 0.10}, target, added
    )
    assert added["subset_violations"]
    increased = exp.new_rule_stats()
    exp._validate_transform_result(
        {"A": 0.10, "N": 0.10}, {"A": 0.15, "N": 0.10}, target, increased
    )
    assert increased["weight_violations"]
    assert increased["weight_increase_violations"]
    assert increased["weight_sum_violations"]
    reordered = exp.new_rule_stats()
    exp._validate_transform_result(
        {"A": 0.10, "N": 0.10}, {"N": 0.10, "A": 0.10}, target, reordered
    )
    assert reordered["order_violations"]
    assert reordered["transform_violations"]
    unheld = exp.new_rule_stats()
    exp._validate_transform_result(
        {"A": 0.10, "N": 0.10},
        {"N": 0.10},
        target,
        unheld,
        book={"A": 0},
    )
    assert unheld["removed_unheld_violations"]
    too_many = exp.new_rule_stats()
    base = {f"S{i}": 0.09 for i in range(10)}
    result_many = dict(base)
    result_many["S10"] = 0.09
    exp._validate_transform_result(base, result_many, target, too_many)
    assert too_many["symbol_count_violations"]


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
    assert probe["decision"] == {"B": 0.1}
    days = _days(150)
    target = days[120]
    baseline = _standard_context()
    base_result, base_stats, _ = _apply(
        baseline, {"A": 0.10, "N": 0.10}, {"A": 100}, target
    )
    assert base_result == {"N": 0.10}
    perturbed = _standard_context()
    for i in range(121, 150):
        perturbed.features[0]["A"].bars[i].close = 1.0 + i
        perturbed.features[0]["A"].bars[i].open = 1.0 + i
        perturbed.features[0]["A"].bars[i].high = 1.0 + i
    perturbed.regimes = dict.fromkeys(
        days[:121], ("rally", 10, 10, 1.0)
    ) | dict.fromkeys(days[121:], ("bear", 10, 10, -5.0))
    fills = _standard_fills() + [(days[130], "OPEN", "A", "SELL", 100, 100.0, 0.0, "0")]
    pert_result, pert_stats, _ = _apply(
        perturbed, {"A": 0.10, "N": 0.10}, {"A": 100}, target, fills=fills
    )
    assert pert_result == base_result
    assert pert_stats["exit_events"] == base_stats["exit_events"] == 1
    assert pert_stats["events"][0]["mfe"] == base_stats["events"][0]["mfe"]
    # Truncated prefix context gives the same decision at target.
    prefix_days = days[:121]
    closes, opens = _profile(count=121)
    prefix_context = _context(
        {"A": closes, "N": [50.0] * 121},
        opens_by_symbol={"A": opens, "N": [50.0] * 121},
        days=prefix_days,
    )
    prefix_result, prefix_stats, _ = _apply(
        prefix_context, {"A": 0.10, "N": 0.10}, {"A": 100}, target
    )
    assert prefix_result == base_result
    assert prefix_stats["exit_events"] == 1


def test_matched_exit_event_study_diagnostic_formula() -> None:
    days = _days(150)
    target = days[120]
    context = _context(
        {symbol: [100.0] * 150 for symbol in ("A", "P1", "P2", "P3", "P4")}
    )
    # Next session index 121; horizon 20 exits at index 140 (121+19).
    for symbol, entry_open, exit_close in (
        ("A", 100.0, 110.0),
        ("P1", 50.0, 55.0),
        ("P2", 100.0, 90.0),
        ("P3", 200.0, 220.0),
        ("P4", 100.0, 200.0),
    ):
        context.features[0][symbol].bars[121].open = entry_open
        context.features[0][symbol].bars[140].close = exit_close
    index = {day: i for i, day in enumerate(days)}
    rankings = {120: ["A", "P1", "P2", "P3", "P4"]}
    study = exp.matched_exit_event_study(
        [
            {
                "day": target,
                "symbol": "A",
                "peer_candidates": ("P1", "P2", "P3", "P4"),
            }
        ],
        context,
        index,
        rankings,
    )
    assert study["status"] == "DIAGNOSTIC_ONLY"
    horizon20 = study["horizons"]["20"]
    assert horizon20["events_total"] == 1
    assert horizon20["valid_events"] == 1
    assert horizon20["skipped_events"] == 0
    assert horizon20["mean_exited_pct"] == pytest.approx(10.0, abs=1e-9)
    expected_peer = (10.0 - 10.0 + 10.0) / 3.0
    assert horizon20["mean_peer_pct"] == pytest.approx(expected_peer, abs=1e-9)
    assert horizon20["mean_exited_minus_peer_pp"] == pytest.approx(
        10.0 - expected_peer, abs=1e-9
    )
    assert horizon20["halves"]["2021_2026"]["valid_events"] == 1
    horizon60 = study["horizons"]["60"]
    assert horizon60["valid_events"] == 0
    assert horizon60["skipped_events"] == 1
    assert horizon60["mean_exited_minus_peer_pp"] is None
    # Missing/invalid peer span skips the event instead of using partial peers.
    context_bad_peer = _context(
        {symbol: [100.0] * 150 for symbol in ("A", "P1", "P2", "P3")}
    )
    context_bad_peer.features[0]["A"].bars[121].open = 100.0
    context_bad_peer.features[0]["A"].bars[140].close = 110.0
    context_bad_peer.features[0]["P1"].bars[121].open = 50.0
    context_bad_peer.features[0]["P1"].bars[140].close = 55.0
    context_bad_peer.features[0]["P2"].bars[121].open = 100.0
    context_bad_peer.features[0]["P2"].bars[140].close = 90.0
    context_bad_peer.features[0]["P3"].bars[140].close = 0.0
    bad_study = exp.matched_exit_event_study(
        [
            {
                "day": target,
                "symbol": "A",
                "peer_candidates": ("P1", "P2", "P3"),
            }
        ],
        context_bad_peer,
        index,
        {120: ["A", "P1", "P2", "P3"]},
    )
    assert bad_study["horizons"]["20"]["valid_events"] == 0
    assert bad_study["horizons"]["20"]["skipped_events"] == 1
    # Missing exited rank, empty peers and malformed entries skip.
    for events, rankings_map in (
        (
            [{"day": target, "symbol": "Z", "peer_candidates": ("P1",)}],
            {120: ["A", "P1"]},
        ),
        (
            [{"day": target, "symbol": "A", "peer_candidates": ()}],
            {120: ["A", "P1"]},
        ),
        ([{"day": target, "symbol": "A"}], {120: ["A", "P1"]}),
    ):
        skipped_study = exp.matched_exit_event_study(
            events, context, index, rankings_map
        )
        assert skipped_study["horizons"]["20"]["valid_events"] == 0
        assert skipped_study["horizons"]["20"]["skipped_events"] == 1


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
    result = exp.changed_fill_accounting(control, arm, exited_symbols={"A"})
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
    assert result["exited_symbol_control_fills"] == 2
    assert result["exited_symbol_arm_fills"] == 2
    assert result["exited_symbol_control_sell_notional_inr"] == 0.0
    assert result["exited_symbol_arm_sell_notional_inr"] == 0.0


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

    def passing_stats() -> dict[str, Any]:
        stats = exp.new_rule_stats()
        stats["transform_invariant_checks"] = 1
        stats["weight_sum_checks"] = 1
        stats["exit_events"] = 1
        stats["exited_symbol_days"] = 1
        stats["triggered_symbol_days"] = 1
        stats["changed_review_days"] = 1
        stats["exited_symbols"].add("A")
        stats["events"].append(
            {
                "day": date(2025, 1, 2),
                "symbol": "A",
                "issuer": "INE000000001",
            }
        )
        return stats

    stats = passing_stats()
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
    for key, code in (
        ("transform_violations", "transform_invariant_violation"),
        ("weight_violations", "transform_weight_violation"),
        ("weight_sum_violations", "transform_weight_sum_violation"),
        ("subset_violations", "transform_subset_violation"),
        ("weight_increase_violations", "transform_weight_increase_violation"),
        ("order_violations", "transform_order_violation"),
        ("removed_unheld_violations", "transform_removed_unheld_violation"),
    ):
        mutated = copy.deepcopy(stats)
        mutated[key] = ["2025-01-02"]
        result = exp.check_invariants(replay(base), replay(base), metrics, mutated)
        assert code in result["violations"]
    no_changed_day = copy.deepcopy(stats)
    no_changed_day["changed_review_days"] = 0
    assert (
        "exit_events_without_changed_day"
        in exp.check_invariants(replay(base), replay(base), metrics, no_changed_day)[
            "violations"
        ]
    )
    too_many_days = copy.deepcopy(stats)
    too_many_days["exit_events"] = 0
    too_many_days["exited_symbol_days"] = 0
    too_many_days["triggered_symbol_days"] = 0
    assert (
        "changed_days_exceed_exit_events"
        in exp.check_invariants(replay(base), replay(base), metrics, too_many_days)[
            "violations"
        ]
    )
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
            "distinct_exited_issuers": 35,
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
    one_cost = copy.deepcopy(inputs)
    one_cost["arm_by_cost"]["25"]["net_cagr_pct"] = (
        one_cost["control_by_cost"]["25"]["net_cagr_pct"] + 1.5
    )
    one_cost["arm_by_cost"]["50"]["net_cagr_pct"] = one_cost["control_by_cost"]["50"][
        "net_cagr_pct"
    ]
    one_cost["arm_by_cost"]["50"]["win_rate_pct"] = one_cost["control_by_cost"]["50"][
        "win_rate_pct"
    ]
    assert (
        exp.evaluate_gates(**one_cost)["gate_booleans"]["G4_MATERIAL_IMPROVEMENT"]
        is False
    )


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
        ("distinct_exited_issuers", 19),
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
    parity = exp.verify_control_hashes(context, fake_replay, 25)
    assert parity["passed"] is False
    assert parity["checks"] == {
        "nav_sha256": False,
        "fills_sha256": False,
    }


def test_sanitizer_digest_report_and_cli_error(tmp_path: Path) -> None:
    secret_root = tmp_path / "secret-root"
    payload = {
        "b": 2,
        "a": 1,
        "path": exp.sanitize_message(f"error at {secret_root}/x", secret_root),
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
        "experiment_id": "WIN-RATCHET-01",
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
        "rule": {"id": "WIN-RATCHET-01", "spec": {"version": "v1"}, "spec_sha256": "0"},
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
    assert "WIN-RATCHET-01" in report
    missing_root = tmp_path / "missing-root"
    code = exp.main(["--data-root", str(missing_root)])
    assert code == 2


def test_sequential_sleeve_fill_ledger_tracks_all_four_sleeves_without_starvation() -> (
    None
):
    days = _days(150)
    index = {day: i for i, day in enumerate(days)}
    closes, opens = _profile()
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
    schedule = _schedule(days)
    assert [schedule[days[120 + i]] for i in range(4)] == ["0", "5", "10", "15"]
    integration_tracker = exp.EpisodeTracker(PHASES)
    integration_stats = exp.new_rule_stats()
    for offset, (sleeve, symbol) in enumerate(zip(PHASES, "ABCD", strict=True)):
        target_day = days[120 + offset]
        assert schedule[target_day] == sleeve
        result = exp.apply_profit_ratchet(
            {symbol: 0.10, "N": 0.10},
            {symbol: 100},
            target_day,
            context,
            index,
            schedule,
            integration_tracker,
            fills,
            integration_stats,
        )
        assert result == {"N": 0.10}
    assert integration_stats["exit_events"] == 4
    assert integration_stats["changed_review_days"] == 4
    assert dict(integration_tracker.processed_fills) == {
        "0": 1,
        "5": 1,
        "10": 1,
        "15": 1,
    }
    for sleeve, symbol in zip(PHASES, "ABCD", strict=True):
        assert (
            tracker.consume_until(fills, days[-1], context, index, sleeve=sleeve)
            is False
        )
        state_after = tracker.state_for(sleeve, symbol)
        assert state_after is not None
        assert state_after["status"] is None
    assert dict(tracker.processed_fills) == {"0": 2, "5": 2, "10": 2, "15": 2}


def test_production_module_has_no_forbidden_imports_or_private_markers() -> None:
    source = MODULE_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    forbidden_modules = {
        "pickle",
        "marshal",
        "socket",
        "requests",
        "httpx",
        "urllib",
        "unittest",
        "subprocess",
    }
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(name.name.split(".")[0] for name in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported.isdisjoint(forbidden_modules)
    assert "/" + "home" + "/" not in source
    assert "patch" + ".object" not in source
    assert "://" not in source
    for verb in ("Clo" + "ses", "Fix" + "es", "Resol" + "ves"):
        assert f"{verb} #{exp.ISSUE_NUMBER}" not in source
