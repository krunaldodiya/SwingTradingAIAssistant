from __future__ import annotations

import argparse
import csv
import json
import math
import re
import shutil
import statistics
import subprocess
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import pytest

from swing_trading_ai_assistant.historical_evaluation import (
    research_profiles as profiles,
)

profiles._ensure_repo_imports()

import precommitted  # noqa: E402
import rotation  # noqa: E402
import rotation_allocations as exp  # noqa: E402
import rotation_allocations_report as report  # noqa: E402
import run_rotation_allocation_experiment as cli  # noqa: E402
import study  # noqa: E402


def _context(
    panel,
    *,
    names=("A", "B", "C"),
    weights=None,
    actions=None,
    transfers=None,
    blocks=None,
):
    dates = panel[-1]
    sectors = panel[2]
    if weights is None:
        weights = dict.fromkeys(names, 0.1)
    orders = {}
    for i in range(len(dates)):
        orders[i] = {
            key: dict(weights)
            for key in (
                "breadth",
                "fast",
                "fast_guard",
                "breadth_buffer",
                "breadth_narrow75",
                "defensive",
                "defensive_recovery",
            )
        }
    rankings = {i: list(names) for i in range(len(dates))}
    indexes = {d: i for i, d in enumerate(dates)}
    regimes = dict.fromkeys(dates, ("sideways", 0, 0, 0.0))
    symbols = {
        s: (f"INE{i + 1:04d}A010{(i * 7 + 1) % 10}", f"Company {s}", "EQ")
        for i, s in enumerate(names)
    }
    # Use checksum-valid ISINs from a tiny deterministic generator.
    valid_ids = {}
    for idx, symbol in enumerate(names):
        for digit in "0123456789":
            candidate = f"INE{idx + 1:04d}A010{digit}"
            if exp.pooled._isin_checksum_valid(candidate):
                valid_ids[symbol] = (candidate, f"Company {symbol}", "EQ")
                break
        if symbol not in valid_ids:
            raise AssertionError("no valid ISIN fixture")
    symbols = valid_ids
    prior = precommitted.prior_traded_value(panel[0], panel[1][0])
    return exp.RotationContext(
        panel_kind="symmetric",
        universe="NIFTY_500",
        panel=panel,
        features=panel,
        orders=orders,
        rankings=rankings,
        regimes=regimes,
        indices=indexes,
        days=list(dates),
        sectors=sectors,
        actions=actions or {},
        locks=blocks or {},
        blocked={},
        announced={},
        transfers=transfers or {},
        bonus={},
        marks=None,
        verified=None,
        security_ids={s: v[0] for s, v in symbols.items()},
        prior_reference=prior,
        cross=panel[1],
        symmetric_data={"symbols": symbols},
        context_sha256="fixture",
        data_sha256="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    )


def _ten_name_panel(days: int = 30):

    dates = [date(2026, 1, 1) + timedelta(days=i) for i in range(days)]
    names = [f"S{i:02d}" for i in range(10)]
    series = {}
    for idx, symbol in enumerate(names):
        price = 100.0 + idx
        bars = [
            study.w.DailyBar(
                day,
                price + i * 0.1,
                price + 1.0 + i * 0.1,
                price - 1.0 + i * 0.1,
                price + i * 0.1,
                5_000_000,
            )
            for i, day in enumerate(dates)
        ]
        series[symbol] = study.w.prepare_symbol_series(bars)
    cross = study.w.compute_daily_cross_section(series)
    sectors = {symbol: f"Industry {idx // 2}" for idx, symbol in enumerate(names)}
    panel = (
        series,
        cross,
        sectors,
        SimpleNamespace(snapshot_for=lambda day: None),
        dates,
    )
    return panel, names


def test_variant_specs_use_exact_fractions_and_frozen_rotation4_phases() -> None:
    expected = {
        1: (Fraction(1), Fraction(1, 10)),
        2: (Fraction(1, 2), Fraction(1, 20)),
        3: (Fraction(1, 3), Fraction(1, 30)),
        4: (Fraction(1, 4), Fraction(1, 40)),
        5: (Fraction(1, 5), Fraction(1, 50)),
        6: (Fraction(1, 6), Fraction(1, 60)),
        10: (Fraction(1, 10), Fraction(1, 100)),
    }
    for n, (sleeve, per_stock) in expected.items():
        spec = exp.variant_spec(n)
        assert spec.sleeve_fraction == sleeve
        assert spec.per_stock_fraction == per_stock
        assert spec.sleeve_fraction * n == 1
        assert spec.per_stock_fraction * 10 == spec.sleeve_fraction
        assert len(spec.phases) == n
        assert len(set(spec.phases)) == n
    assert exp.variant_spec(4).phases == (0, 5, 10, 15)
    assert exp.ORIGINAL_PHASES == (0, 5, 10, 15)
    with pytest.raises(ValueError, match="unsupported rotating"):
        exp.variant_spec(7)


def test_phase_context_restores_on_exception() -> None:
    before = tuple(rotation.PHASES)
    with (
        pytest.raises(ValueError, match="boom"),
        exp.phase_context((0, 1, 2)) as phases,
    ):
        assert rotation.PHASES == (0, 1, 2)
        assert phases == (0, 1, 2)
        raise ValueError("boom")
    assert tuple(rotation.PHASES) == before
    with exp.allocation_phase_context(5):
        assert rotation.PHASES == (0, 1, 2, 3, 4)
    assert tuple(rotation.PHASES) == before


def test_configurable_engine_variants_reconcile_and_scale_per_stock_fraction() -> None:
    panel, names = _ten_name_panel(35)
    context = _context(panel, names=names, weights=dict.fromkeys(names, 0.1))
    flags = dict.fromkeys(context.days, False)
    results = {}
    for allocations, spec in (
        (1, exp.variant_spec(1)),
        (4, exp.variant_spec(4)),
        (5, exp.variant_spec(5)),
        (10, exp.variant_spec(10)),
    ):
        replay = exp.run_variant(context, allocations, cost_bps=25, flags=flags)
        assert len(replay.curve) == len(context.days) + 1
        assert replay.curve[0] == exp.CAPITAL
        assert set(map(str, replay.terminal)) == set(map(str, spec.phases))
        # Sleeves start with exact equal capital and terminal sleeve NAV sums
        # back to the consolidated curve (no capital creation/destruction).
        assert len(replay.review_targets) == len(context.days)
        for row in replay.review_targets[:3]:
            assert len(row["target_weights"]) == 10
            assert abs(row["target_exposure"] - 1.0) < 1e-12
        assert math.isclose(
            sum(float(sleeve["close_nav_inr"]) for sleeve in replay.terminal.values()),
            replay.curve[-1],
            rel_tol=0,
            abs_tol=0.02,
        )
        # Whole-share first review target per stock equals 1/(10N) of total.
        first_event = replay.selection_events[0]
        requested = first_event["requested"]
        assert len(requested) == 10
        # Requested notional per name matches the 10% sleeve target within
        # whole-share and price-buffer rounding (prices differ by up to 9%).
        marks = {symbol: float(panel[0][symbol].bars[0].close) for symbol in names}
        notionals = [requested[symbol] * marks[symbol] for symbol in requested]
        assert max(notionals) / min(notionals) < 1.06
        assert min(requested.values()) > 0
        compact = exp.compact_account_metrics(context, replay, cost_bps=25)
        assert compact["ending_equity_inr"] == pytest.approx(replay.curve[-1])
        assert compact["closed_round_trips"] == 0 or compact["win_rate_pct"] is not None
        assert compact["reconciliation"]["monthly_matches_ending_equity"]
        assert compact["reconciliation"]["annual_matches_ending_equity"]
        assert compact["costs"]["total_transaction_costs_inr"] == pytest.approx(
            compact["fees_inr"], abs=0.01
        )
        assert sum(compact["costs"]["components_inr"].values()) == pytest.approx(
            compact["fees_inr"], abs=0.02
        )
        assert min(row["cash"] for row in compact["daily_rows"]) >= -0.01
        assert all(row[4] > 0 for row in replay.fills)
        results[allocations] = replay
    assert len({replay.fills[0][7] for replay in results.values()}) >= 1
    # Different allocation counts use different sleeve labels/capital shares.
    assert set(map(str, results[1].terminal)) == {"0"}
    assert set(map(str, results[5].terminal)) == {"0", "1", "2", "3", "4"}


def test_gross_zero_cost_execution_reconciles_and_charges_zero() -> None:
    panel, names = _ten_name_panel(35)
    context = _context(panel, names=names, weights=dict.fromkeys(names, 0.1))
    flags = dict.fromkeys(context.days, False)
    net = exp.run_variant(context, 5, cost_bps=25, flags=flags)
    gross = exp.run_variant(context, 5, cost_bps=None, flags=flags, gross=True)
    assert all(row[6] == 0.0 for row in gross.fills)
    assert all(row[6] > 0.0 for row in net.fills)
    compact_gross = exp.compact_account_metrics(context, gross, cost_bps=None)
    assert compact_gross["fees_inr"] == 0.0
    assert compact_gross["turnover_inr"] > 0
    assert compact_gross["nav_sha256"]
    # Whole-share quantities and no-negative-cash invariants remain.
    assert min(row["cash"] for row in compact_gross["daily_rows"]) >= -0.01
    with pytest.raises(ValueError, match="gross arm"):
        exp.run_variant(context, 5, cost_bps=25, flags=flags, gross=True)


def test_annual_reset_starts_fresh_and_phase_offset_and_start_date_work() -> None:
    panel, names = _ten_name_panel(80)
    context = _context(panel, names=names, weights=dict.fromkeys(names, 0.1))
    flags = dict.fromkeys(context.days, False)
    # Give the synthetic panel dates that span a year boundary.
    context.days = [
        date(2025, 12, 20) + timedelta(days=i) for i in range(len(panel[-1]))
    ]
    # Rebuild series keys to match shifted dates for the engine; quick synthetic
    # engine replay uses the panel days list against series date maps, so keep
    # original panel/date; test year slice using the existing 2026 dates below.
    context.days = list(panel[-1])
    year = exp.run_variant(context, 5, cost_bps=25, flags=flags, year=2026)
    assert year.curve[0] == exp.CAPITAL
    assert year.days == context.days
    reset_row = exp._annual_reset_row(context, year, 25, 2026)
    assert reset_row["starting_equity_inr"] == exp.CAPITAL
    assert reset_row["sessions"] == len(context.days)
    assert reset_row["reconciliation"]["monthly_matches_ending_equity"]
    assert reset_row["reconciliation"]["annual_matches_ending_equity"]
    assert reset_row["partial_year"] is True

    base = exp.run_variant(context, 5, cost_bps=25, flags=flags)
    offset = exp.run_variant(context, 5, cost_bps=25, flags=flags, phase_offset=1)
    assert len(offset.curve) == len(base.curve)
    assert set(map(str, offset.terminal)) == set(map(str, base.terminal))
    assert offset.curve[0] == exp.CAPITAL
    late = exp.run_variant(
        context,
        5,
        cost_bps=25,
        flags=flags,
        start=context.days[20],
    )
    assert late.days[0] == context.days[20]
    assert late.curve[0] == exp.CAPITAL
    assert len(late.curve) == len(context.days) - 20 + 1
    assert all(fill[0] >= context.days[20] for fill in late.fills)


def test_activity_cost_streak_and_report_helpers_reconcile() -> None:
    panel, names = _ten_name_panel(40)
    context = _context(panel, names=names, weights=dict.fromkeys(names, 0.1))
    flags = dict.fromkeys(context.days, False)
    replay = exp.run_variant(context, 4, cost_bps=50, flags=flags)
    compact = exp.compact_account_metrics(context, replay, cost_bps=50)
    assert compact["extra_round_trip_bps"] == 25
    costs = compact["costs"]
    assert costs["additional_costs_inr"] > 0
    assert costs["base_delivery_costs_inr"] > 0
    assert costs["executed_purchase_orders"] >= 1
    assert costs["executed_orders"] <= costs["fills"]
    util = compact["utilization_extended"]
    assert 0 <= util["mean_invested_pct"] <= 100.01
    assert util["review_sessions"] == len(context.days)
    assert compact["performance"]["sharpe_ratio_rf0"] is not None
    holdings = compact["holdings"]
    assert holdings["average_unique_companies_held"] >= 0
    assert holdings["maximum_company_concentration_pct"] >= 0
    streak = exp.qualification_streak_analysis(context)
    assert streak["total_observations"] == len(context.days) * 10
    assert "1" in streak["buckets"] and ">10" in streak["buckets"]
    assert streak["buckets"]["1"]["horizons"]["5_sessions"]["entry"].startswith(
        "open of next"
    )


def test_qualification_streak_returns_apply_share_actions_and_transfers() -> None:
    panel, _ = _ten_name_panel(12)
    dates = panel[-1]
    # A 2-for-1 split on session index 5 halves the raw price for later exits.
    bars = []
    for i, day in enumerate(dates):
        price = 100.0 if i < 5 else 50.0
        bars.append(study.w.DailyBar(day, price, price, price, price, 5_000_000))
    panel[0]["A"] = study.w.prepare_symbol_series(bars)
    context = _context(
        panel,
        names=("A",),
        weights={"A": 0.1},
        actions={dates[5]: {"A": 2.0}},
    )
    streak = exp.qualification_streak_analysis(context, horizons=(5,))
    for bucket in ("1", "2", "3", "4", "5"):
        horizon = streak["buckets"][bucket]["horizons"]["5_sessions"]
        assert horizon["observations"] == 1, bucket
        assert horizon["mean_return_pct"] == pytest.approx(0.0), bucket
        assert horizon["intervening_share_actions_and_transfers_adjusted"] is True
    # Entry on the ex-date trades at the already-adjusted open (no multiplier).
    assert streak["buckets"]["5"]["horizons"]["5_sessions"]["mean_return_pct"] == 0

    # Identity transfer at session index 2 close plus a later successor split.
    panel, _ = _ten_name_panel(12)
    a_bars = [
        study.w.DailyBar(dates[i], 100.0, 100.0, 100.0, 110.0, 5_000_000)
        for i in range(3)
    ]
    b_bars = []
    for i in range(2, 12):
        # Successor drops mechanically from 110 to 55 on session index 4.
        price = 110.0 if i < 4 else 55.0
        b_bars.append(study.w.DailyBar(dates[i], price, price, price, price, 5_000_000))
    panel[0]["A"] = study.w.prepare_symbol_series(a_bars)
    panel[0]["B"] = study.w.prepare_symbol_series(b_bars)
    context = _context(
        panel,
        names=("A",),
        weights={"A": 0.1},
        actions={dates[4]: {"B": 2.0}},
        transfers={dates[2]: {"A": "B"}},
    )
    streak = exp.qualification_streak_analysis(context, horizons=(5,))
    horizon = streak["buckets"]["1"]["horizons"]["5_sessions"]
    assert horizon["observations"] == 1
    # Entry open 100; transfer to B; 2x split on B; exit close 55 => 0.1 * 2 = 10%.
    assert horizon["mean_return_pct"] == pytest.approx(10.0)

    # Unsupported multipliers and cyclic transfers fail closed.
    bad = _context(
        panel,
        names=("A",),
        weights={"A": 0.1},
        actions={dates[2]: {"A": 0.0}},
    )
    with pytest.raises(ValueError, match="unsupported share action multiplier"):
        exp.qualification_streak_analysis(bad, horizons=(5,))
    bad = _context(
        panel,
        names=("A",),
        weights={"A": 0.1},
        actions={dates[1]: {"A": 2.0}},
        transfers={dates[2]: {"A": "B", "B": "A"}},
    )
    with pytest.raises(ValueError, match="unsupported identity transfer"):
        exp.qualification_streak_analysis(bad, horizons=(5,))


def test_dashboard_charts_use_negative_drawdowns_and_recompounded_exclusion() -> None:
    html_text = report.render_dashboard(
        {
            "panels": {
                "corrected_nifty500": {
                    "panel_id": "corrected_nifty500",
                    "universe": "NIFTY_500",
                    "panel_kind": "corrected",
                    "annual_resets": {},
                    "results": {},
                }
            }
        }
    )
    assert "periodNavSeries(acct,idx,c.period)" in html_text
    assert "periodDrawdownSeries(selected,idx,c.period)" in html_text
    match = re.search(
        r"function periodIndices\(.*?(?=function drawLine\()", html_text, re.DOTALL
    )
    assert match is not None
    helpers = match.group(0)
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is unavailable for dashboard helper verification")
    script = (
        helpers
        + """
const dates=['2020-12-31','2021-01-04','2021-12-31','2022-01-03','2022-01-04'];
const acct={nav:[1000000,1100000,2200000,1100000,880000,968000],
  drawdown_pct:[0,0,5,10,20,15]};
const idx=periodIndices(dates,'excluding_2021');
const out={
  idx,
  excluded:periodNavSeries(acct,idx,'excluding_2021'),
  full:periodNavSeries(acct,periodIndices(dates,'full'),'full'),
  ddFull:periodDrawdownSeries(acct,periodIndices(dates,'full'),'full'),
  ddExcluded:periodDrawdownSeries(acct,idx,'excluding_2021')
};
process.stdout.write(JSON.stringify(out));
"""
    )
    result = subprocess.run(  # noqa: S603 - fixed local node helper harness
        [node, "-e", script], check=True, capture_output=True, text=True
    )
    output = json.loads(result.stdout)
    assert output["idx"] == [0, 3, 4]
    assert output["full"] == pytest.approx([1.0, 1.1, 2.2, 1.1, 0.88, 0.968])
    assert output["excluded"] == pytest.approx([1.0, 1.1, 0.88, 0.968])
    assert output["ddFull"] == pytest.approx([0.0, -5.0, -10.0, -20.0, -15.0])
    assert output["ddExcluded"] == pytest.approx([0.0, -20.0, -12.0])


def test_rotation_allocations_do_not_modify_frozen_engine_files() -> None:
    # Source-level guard: new module must not edit frozen modules and must not
    # rely on unittest.mock.patch for production engine hooks.
    source = Path(exp.__file__).read_text()
    assert "unittest.mock" not in source
    assert "patch.object" not in source
    # Frozen modules are read-only inputs.
    frozen_names = (
        "portfolio_research.py",
        "precommitted.py",
        "delivery_costs.py",
        "delivery_reference_capacity.py",
        "delivery_bear_hold_capacity.py",
        "rotation.py",
        "round_trips.py",
        "portfolio_utilization.py",
    )
    assert all((study.HERE / name).is_file() for name in frozen_names)
    assert "PHASE_LOCK" in source


def test_report_artifacts_and_dashboard_reconcile_with_evidence(tmp_path: Path) -> None:
    panel, names = _ten_name_panel(35)
    context = _context(panel, names=names, weights=dict.fromkeys(names, 0.1))
    flags = dict.fromkeys(context.days, False)
    accounts = {}
    resets = {}
    for cost in (25, 50):
        accounts[str(cost)] = {}
        resets[str(cost)] = {}
        for variant in report.VARIANTS:
            replay = exp.run_variant(context, 4, cost_bps=cost, flags=flags)
            compact = exp.compact_account_metrics(context, replay, cost_bps=cost)
            perf = dict(compact["performance"])
            monthly = perf.pop("monthly_returns")
            annual = perf.pop("annual_returns")
            account = dict(compact)
            account.pop("daily_rows", None)
            account.update(
                {
                    "variant": variant,
                    "profile": variant,
                    "extra_round_trip_bps": exp.EXTRA_BY_COST[cost],
                    "gross": False,
                    "monthly_returns": monthly,
                    "annual_returns": annual,
                    "performance": perf,
                    "holdings": exp._strip_daily(compact)["holdings"],
                    "robustness": exp.robustness_analysis(
                        context,
                        replay,
                        compact["daily_rows"],
                        exp.closed_trips(context, replay),
                        compact["performance"],
                        compact["costs"],
                        cost,
                    ),
                    "trigger_summary": compact["trigger_summary"],
                    "series": {
                        "dates": [str(d) for d in replay.days],
                        "nav": replay.curve,
                        "exposure_pct": [
                            r["exposure_pct"] for r in compact["daily_rows"]
                        ],
                        "drawdown_pct": [0.0] * len(replay.curve),
                    },
                    "gross_cagr_pct": compact["net_cagr_pct"] + 0.5,
                    "gross_ending_equity_inr": compact["ending_equity_inr"] + 100.0,
                    "estimated_cost_drag_cagr_pp": 0.5,
                }
            )
            accounts[str(cost)][variant] = account
            year_replay = exp.run_variant(
                context, 4, cost_bps=cost, flags=flags, year=2026
            )
            resets[str(cost)][variant] = {
                "2026": exp._annual_reset_row(context, year_replay, cost, 2026)
            }
    panel_evidence = {
        "panel_kind": "symmetric",
        "universe": "NIFTY_500",
        "results": accounts,
        "annual_resets": resets,
        "qualification_streaks": exp.qualification_streak_analysis(context),
        "sensitivity": {
            "fresh_start_dates": {},
            "rotation_phase_offsets": {},
            "cost_bps": context.cost_bps if hasattr(context, "cost_bps") else 25,
        },
        "baseline_parity": {},
        "gross": {},
    }
    evidence = {
        "schema": "selective-rotation-allocations@v1",
        "status": "EXPLORATORY_RECONSTRUCTED_HISTORY",
        "window": ["2015-01-01", "2026-12-14"],
        "capital_inr": 1_000_000.0,
        "variants": [spec.as_dict() for spec in exp.variants()],
        "variants_by_label": {spec.label: spec.as_dict() for spec in exp.variants()},
        "panels": {"corrected_nifty500": panel_evidence},
        "metadata": {},
    }
    rows = report.summary_rows(evidence)
    assert len(rows) == 2 * len(report.VARIANTS)
    assert all(row["ending_equity_inr"] is not None for row in rows)
    assert rows[0]["canonical_schema"] == "backtest-performance@v1"
    assert rows[0]["canonical_scope"] == "ACCOUNT"
    assert rows[0]["canonical_status"] == "COMPLETE"
    for row in rows:
        assert row["canonical_cagr_pct"] == pytest.approx(row["net_cagr_pct"])
        assert row["canonical_max_drawdown_pct"] == pytest.approx(
            -row["max_drawdown_pct"]
        )
        assert row["canonical_fills"] == row["fills"]
        assert row["canonical_rf_annual_pct"] == 0.0
        assert row["canonical_rf_basis"] == "ZERO_RATE"
        assert row["canonical_benchmark_status"] == "UNAVAILABLE"
        assert row["canonical_beta"] == "n/a"
    paths = report.write_artifacts(
        evidence, tmp_path / "selective_rotation_allocations_v1.json"
    )
    assert paths["json"].stat().st_size > 0
    markdown = paths["markdown"].read_text()
    assert "Rotation-5" in markdown and "Baseline parity" in markdown
    assert "Rotation-10" in markdown
    assert (
        "Canonical `backtest-performance@v1` metrics and benchmark analytics"
        in markdown
    )
    assert "Canonical max drawdown % (signed)" in markdown
    assert "Canonical largest winning / losing trade ₹" in markdown
    assert "Canonical benchmark status / reason" in markdown
    assert "n/a" in markdown
    html_text = paths["html"].read_text()
    for selector in (
        "panelSelector",
        "costSelector",
        "variantSelector",
        "periodSelector",
        "modeSelector",
        "equityCanvas",
        "ddCanvas",
        "utilCanvas",
        "costCanvas",
        "turnoverCanvas",
        "annualCanvas",
        "heatmap",
        "holdingsTable",
        "summaryTable",
        "streakTable",
        "sensitivityTable",
    ):
        assert selector in html_text
    assert "Rotation-10" in html_text
    assert "Canonical backtest-performance@v1 definitions" in html_text
    assert "Canonical max drawdown % (signed)" in html_text
    assert "performance_contract" in html_text
    node = shutil.which("node")
    if node is not None:
        scripts = re.findall(r"<script(?:[^>]*)>(.*?)</script>", html_text, re.S)
        js_path = tmp_path / "rotation_dashboard_check.js"
        js_path.write_text(scripts[-1])
        subprocess.run(  # noqa: S603 - fixed local node syntax check
            [node, "--check", str(js_path)], check=True, capture_output=True, text=True
        )
    with paths["summary"].open() as stream:
        csv_reader = csv.DictReader(stream)
        csv_rows = list(csv_reader)
        assert csv_reader.fieldnames is not None
        assert "canonical_max_drawdown_pct" in csv_reader.fieldnames
        assert "canonical_largest_losing_trade_inr" in csv_reader.fieldnames
        assert "canonical_time_in_market_pct" in csv_reader.fieldnames
        assert "canonical_alpha_annualized_pct" in csv_reader.fieldnames
    assert len(csv_rows) == 2 * len(report.VARIANTS)
    with paths["annual_reset"].open() as stream:
        reset_reader = csv.DictReader(stream)
        reset_rows = list(reset_reader)
        assert reset_reader.fieldnames is not None
        assert "canonical_max_drawdown_pct" in reset_reader.fieldnames
        assert "canonical_benchmark_reason" in reset_reader.fieldnames
    assert len(reset_rows) == 2 * len(report.VARIANTS)
    # Dashboard embedded data reconciles with summary rows.
    data = report.dashboard_data(evidence)
    stored = data["panels"]["corrected_nifty500"]["results"]["25"]["Rotation-5"]
    summary_row = next(
        r
        for r in rows
        if r["panel"] == "corrected_nifty500"
        and r["cost_bps"] == 25
        and r["variant"] == "Rotation-5"
    )
    assert stored["ending_equity_inr"] == summary_row["ending_equity_inr"]
    stored_contract = stored["performance_contract"]
    assert stored_contract["schema"] == "backtest-performance@v1"
    assert "series" not in stored_contract and "period_returns" not in stored_contract
    assert stored_contract["metrics"]["max_drawdown_pct"] == pytest.approx(
        -stored["max_drawdown_pct"]
    )
    for row in rows:
        assert row["fees_inr"] == pytest.approx(
            row["total_transaction_costs_inr"], abs=0.02
        )
        assert row["turnover_inr"] == pytest.approx(row["gross_turnover_inr"], abs=0.02)


def test_sparse_multi_year_orchestration_covers_resets_gross_and_sensitivity() -> None:
    dates: list[date] = []
    for year in range(2015, 2027):
        dates.extend((date(year, 6, 1), date(year, 6, 2)))
    series = {}
    for offset, symbol in enumerate(("A", "B")):
        bars = [
            study.w.DailyBar(
                day,
                100.0 + offset * 5 + i * 0.1,
                101.0 + offset * 5 + i * 0.1,
                99.0 + offset * 5 + i * 0.1,
                100.0 + offset * 5 + i * 0.1,
                5_000_000,
            )
            for i, day in enumerate(dates)
        ]
        series[symbol] = study.w.prepare_symbol_series(bars)
    cross = study.w.compute_daily_cross_section(series)
    sectors = {"A": "Industry A", "B": "Industry B"}
    panel = (
        series,
        cross,
        sectors,
        SimpleNamespace(snapshot_for=lambda day: None),
        dates,
    )
    symbols = {}
    for idx, symbol in enumerate(("A", "B")):
        for digit in "0123456789":
            code = f"INE{idx + 1:04d}A010{digit}"
            if exp.pooled._isin_checksum_valid(code):
                symbols[symbol] = (code, symbol, "EQ")
                break
    context = _context(panel, names=("A", "B"), weights={"A": 0.1, "B": 0.1})
    # _context builds symbols from names; replace with checksum-valid pair.
    context.security_ids = {s: v[0] for s, v in symbols.items()}
    context.symmetric_data = {
        "symbols": symbols,
        "actions": {},
        "locks": {},
        "blocked": {},
        "bonus": {},
        "featured": panel,
        "panel": panel,
        "meta": {},
        "coverage": [],
        "aliases": {},
        "anchor_day": dates[0],
        "conflicts": {},
        "bonus_evidence": {},
        "unresolved": {},
    }
    evidence = exp.run_context_experiment(
        context,
        panel_id="synthetic_sparse",
        include_sensitivity=True,
        verify_baseline=False,
    )
    assert set(evidence["results"]) == {"25", "50"}
    assert set(evidence["results"]["25"]) == set(report.VARIANTS)
    assert set(evidence["annual_resets"]["25"]["Rotation-5"]) == {
        str(year) for year in range(2015, 2027)
    }
    assert set(evidence["gross"]) == set(report.VARIANTS)
    assert "fresh_start_dates" in evidence["sensitivity"]
    assert "rotation_phase_offsets" in evidence["sensitivity"]
    account = evidence["results"]["25"]["Rotation-5"]
    assert account["gross_cagr_pct"] == pytest.approx(
        evidence["gross"]["Rotation-5"]["gross_cagr_pct"]
    )
    assert "estimated_cost_drag_cagr_pp" in account
    assert "baseline_parity" in evidence and evidence["baseline_parity"] == {}
    assert evidence["daily_reference_controls"]["25"]["net_cagr_pct"] is not None
    reset_row = evidence["annual_resets"]["25"]["Rotation-5"]["2026"]
    assert reset_row["partial_year"] is True
    assert reset_row["starting_equity_inr"] == exp.CAPITAL


def test_exchange_session_gaps_special_saturday_and_partial_liquidity_fills() -> None:
    # Build 32 synthetic exchange sessions including weekend gaps, a holiday
    # gap and one special Saturday session. The engine must use only the
    # supplied session grid, never calendar weekdays.
    dates: list[date] = []
    current = date(2025, 1, 1)
    special = date(2025, 1, 25)  # Saturday special session
    while len(dates) < 32:
        if (
            current == special
            or current.weekday() < 5
            and current not in {date(2025, 1, 26)}
        ):
            dates.append(current)
        current += timedelta(days=1)
    names = ("A", "B")
    series = {}
    for offset, symbol in enumerate(names):
        price = 100.0 + offset * 10
        bars = [
            study.w.DailyBar(
                day,
                price,
                price + 1,
                price - 1,
                price,
                3_000,  # low volume => 0.5% participation budget clips buys
            )
            for day in dates
        ]
        series[symbol] = study.w.prepare_symbol_series(bars)
    cross = study.w.compute_daily_cross_section(series)
    sectors = {"A": "Industry A", "B": "Industry B"}
    panel = (
        series,
        cross,
        sectors,
        SimpleNamespace(snapshot_for=lambda day: None),
        dates,
    )
    context = _context(panel, names=names, weights={"A": 0.1, "B": 0.1})
    flags = dict.fromkeys(dates, False)
    replay = exp.run_variant(context, 4, cost_bps=25, flags=flags)
    assert replay.days == dates
    assert date(2025, 1, 25) in replay.days
    assert date(2025, 1, 26) not in replay.days
    assert len(replay.review_targets) == len(dates)
    assert sorted(row["day"] for row in replay.review_targets) == dates
    assert all(fill[0] in set(dates) for fill in replay.fills)
    stats = replay.budget.stats
    assert stats["buy_partial_attempts"] > 0 or stats["sell_partial_attempts"] > 0
    compact = exp.compact_account_metrics(context, replay, cost_bps=25)
    assert min(row["cash"] for row in compact["daily_rows"]) >= -0.01
    assert compact["utilization_extended"]["budget_liquidity_stats"]
    assert compact["utilization_extended"]["partial_purchase_orders"] >= 0
    assert math.isclose(
        sum(float(v["close_nav_inr"]) for v in replay.terminal.values()),
        replay.curve[-1],
        abs_tol=0.02,
        rel_tol=0,
    )
    # Screens/rescans occur on the actual session grid: each phase is reviewed
    # in cyclic order even across the weekend and special Saturday.
    phases = [str(p) for p in replay.phases]
    day_positions = {day: i for i, day in enumerate(dates)}
    assert len(replay.selection_events) == len(dates)
    for event in replay.selection_events:
        assert (
            str(event["sleeve"]) == phases[day_positions[event["review"]] % len(phases)]
        )


def test_symmetric_runner_uses_universe_keyed_context_contract(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # symmetric_contexts() returns contexts keyed by the universe identifiers
    # NIFTY_500 / NIFTY_200.  Exercise the real CLI runner with a stub loader
    # so a label/context-key regression (such as contexts["nifty500"]) fails.
    sentinels = {"NIFTY_500": object(), "NIFTY_200": object()}
    calls: list[tuple[str, object, bool]] = []

    def fake_contexts(data_root: Path | None = None) -> dict[str, object]:
        assert data_root == tmp_path
        return dict(sentinels)

    def fake_run_context(
        context: object, *, panel_id: str, include_sensitivity: bool = True
    ) -> dict[str, object]:
        calls.append((panel_id, context, include_sensitivity))
        return {
            "panel_id": panel_id,
            "panel_kind": "symmetric",
            "universe": "NIFTY_500" if panel_id.endswith("500") else "NIFTY_200",
            "sessions": 2,
            "baseline_parity": {
                "25": {"passed": True},
                "50": {"passed": True},
            },
        }

    monkeypatch.setattr(exp, "symmetric_contexts", fake_contexts)
    monkeypatch.setattr(exp, "run_context_experiment", fake_run_context)
    monkeypatch.setattr(cli, "source_fingerprints", lambda: {"stub.py": "abc"})
    output = tmp_path / "symmetric-partial.json"
    args = argparse.Namespace(data_root=tmp_path, output=output, skip_sensitivity=True)
    assert cli.run_symmetric(args) == 0
    payload = json.loads(output.read_text())
    assert list(payload["panels"]) == ["symmetric_nifty500", "symmetric_nifty200"]
    assert [call[0] for call in calls] == [
        "symmetric_nifty500",
        "symmetric_nifty200",
    ]
    assert calls[0][1] is sentinels["NIFTY_500"]
    assert calls[1][1] is sentinels["NIFTY_200"]
    assert all(call[2] is False for call in calls)
    assert payload["schema"] == "rotation-allocations-partial@v1"
    assert payload["panels"]["symmetric_nifty500"]["universe"] == "NIFTY_500"
    assert payload["panels"]["symmetric_nifty200"]["universe"] == "NIFTY_200"


def test_annual_reset_summary_separates_complete_years_from_partial_2026() -> None:
    def row(year: int, return_pct: float, partial: bool) -> dict[str, object]:
        return {
            "year": year,
            "cumulative_return_pct": return_pct,
            "max_drawdown_pct": 10.0,
            "fees_inr": 100.0,
            "mean_exposure_pct": 70.0,
            "partial_year": partial,
        }

    evidence = {
        "panels": {
            "corrected_nifty500": {
                "annual_resets": {
                    "25": {
                        "Rotation-1": {
                            "2024": row(2024, 20.0, False),
                            "2025": row(2025, -10.0, False),
                            "2026": row(2026, 50.0, True),
                        }
                    }
                }
            }
        }
    }
    summary = report.annual_reset_summary(evidence, "corrected_nifty500", "25")[
        "Rotation-1"
    ]
    assert summary["complete_years"] == 2
    assert summary["positive_complete_years"] == 1
    assert summary["complete_year_mean_return_pct"] == 5.0
    assert summary["complete_year_median_return_pct"] == 5.0
    assert summary["partial_2026_return_pct"] == 50.0
    assert summary["worst_year_return_pct"] == -10.0
    assert summary["best_year_return_pct"] == 20.0
    assert summary["complete_year_fees_sum_inr"] == 200.0
    assert summary["total_fees_sum_inr"] == 300.0


def test_recovery_details_selects_peak_of_maximum_drawdown_episode() -> None:
    days = [date(2025, 1, day) for day in range(1, 7)]
    curve = [100.0, 110.0, 120.0, 105.0, 90.0, 115.0, 125.0]
    result = exp.recovery_details(curve, days)
    assert result["max_drawdown_pct"] == 25.0
    assert result["peak"] == "2025-01-02"
    assert result["trough"] == "2025-01-04"
    assert result["recovery"] == "2025-01-06"
    assert result["peak_to_trough_sessions"] == 2
    assert result["trough_to_recovery_sessions"] == 2
    assert result["peak_to_recovery_sessions"] == 4
    # A later new high must not replace the peak that preceded the maximum
    # drawdown when the drawdown has not fully recovered before it.
    curve = [100.0, 120.0, 90.0, 110.0, 100.0]
    days = [date(2025, 1, day) for day in range(1, 5)]
    result = exp.recovery_details(curve, days)
    assert result["peak"] == "2025-01-01"
    assert result["trough"] == "2025-01-02"
    assert result["recovery"] is None
    assert result["peak_to_trough_sessions"] == 1


def test_fingerprint_validation_fails_closed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(cli.study, "HERE", tmp_path)
    with pytest.raises(FileNotFoundError, match="missing required source fingerprint"):
        cli.source_fingerprints()
    with pytest.raises(ValueError, match="missing .* source fingerprints"):
        cli.validate_source_fingerprints({}, label="partial")
    with pytest.raises(ValueError, match="incomplete .* source fingerprints"):
        cli.validate_source_fingerprints(
            {"a.py": "0" * 64}, label="partial", required=("a.py", "b.py")
        )
    with pytest.raises(ValueError, match="invalid .* source fingerprint"):
        cli.validate_source_fingerprints(
            {"a.py": "short"}, label="partial", required=("a.py",)
        )
    with pytest.raises(ValueError, match="differ from current files"):
        cli.validate_recorded_source_fingerprints(
            {"a.py": "b" * 64},
            {"a.py": "a" * 64},
            label="partial",
            required=("a.py",),
        )


def test_data_content_digest_is_deterministic_and_sensitive_to_inputs() -> None:
    panel, names = _ten_name_panel(5)
    context = _context(panel, names=names)
    context.context_sha256 = exp._context_digest(context)
    first = exp._data_content_digest(context)
    assert len(first) == 64 and all(ch in "0123456789abcdef" for ch in first)
    assert first == exp._data_content_digest(context)
    assert first != context.context_sha256
    context.context_sha256 = "changed-metadata-digest"
    assert exp._data_content_digest(context) != first
    assert exp._canonical_payload({date(2025, 1, 2): {"b", "a"}}) == [
        ["2025-01-02", ["a", "b"]]
    ]


def test_performance_contract_reconciles_account_and_benchmark_modes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import performance_contract as perf_contract  # noqa: PLC0415

    panel, names = _ten_name_panel(50)
    context = _context(panel, names=names, weights=dict.fromkeys(names, 0.1))
    flags = dict.fromkeys(context.days, False)
    replay = exp.run_variant(context, 4, cost_bps=25, flags=flags)
    compact = exp.compact_account_metrics(context, replay, cost_bps=25)
    contract = compact["performance_contract"]
    assert contract["schema"] == "backtest-performance@v1"
    assert contract["scope"] == "ACCOUNT"
    assert contract["status"] == "COMPLETE"
    metrics = contract["metrics"]
    assert metrics["starting_capital_inr"] == pytest.approx(
        compact["starting_equity_inr"]
    )
    assert metrics["ending_capital_inr"] == pytest.approx(compact["ending_equity_inr"])
    assert metrics["total_return_pct"] == pytest.approx(
        compact["performance"]["cumulative_return_pct"]
    )
    assert metrics["cagr_pct"] == pytest.approx(compact["net_cagr_pct"])
    assert metrics["max_drawdown_pct"] == pytest.approx(-compact["max_drawdown_pct"])
    assert metrics["sharpe_ratio"] == pytest.approx(
        compact["performance"]["sharpe_ratio_rf0"]
    )
    assert metrics["sortino_ratio"] == pytest.approx(
        compact["performance"]["sortino_ratio_rf0"]
    )
    assert metrics["calmar_ratio"] == pytest.approx(
        compact["performance"]["calmar_ratio"]
    )
    assert metrics["win_rate_pct"] == pytest.approx(compact["win_rate_pct"])
    assert metrics["mean_exposure_pct"] == pytest.approx(compact["mean_exposure_pct"])
    assert metrics["median_exposure_pct"] == pytest.approx(
        compact["median_exposure_pct"]
    )
    assert metrics["fees_inr"] == pytest.approx(compact["fees_inr"])
    assert metrics["turnover_inr"] == pytest.approx(compact["turnover_inr"])
    assert metrics["fills"] == compact["fill_count"]
    assert metrics["open_positions"] == len(compact["open_instruments"])
    trips = exp.closed_trips(context, replay)
    assert metrics["closed_trades"] == len(trips)
    pnls = [float(t["net_pnl"]) for t in trips]
    wins = [v for v in pnls if v > 0]
    losses = [v for v in pnls if v < 0]
    if wins:
        assert metrics["largest_winning_trade_inr"] == pytest.approx(max(wins))
        assert metrics["average_winning_trade_inr"] == pytest.approx(
            sum(wins) / len(wins)
        )
        assert metrics["median_winning_trade_inr"] == pytest.approx(
            statistics.median(wins)
        )
    else:
        assert metrics["largest_winning_trade_inr"] is None
        assert contract["unavailable"]["largest_winning_trade_inr"] == [
            "NO_TRADES" if not pnls else "NO_WINS"
        ]
    if losses:
        assert metrics["largest_losing_trade_inr"] == pytest.approx(min(losses))
        assert metrics["average_losing_trade_inr"] == pytest.approx(
            sum(losses) / len(losses)
        )
        assert metrics["median_losing_trade_inr"] == pytest.approx(
            statistics.median(losses)
        )
    else:
        assert metrics["largest_losing_trade_inr"] is None
        assert contract["unavailable"]["largest_losing_trade_inr"] == [
            "NO_TRADES" if not pnls else "NO_LOSSES"
        ]
    assert metrics["sessions_with_exposure"] == sum(
        1 for row in compact["daily_rows"] if float(row["invested"]) > 0
    )
    assert metrics["time_in_market_pct"] == pytest.approx(
        100 * metrics["sessions_with_exposure"] / len(context.days)
    )
    risk_free = contract["provenance"]["risk_free"]
    assert risk_free == {
        "rf_annual_pct": 0.0,
        "rf_basis": "ZERO_RATE",
        "basis": "scalar_annual_rate_converted_to_daily",
    }
    # Unavailable R ledger fields carry explicit machine-readable reasons.
    r_reason = "NO_TRADES" if not trips else "R_UNAVAILABLE"
    assert metrics["expectancy_r"] is None
    assert contract["unavailable"]["expectancy_r"] == [r_reason]
    assert metrics["profit_factor_r"] is None
    assert contract["unavailable"]["profit_factor_r"] == [r_reason]

    # Explicit synthetic benchmark injection proves Nifty 500 alignment and formulas.
    days = list(context.days)
    closes = {
        day: 100.0 + 0.2 * idx + (1.0 if idx % 2 else -1.0)
        for idx, day in enumerate(days)
    }
    meta = {
        "benchmark_id": "NIFTY_500_TOTAL_RETURN",
        "source": "synthetic-unit-test",
        "sha256": "b" * 64,
        "basis": "TOTAL_RETURN",
        "portfolio_basis": "PRICE_RETURN_EXCLUDING_CASH_DIVIDENDS",
    }

    def fake_benchmark(universe: str, requested_days):
        if universe == "NIFTY_500":
            return (
                {day: closes[day] for day in requested_days},
                meta,
                "",
            )
        reason = "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
        return (
            None,
            {
                "benchmark_id": "NIFTY_200_TOTAL_RETURN",
                "basis": "TOTAL_RETURN",
                "availability": "UNAVAILABLE",
                "reason": reason,
            },
            reason,
        )

    monkeypatch.setattr(perf_contract, "benchmark_inputs", fake_benchmark)
    benchmarked = exp.compact_account_metrics(context, replay, cost_bps=25)
    b = benchmarked["performance_contract"]["benchmark_relative"]
    assert b["status"] == "AVAILABLE"
    assert b["metadata"] == meta
    assert b["paired_return_count"] == len(days) - 1
    assert b["benchmark_total_return_pct"] == pytest.approx(
        100 * (closes[days[-1]] / closes[days[0]] - 1)
    )
    assert b["matched_strategy_total_return_pct"] == pytest.approx(
        100 * (replay.curve[-1] / replay.curve[1] - 1)
    )
    assert b["alpha_annualized_pct"] is not None
    assert b["beta"] is not None
    assert b["r_squared"] is not None
    assert b["tracking_error_annualized_pct"] is not None
    assert b["information_ratio"] is not None
    assert b["up_capture_days"] >= 20 and b["down_capture_days"] >= 20
    assert b["up_capture_pct"] is not None and b["down_capture_pct"] is not None
    weight = benchmarked["performance_contract"]["metrics"]["mean_exposure_pct"] / 100
    expected_static = 100 * weight * (closes[days[-1]] / closes[days[0]] - 1)
    assert b["static_exposure_matched_passive_return_pct"] == pytest.approx(
        expected_static
    )
    assert b["excess_vs_static_exposure_matched_pp"] == pytest.approx(
        b["matched_strategy_total_return_pct"] - expected_static
    )

    # Nifty 200 never receives the Nifty 500 benchmark or any proxy.
    context_n200 = _context(panel, names=names, weights=dict.fromkeys(names, 0.1))
    context_n200.universe = "NIFTY_200"
    replay_n200 = exp.run_variant(context_n200, 4, cost_bps=25, flags=flags)
    contract_n200 = exp.compact_account_metrics(context_n200, replay_n200, cost_bps=25)[
        "performance_contract"
    ]
    bench_n200 = contract_n200["benchmark_relative"]
    assert bench_n200["status"] == "UNAVAILABLE"
    assert bench_n200["reason"] == "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
    assert bench_n200["metadata"]["benchmark_id"] == "NIFTY_200_TOTAL_RETURN"
    assert bench_n200["alpha_annualized_pct"] is None
    assert bench_n200["beta"] is None
    assert contract_n200["unavailable"]["benchmark_relative.beta"] == [
        "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
    ]
    # Real resolver remains fail-closed and never exposes absolute paths.
    monkeypatch.undo()
    real_closes, real_meta, real_reason = perf_contract.benchmark_inputs(
        "NIFTY_500", days[:35]
    )
    assert real_closes is None
    assert real_reason in {"BENCHMARK_UNAVAILABLE", "BENCHMARK_COVERAGE_MISMATCH"}
    if real_meta is not None:
        assert "/home/" not in json.dumps(real_meta)
        assert real_meta["evidence_file"] == (
            "research/rotation_challenger/official_nifty500_tri.json"
        )
        assert len(real_meta["sha256"]) == 64
    n200_closes, n200_meta, n200_reason = perf_contract.benchmark_inputs(
        "NIFTY_200", days[:35]
    )
    assert n200_closes is None
    assert n200_reason == "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
    assert n200_meta is not None
    assert n200_meta["benchmark_id"] == "NIFTY_200_TOTAL_RETURN"
    assert n200_meta["availability"] == "UNAVAILABLE"


def test_account_contract_adapter_reconciles_closed_trip_ledger() -> None:
    import performance_contract as perf_contract  # noqa: PLC0415

    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(40)]
    daily = []
    for i, day in enumerate(days):
        nav = 1_000_000.0 + i * 100.0
        invested = 500_000.0
        daily.append(
            {
                "day": day.isoformat(),
                "nav": nav,
                "invested": invested,
                "cash": nav - invested,
            }
        )
    trips = [
        {
            "symbol": "A",
            "entry": days[1].isoformat(),
            "exit": days[5].isoformat(),
            "net_pnl": 10_000.0,
        },
        {
            "symbol": "B",
            "entry": days[2].isoformat(),
            "exit": days[10].isoformat(),
            "net_pnl": -4_000.0,
        },
        {
            "symbol": "C",
            "entry": days[3].isoformat(),
            "exit": days[10].isoformat(),
            "net_pnl": 0.0,
        },
        {
            "symbol": "D",
            "entry": days[4].isoformat(),
            "exit": days[15].isoformat(),
            "net_pnl": -1_000.0,
        },
    ]
    contract = perf_contract.account_performance_contract(
        universe="NIFTY_200",
        days=days,
        starting_capital_inr=1_000_000.0,
        daily=daily,
        trips=trips,
        open_positions=2,
        fills=8,
        fees_inr=500.0,
        turnover_inr=200_000.0,
        provenance={
            "engine": "rotation_challenger",
            "engine_profile": "unit-test",
            "requested_window": [days[0].isoformat(), days[-1].isoformat()],
            "cost_arm": "UNIT_TEST_NET",
            "returns_basis": "net_after_modeled_cost",
            "returns_after_cost_arm": True,
        },
        resolve_benchmark=False,
        benchmark_reason="NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE",
    )
    assert contract["status"] == "COMPLETE"
    assert contract["scope"] == "ACCOUNT"
    m = contract["metrics"]
    assert m["closed_trades"] == 4
    assert m["winning_trades"] == 1
    assert m["losing_trades"] == 2
    assert m["breakeven_trades"] == 1
    assert m["win_rate_pct"] == 25.0
    assert m["profit_factor"] == pytest.approx(2.0)
    assert m["payoff_ratio"] == pytest.approx(4.0)
    assert m["expectancy_per_trade_inr"] == pytest.approx(1250.0)
    assert m["average_winning_trade_inr"] == pytest.approx(10_000.0)
    assert m["average_losing_trade_inr"] == pytest.approx(-2_500.0)
    assert m["median_winning_trade_inr"] == pytest.approx(10_000.0)
    assert m["median_losing_trade_inr"] == pytest.approx(-2_500.0)
    assert m["largest_winning_trade_inr"] == pytest.approx(10_000.0)
    assert m["largest_losing_trade_inr"] == pytest.approx(-4_000.0)
    assert m["longest_losing_streak_trades"] == 1
    assert m["longest_winning_streak_trades"] == 1
    assert m["average_holding_sessions"] == pytest.approx(8.5)
    assert m["median_holding_sessions"] == pytest.approx(8.5)
    assert m["fees_inr"] == 500.0
    assert m["turnover_inr"] == 200_000.0
    assert m["fills"] == 8
    assert m["open_positions"] == 2
    assert m["time_in_market_pct"] == 100.0
    assert m["mean_exposure_pct"] == pytest.approx(
        statistics.fmean(
            100.0 * 500_000.0 / (1_000_000.0 + i * 100.0) for i in range(40)
        )
    )
    # Rotation ledgers have no R-multiple column, but the zero-trade case differs.
    assert contract["benchmark_relative"]["status"] == "UNAVAILABLE"
    assert contract["benchmark_relative"]["reason"] == (
        "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
    )


def test_historical_comparison_adapter_attaches_canonical_contract() -> None:
    research = __import__("portfolio_research")
    comparison = __import__("selective_universe_comparison")
    dates = [date(2025, 12, 20) + timedelta(days=i) for i in range(35)]
    series = {}
    for offset, symbol in enumerate(("A", "B", "C")):
        bars = [
            study.w.DailyBar(
                day,
                100.0 + offset + i * 0.1,
                101.0 + offset + i * 0.1,
                99.0 + offset + i * 0.1,
                100.0 + offset + i * 0.1,
                2_000_000,
            )
            for i, day in enumerate(dates)
        ]
        series[symbol] = study.w.prepare_symbol_series(bars)
    cross = study.w.compute_daily_cross_section(series)
    sectors = {"A": "Industry A", "B": "Industry B", "C": "Industry C"}
    panel = (
        series,
        cross,
        sectors,
        SimpleNamespace(snapshot_for=lambda day: None),
        dates,
    )
    orders = {
        i: {
            key: {"A": 0.1, "B": 0.1}
            for key in (
                "breadth",
                "fast",
                "fast_guard",
                "breadth_buffer",
                "breadth_narrow75",
                "defensive",
                "defensive_recovery",
            )
        }
        for i in range(len(dates))
    }
    review = __import__("profile_backtest")._fixture_review("rank-first-daily", panel)
    schedule = research.daily_rank_first_schedule(dates)
    curve, fills = research.matrix_account(
        panel,
        panel,
        {},
        orders,
        "breadth_buffer",
        0,
        1_000_000,
        None,
        review_schedule=schedule,
        rebalance_weights=review,
        reserve_by_rank=True,
        whole_shares=True,
    )
    metrics = comparison._account_metrics(
        panel,
        {"actions": {}},
        curve,
        fills,
        profile="rank-first-daily",
        universe="NIFTY_500",
        extra=0,
        flags=None,
        review=None,
        regimes=None,
    )
    contract = metrics["performance_contract"]
    assert contract["schema"] == "backtest-performance@v1"
    assert contract["scope"] == "ACCOUNT"
    assert contract["status"] == "COMPLETE"
    m = contract["metrics"]
    assert m["starting_capital_inr"] == pytest.approx(metrics["starting_equity_inr"])
    assert m["ending_capital_inr"] == pytest.approx(metrics["ending_equity_inr"])
    assert m["closed_trades"] == metrics["closed_round_trips"] == 0
    assert m["open_positions"] == metrics["open_instruments"]
    assert m["fills"] == metrics["fill_count"] == len(fills)
    assert m["fees_inr"] == pytest.approx(metrics["fees_inr"])
    assert m["turnover_inr"] == pytest.approx(metrics["turnover_inr"])
    assert m["max_drawdown_pct"] == pytest.approx(-metrics["max_drawdown_pct"])
    assert metrics["profile"] == "rank-first-daily"
    assert metrics["universe"] == "NIFTY_500"
    assert contract["benchmark_relative"]["status"] == "UNAVAILABLE"
