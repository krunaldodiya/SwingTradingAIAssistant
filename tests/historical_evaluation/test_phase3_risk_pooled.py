from __future__ import annotations

import hashlib
import json
import math
import statistics
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from swing_trading_ai_assistant.historical_evaluation import (
    research_profiles as profiles,
)

profiles._ensure_repo_imports()

import phase3_backtest as backtest  # noqa: E402
import phase3_risk_pooled as risk_pooled  # noqa: E402
import phase3_risk_pooled_report as exit_report  # noqa: E402
import precommitted  # noqa: E402
import rotation  # noqa: E402
import rotation_allocations as allocation  # noqa: E402
import run_phase3_risk_pooled as runner  # noqa: E402
import stock_selection_research as selection_research  # noqa: E402
import study  # noqa: E402

RESEARCH = Path(__file__).resolve().parents[2] / "research" / "rotation_challenger"


def _days(count: int) -> list[date]:
    return [date(2025, 1, 1) + timedelta(days=i) for i in range(count)]


def _series_data(days, opens, closes):
    data = {}
    for symbol, close_values in closes.items():
        bars = [
            SimpleNamespace(
                session=day,
                open=open_value,
                close=close_value,
                high=max(open_value, close_value),
                low=min(open_value, close_value),
                volume=1_000_000,
            )
            for day, open_value, close_value in zip(
                days, opens[symbol], close_values, strict=True
            )
        ]
        data[symbol] = SimpleNamespace(
            date_to_idx={day: i for i, day in enumerate(days)}, bars=bars
        )
    return data


def _context(opens, closes):
    days = _days(len(next(iter(closes.values()))))
    data = _series_data(days, opens, closes)
    features = _series_data(days, opens, closes)
    rankings = {i: [f"N{j:02d}" for j in range(1, 26)] for i in range(len(days))}
    return SimpleNamespace(
        panel_kind="symmetric",
        days=days,
        panel=(data, {}, {}, None, days),
        features=(features, {}, {}, None, days),
        rankings=rankings,
        indices={day: i for i, day in enumerate(days)},
        regimes=dict.fromkeys(days, ("rally", 0, 0, 0.0)),
    )


def _base_review(result):
    def review(day, book, weights):
        return dict(result)

    review.counts = {"reviews": 1}
    review.record = {"reviews": 1}
    return review


def test_trailing_volatility_complete_span_alignment_and_uncertainty():
    days = _days(25)
    opens = {s: [100.0] * 25 for s in ("A", "B")}
    closes = {
        "A": [100.0 + (5.0 if i % 2 else 0.0) for i in range(25)],
        "B": [100.0] * 25,
    }
    context = _context(opens, closes)
    index = risk_pooled.day_index(context)
    returns = risk_pooled.trailing_returns(context, index, "A", days[24])
    assert returns is not None and len(returns) == 20
    expected = statistics.pstdev(returns) * math.sqrt(252)
    assert risk_pooled.annualized_volatility(
        context, index, "A", days[24]
    ) == pytest.approx(expected)
    assert risk_pooled.annualized_volatility(context, index, "A", days[19]) is None
    assert risk_pooled.annualized_volatility(context, index, "B", days[24]) == 0.0
    context.features[0]["A"].bars[12].session = days[11]
    assert risk_pooled.annualized_volatility(context, index, "A", days[24]) is None
    context = _context(opens, closes)
    context.panel_kind = "corrected"
    context.corrected_ctx = {"inputs": (None,) * 8 + ({days[10]: {"A"}}, {})}
    assert risk_pooled.trailing_returns(context, index, "A", days[24]) is None


def test_risk_scaling_scales_down_only_and_records_unavailable_zero_and_triggers():
    days = _days(25)
    opens = {s: [100.0] * 25 for s in ("H", "L", "Z", "U")}
    closes = {
        "H": [100.0 + (5.0 if i % 2 else 0.0) for i in range(25)],
        "L": [100.0 + 0.001 * i for i in range(25)],
        "Z": [100.0] * 25,
        "U": [100.0] * 25,
    }
    context = _context(opens, closes)
    context.features[0]["U"].bars[4].session = days[3]
    index = risk_pooled.day_index(context)
    day = days[24]
    base = _base_review({"H": 0.1, "L": 0.1, "Z": 0.1, "U": 0.1})
    review = risk_pooled.build_review_transform(base, context, index)
    result = review(
        day,
        {"H": 10, "L": 10, "Z": 10, "U": 10},
        {"H": 0.1, "L": 0.1, "Z": 0.1, "U": 0.1},
    )
    assert result["H"] < 0.1
    assert result["L"] == pytest.approx(0.1)
    assert result["Z"] == pytest.approx(0.1)
    assert result["U"] == pytest.approx(0.1)
    assert review.counts is base.counts and review.record is base.record
    stats = review.transform_stats
    assert stats["reviews"] == 1
    assert stats["triggers"] == 1
    assert stats["changed_days"] == [str(day)]
    assert stats["zero_volatility"] == 1
    assert stats["unavailable_history"] == 1
    assert stats["by_year"] == {"2025": 1}
    # No weight can increase above its baseline target.
    for key, value in result.items():
        assert value <= {"H": 0.1, "L": 0.1, "Z": 0.1, "U": 0.1}[key] + 1e-15


def test_pooled_and_quality_evidence_validators_real_retained_files():
    stock = runner.load_json_strict(RESEARCH / "stock_selection_research_v1.json")
    pooled_artifact = runner.load_json_strict(
        RESEARCH / "selective_sizing_corrected_comparison_v1.json"
    )
    pooled = risk_pooled.validate_pooled_evidence(
        pooled_artifact, stock["result"]["baseline_replay_metrics"]
    )
    assert pooled["sessions"] == 2961
    assert set(pooled["pairs"]) == {"25", "50"}
    assert pooled["pairs"]["25"]["rotating"]["net_cagr_pct"] == pytest.approx(
        14.832627092805438
    )
    assert pooled["pairs"]["25"]["pooled"]["net_cagr_pct"] == pytest.approx(
        13.137633890830248
    )
    assert pooled["pairs"]["50"]["pooled"]["max_drawdown_pct"] == pytest.approx(
        42.08541840794921
    )
    tampered = json.loads(json.dumps(pooled_artifact))
    tampered["results"]["NIFTY_500"]["selective-sizing-pooled@0"]["net_cagr_pct"] = 99.0
    # Mutating a retained pooled record still passes shape; gate recomputation happens in runner/report.
    pooled_path = RESEARCH / "selective_sizing_corrected_comparison_v1.json"
    pooled["source_file_sha256"] = hashlib.sha256(pooled_path.read_bytes()).hexdigest()
    pooled["summary"] = backtest.gate_summary(
        {
            cost: {
                key: pooled["pairs"][cost]["rotating"][key]
                for key in ("net_cagr_pct", "win_rate_pct", "max_drawdown_pct")
            }
            for cost in ("25", "50")
        },
        {
            cost: {
                key: pooled["pairs"][cost]["pooled"][key]
                for key in ("net_cagr_pct", "win_rate_pct", "max_drawdown_pct")
            }
            for cost in ("25", "50")
        },
    )
    baseline_by_cost = {
        cost: backtest.compact_account_metrics(
            stock["result"]["baseline_replay_metrics"][cost]
        )
        for cost in ("25", "50")
    }
    exit_report._validate_pooled_comparison(pooled, baseline_by_cost)

    quality_paths = {
        name: RESEARCH / name for name in risk_pooled.QUALITY_ARTIFACT_FILES
    }
    boundary = risk_pooled.validate_quality_evidence(
        {name: runner.load_json_strict(path) for name, path in quality_paths.items()}
    )
    for row in boundary["artifacts"]:
        row["sha256"] = runner.sha256_file(quality_paths[row["file"]])
    assert (
        boundary["v5_gate"]["issue"] == 560
        and boundary["v5_gate"]["revisited"] is False
    )
    assert [row["quality_opportunities"] for row in boundary["artifacts"]] == [
        0,
        0,
        302,
    ]
    assert all(row["momentum_opportunities"] == 123930 for row in boundary["artifacts"])
    exit_report._validate_financial_boundary(boundary)
    bad_quality = runner.load_json_strict(
        quality_paths[risk_pooled.QUALITY_ARTIFACT_FILES[0]]
    )
    bad_quality["quality_coverage"]["status"] = "COMPLETE"
    with pytest.raises(ValueError, match="unexpected coverage status"):
        risk_pooled.validate_quality_evidence(
            {
                **{
                    name: runner.load_json_strict(path)
                    for name, path in quality_paths.items()
                },
                risk_pooled.QUALITY_ARTIFACT_FILES[0]: bad_quality,
            }
        )


def test_strict_json_retained_subset_83_fingerprints_and_atomic_failure(tmp_path):
    current = runner.source_fingerprints()
    expected = {
        name: current[name] for name in runner.selection_cli.expected_source_files()
    }
    assert len(expected) == 78
    assert len(current) == 83
    runner.validate_retained_source_subset(expected, current)
    with pytest.raises(ValueError, match="fingerprint set differs"):
        runner.validate_retained_source_subset(
            {next(iter(expected)): expected[next(iter(expected))]}, current
        )
    for name, text, pattern in (
        ("nan.json", '{"x": NaN}\n', "non-finite JSON"),
        ("overflow.json", '{"x": 1e400}\n', "non-finite JSON"),
        ("duplicate.json", '{"x": 1, "x": 2}\n', "duplicate JSON key"),
    ):
        path = tmp_path / name
        path.write_text(text)
        with pytest.raises(ValueError, match=pattern):
            runner.load_json_strict(path)
    atomic_dir = tmp_path / "atomic"
    atomic_dir.mkdir()
    good = atomic_dir / "good.txt"
    good.write_text("old")
    blocker = atomic_dir / "blocker"
    blocker.write_text("file")
    with pytest.raises(OSError):
        exit_report._atomic_write_all([(good, "new"), (blocker / "bad.txt", "bad")])
    assert good.read_text() == "old"
    assert sorted(path.name for path in atomic_dir.iterdir()) == [
        "blocker",
        "good.txt",
    ]
    assert not hasattr(runner, "render")


def test_validate_context_hashes():
    ctx = SimpleNamespace(context_sha256="a" * 64, data_sha256="b" * 64)
    retained = {"context_sha256": "a" * 64, "data_content_sha256": "b" * 64}
    rot = {"context_sha256": "a" * 64, "data_content_sha256": "b" * 64}
    runner.validate_context_hashes(ctx, retained, rot)
    bad = SimpleNamespace(context_sha256="a" * 64, data_content_sha256="b" * 64)
    with pytest.raises(ValueError, match="data_content_sha256"):
        runner.validate_context_hashes(bad, retained, rot)


def test_report_arm_and_financial_tables_render_without_live_data():
    # Minimal synthetic blocks only check row/render mechanics; real validation is exercised by the artifact contract.
    baseline_metrics = {
        "ending_equity_inr": 5_000_000.0,
        "net_cagr_pct": 14.8,
        "win_rate_pct": 46.6,
        "max_drawdown_pct": 26.0,
        "mean_exposure_pct": 70.0,
        "median_exposure_pct": 78.0,
        "sessions_95_100_pct": 5.0,
        "fees_inr": 800_000.0,
        "turnover_inr": 400_000_000.0,
        "closed_round_trips": 1300,
        "drawdown_peak": "2018-01-23",
        "drawdown_trough": "2020-03-23",
        "drawdown_recovery": "2020-09-14",
        "drawdown_peak_to_recovery_sessions": 651,
        "annual_return_pct": {str(y): 1.0 for y in range(2015, 2027)},
        "nav_sha256": "a" * 64,
        "fills_sha256": "b" * 64,
    }
    block = {
        "cost_bps": 25,
        "metrics": baseline_metrics,
        "annual_thresholds": backtest.annual_thresholds(
            baseline_metrics["annual_return_pct"]
        ),
        "bootstrap": {
            "days": 2961,
            "block_sessions": 20,
            "draws": 1000,
            "seed": 20261226,
            "cagr_pct": {"observed": 14.8, "ci95_low": 10.0, "ci95_high": 20.0},
            "max_drawdown_pct": {"observed": 26.0, "ci95_low": 18.0, "ci95_high": 34.0},
        },
    }
    block["bootstrap"]["cagr_pct"]["observed"] = baseline_metrics["net_cagr_pct"]
    block["bootstrap"]["max_drawdown_pct"]["observed"] = baseline_metrics[
        "max_drawdown_pct"
    ]
    risk_block = {
        **block,
        "status": "COMPLETE",
        "transform_stats": {
            "reviews": 2961,
            "triggers": 0,
            "changed_days": [],
            "unavailable_history": 0,
            "zero_volatility": 0,
            "by_year": {},
        },
    }
    result = {
        "baseline": {"25": block, "50": block},
        "risk_arm": {
            "arm": risk_pooled.ARM_NAME,
            "costs": {"25": risk_block, "50": risk_block},
            "summary": {
                "disposition": "rejected_for_this_milestone",
                "failed_gates": ["x"],
                "promotion": "none",
            },
        },
        "pooled_comparison": {
            "pairs": {
                cost: {
                    "rotating": {
                        **baseline_metrics,
                        "cost_bps": int(cost),
                        "annual_return_pct": baseline_metrics["annual_return_pct"],
                    },
                    "pooled": {
                        **baseline_metrics,
                        "cost_bps": int(cost),
                        "annual_return_pct": baseline_metrics["annual_return_pct"],
                    },
                }
                for cost in ("25", "50")
            },
            "summary": {
                "disposition": "rejected_for_this_milestone",
                "failed_gates": ["y"],
                "promotion": "none",
            },
        },
        "financial_boundary": {
            "artifacts": [
                {
                    "file": name,
                    "scope": "NIFTY_500",
                    "status": risk_pooled.QUALITY_STATUS,
                    "coverage_only": True,
                    "momentum_opportunities": 123930,
                    "quality_opportunities": 0,
                    "triple_available": 0,
                    "blocked_rank_dates": 0,
                    "sha256": "c" * 64,
                    "limitations": "coverage only",
                }
                for name in risk_pooled.QUALITY_ARTIFACT_FILES
            ]
        },
    }
    rows = exit_report._arm_rows(result)
    assert len(rows) == 4
    assert exit_report._pooled_rows(result)[0]["cost_bps"] == 25
    assert len(exit_report._financial_rows(result)) == 3
    md = exit_report._markdown_text(
        {"result": result, "evidence_files": [{"path": "x.csv", "sha256": "d" * 64}]}
    )
    assert (
        "RISK_VOL_TARGET_20" in md and "3.8 Company financial evidence boundary" in md
    )
    assert "V5 `#560`" in md


def _valid_isin(seed: int) -> str:
    for serial in range(200):
        for check in "0123456789":
            code = f"INE{seed:04X}{serial:02d}01{check}"
            if len(code) == 12 and allocation.pooled._isin_checksum_valid(code):
                return code
    raise AssertionError("no ISIN")


def _engine_fixture(days_count: int = 30, names_count: int = 6):
    total_days = 340 + days_count
    all_dates = [date(2025, 1, 1) + timedelta(days=i) for i in range(total_days)]
    dates = all_dates[-days_count:]
    names = [f"S{i:02d}" for i in range(names_count)]
    series = {}
    for idx, symbol in enumerate(names):
        base = 100.0 + 10 * idx
        bars = [
            study.w.DailyBar(
                day,
                base + i * 0.12,
                base + 2.0 + i * 0.12,
                base - 1.0 + i * 0.12,
                base + 1.0 + i * 0.12,
                5_000_000 + idx * 1000 + i,
            )
            for i, day in enumerate(all_dates)
        ]
        series[symbol] = study.w.prepare_symbol_series(bars)
    cross = study.w.compute_daily_cross_section(series)
    sectors = {symbol: f"Industry {idx // 2}" for idx, symbol in enumerate(names)}
    membership = SimpleNamespace(snapshot_for=lambda _day: None)
    panel = (series, cross, sectors, membership, dates)
    features = (series, cross, sectors, membership, all_dates)
    orders = {}
    rankings = {}
    offset = total_days - days_count
    for k in range(days_count):
        captured: list[str] = []

        def overlay(model, scores, industries, _day, captured=captured):
            rank = rotation.peer_relative_rank(scores, industries)
            if model == "breadth":
                captured.extend(
                    sorted(rank, key=lambda symbol: (-rank[symbol], symbol))
                )
            return rank

        orders[k] = rotation.targets(
            features, offset + k, raw_series=series, rank_overlay=overlay
        )
        rankings[k] = list(captured)
    indexes = {day: i for i, day in enumerate(dates)}
    symbols = {
        name: (_valid_isin(idx + 1), f"Company {name}", "EQ")
        for idx, name in enumerate(names)
    }
    context = allocation.RotationContext(
        panel_kind="symmetric",
        universe="NIFTY_500",
        panel=panel,
        features=features,
        orders=orders,
        rankings=rankings,
        regimes=dict.fromkeys(dates, ("sideways", 0, 0, 0.0)),
        indices=indexes,
        days=list(dates),
        sectors=sectors,
        actions={},
        locks={},
        blocked={},
        announced={},
        transfers={},
        bonus={},
        marks=None,
        verified=None,
        security_ids={name: value[0] for name, value in symbols.items()},
        prior_reference=precommitted.prior_traded_value(series, cross[0]),
        cross=cross,
        symmetric_data={"symbols": symbols},
        context_sha256="fixture-risk",
    )
    flags = dict.fromkeys(dates, False)
    context.trigger_flags = {25: flags, 50: flags}
    context.trigger_diagnostics = {25: {}, 50: {}}
    context.daily_reference_curves = {
        25: [1_000_000.0] * (len(dates) + 1),
        50: [1_000_000.0] * (len(dates) + 1),
    }
    return context


def test_risk_replay_fixture_matches_frozen_baseline_when_vol_below_target():
    context = _engine_fixture()
    baseline = selection_research.run_custom_portfolio(
        context,
        orders=context.orders,
        rankings=context.rankings,
        cost_bps=25,
        target_scale=1.0,
    )
    replay, stats = risk_pooled.run_risk_portfolio(context, cost_bps=25)
    assert replay.curve == baseline.curve
    assert replay.fills == baseline.fills
    assert replay.review_targets == baseline.review_targets
    assert stats["reviews"] == len(context.days)
    assert stats["triggers"] == 0
    assert stats["changed_days"] == []
