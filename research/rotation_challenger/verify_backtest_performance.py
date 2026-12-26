"""Read-only real verification for ``backtest-performance@v1``.

Replays the frozen corrected Nifty 500 Rotation-4 Selective Sizing baseline
at the standard 25 bps and stress 50 bps cost arms, validates exact parity of
legacy NAV/fill hashes and metrics against the retained rotation evidence,
and writes a deterministic sanitized verification summary.  The data root is
opened read-only; retained artifacts and the data root are never rewritten.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any

import portfolio_research as portfolio
import rotation_allocations as allocation
import stock_selection_research as selection

ROOT = Path(__file__).resolve().parent
SCHEMA = "backtest-performance-verification@v1"
PROFILE_SCHEMA = "backtest-performance-profile-verification@v1"
DEFAULT_RETAINED = ROOT / "selective_rotation_allocations_v1.json"
PAIRING_FIELDS = (
    ("net_cagr_pct", "net_cagr_pct"),
    ("win_rate_pct", "win_rate_pct"),
    ("max_drawdown_pct", "max_drawdown_pct"),
    ("mean_exposure_pct", "mean_exposure_pct"),
    ("fees_inr", "fees_inr"),
    ("turnover_inr", "turnover_inr"),
    ("ending_equity_inr", "ending_equity_inr"),
)


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _is_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def _metric_summary(contract: dict[str, Any]) -> dict[str, Any]:
    m = contract["metrics"]
    bench = contract["benchmark_relative"]
    metadata = bench.get("metadata") if isinstance(bench.get("metadata"), dict) else {}
    return {
        "status": contract["status"],
        "scope": contract["scope"],
        "starting_capital_inr": m["starting_capital_inr"],
        "ending_capital_inr": m["ending_capital_inr"],
        "net_profit_inr": m["net_profit_inr"],
        "total_return_pct": m["total_return_pct"],
        "cagr_pct": m["cagr_pct"],
        "partial_period": m["partial_period"],
        "evaluation_sessions": m["evaluation_sessions"],
        "calendar_days_inclusive": m["calendar_days_inclusive"],
        "max_drawdown_pct": m["max_drawdown_pct"],
        "max_drawdown_inr": m["max_drawdown_inr"],
        "drawdown_peak_date": m["drawdown_peak_date"],
        "drawdown_trough_date": m["drawdown_trough_date"],
        "drawdown_recovery_date": m["drawdown_recovery_date"],
        "drawdown_recovered": m["drawdown_recovered"],
        "drawdown_peak_to_trough_sessions": m["drawdown_peak_to_trough_sessions"],
        "drawdown_trough_to_recovery_sessions": m[
            "drawdown_trough_to_recovery_sessions"
        ],
        "drawdown_peak_to_recovery_sessions": m["drawdown_peak_to_recovery_sessions"],
        "annualized_volatility_pct": m["annualized_volatility_pct"],
        "ulcer_index_pct": m["ulcer_index_pct"],
        "worst_day_return_pct": m["worst_day_return_pct"],
        "worst_month_return_pct": m["worst_month_return_pct"],
        "cvar_95_daily_pct": m["cvar_95_daily_pct"],
        "sharpe_ratio": m["sharpe_ratio"],
        "sortino_ratio": m["sortino_ratio"],
        "calmar_ratio": m["calmar_ratio"],
        "closed_trades": m["closed_trades"],
        "winning_trades": m["winning_trades"],
        "losing_trades": m["losing_trades"],
        "breakeven_trades": m["breakeven_trades"],
        "open_positions": m["open_positions"],
        "fills": m["fills"],
        "win_rate_pct": m["win_rate_pct"],
        "average_winning_trade_inr": m["average_winning_trade_inr"],
        "average_losing_trade_inr": m["average_losing_trade_inr"],
        "median_winning_trade_inr": m["median_winning_trade_inr"],
        "median_losing_trade_inr": m["median_losing_trade_inr"],
        "payoff_ratio": m["payoff_ratio"],
        "profit_factor": m["profit_factor"],
        "expectancy_per_trade_inr": m["expectancy_per_trade_inr"],
        "largest_winning_trade_inr": m["largest_winning_trade_inr"],
        "largest_losing_trade_inr": m["largest_losing_trade_inr"],
        "total_net_r": m["total_net_r"],
        "max_drawdown_r": m["max_drawdown_r"],
        "net_r_to_max_drawdown_r": m["net_r_to_max_drawdown_r"],
        "longest_losing_streak_trades": m["longest_losing_streak_trades"],
        "longest_winning_streak_trades": m["longest_winning_streak_trades"],
        "longest_losing_streak_days": m["longest_losing_streak_days"],
        "longest_losing_streak_months": m["longest_losing_streak_months"],
        "average_holding_sessions": m["average_holding_sessions"],
        "median_holding_sessions": m["median_holding_sessions"],
        "sessions_with_exposure": m["sessions_with_exposure"],
        "time_in_market_pct": m["time_in_market_pct"],
        "mean_exposure_pct": m["mean_exposure_pct"],
        "median_exposure_pct": m["median_exposure_pct"],
        "minimum_exposure_pct": m["minimum_exposure_pct"],
        "maximum_exposure_pct": m["maximum_exposure_pct"],
        "mean_idle_cash_pct": m["mean_idle_cash_pct"],
        "fees_inr": m["fees_inr"],
        "turnover_inr": m["turnover_inr"],
        "risk_free": contract["provenance"]["risk_free"],
        "benchmark_status": bench["status"],
        "benchmark_reason": bench["reason"],
        "benchmark_basis": metadata.get("basis"),
        "benchmark_portfolio_basis": metadata.get("portfolio_basis"),
        "benchmark_total_return_pct": bench.get("benchmark_total_return_pct"),
        "matched_strategy_total_return_pct": bench.get(
            "matched_strategy_total_return_pct"
        ),
        "benchmark_cagr_pct": bench.get("benchmark_cagr_pct"),
        "matched_strategy_cagr_pct": bench.get("matched_strategy_cagr_pct"),
        "excess_total_return_pp": bench.get("excess_total_return_pp"),
        "excess_cagr_pp": bench.get("excess_cagr_pp"),
        "paired_return_count": bench.get("paired_return_count"),
        "alpha_annualized_pct": bench.get("alpha_annualized_pct"),
        "beta": bench.get("beta"),
        "alpha_t_stat": bench.get("alpha_t_stat"),
        "r_squared": bench.get("r_squared"),
        "tracking_error_annualized_pct": bench.get("tracking_error_annualized_pct"),
        "information_ratio": bench.get("information_ratio"),
        "up_capture_pct": bench.get("up_capture_pct"),
        "down_capture_pct": bench.get("down_capture_pct"),
        "up_capture_days": bench.get("up_capture_days"),
        "down_capture_days": bench.get("down_capture_days"),
        "static_exposure_matched_passive_return_pct": bench.get(
            "static_exposure_matched_passive_return_pct"
        ),
        "excess_vs_static_exposure_matched_pp": bench.get(
            "excess_vs_static_exposure_matched_pp"
        ),
        "benchmark_evidence_file": metadata.get("evidence_file"),
        "benchmark_sha256": metadata.get("sha256"),
        "benchmark_coverage": metadata.get("coverage"),
        "unavailable_paths": sorted(contract["unavailable"]),
    }


def _replay_cost(
    context: allocation.RotationContext,
    retained: dict[str, Any],
    cost_bps: int,
    *,
    require_benchmark: bool,
) -> dict[str, Any]:
    _require(
        cost_bps not in context.trigger_flags,
        "daily reference trigger flags must be computed by this verification",
    )
    reference_metrics, flags, diagnostics, reference_curve = (
        allocation.compute_daily_reference(context, cost_bps)
    )
    context.trigger_flags[cost_bps] = flags
    context.trigger_diagnostics[cost_bps] = diagnostics
    context.daily_reference_curves[cost_bps] = reference_curve
    context.daily_reference_metrics[cost_bps] = reference_metrics
    state = selection.baseline_state(context, cost_bps)
    replay = state["replay"]
    compact = allocation.compact_account_metrics(context, replay, cost_bps=cost_bps)
    contract = compact["performance_contract"]
    legacy = retained["panels"]["corrected_nifty500"]["results"][str(cost_bps)][
        "Rotation-4"
    ]
    nav_sha = portfolio.paper_digest(replay.curve)
    fills_sha = portfolio.paper_digest([[str(day), *row] for day, *row in replay.fills])
    _require(nav_sha == legacy["nav_sha256"], f"{cost_bps}: nav digest differs")
    _require(fills_sha == legacy["fills_sha256"], f"{cost_bps}: fills digest differs")
    _require(
        abs(float(compact["ending_equity_inr"]) - float(legacy["ending_equity_inr"]))
        <= 0.02,
        f"{cost_bps}: ending equity differs",
    )
    for compact_key, legacy_key in PAIRING_FIELDS:
        _require(
            abs(float(compact[compact_key]) - float(legacy[legacy_key])) <= 1e-6,
            f"{cost_bps}: legacy metric differs: {compact_key}",
        )
    metrics = contract["metrics"]
    _require(contract["schema"] == "backtest-performance@v1", "schema mismatch")
    _require(contract["scope"] == "ACCOUNT", "scope mismatch")
    _require(contract["status"] == "COMPLETE", "contract status not COMPLETE")
    _require(
        abs(float(metrics["cagr_pct"]) - float(compact["net_cagr_pct"])) <= 1e-6,
        "canonical CAGR differs from legacy",
    )
    _require(
        abs(float(metrics["max_drawdown_pct"]) + float(compact["max_drawdown_pct"]))
        <= 1e-6,
        "canonical signed drawdown differs from legacy magnitude",
    )
    _require(
        abs(float(metrics["win_rate_pct"]) - float(compact["win_rate_pct"])) <= 1e-6,
        "canonical win rate differs",
    )
    _require(
        metrics["closed_trades"] == compact["closed_round_trips"],
        "canonical closed trades differ",
    )
    _require(metrics["fills"] == compact["fill_count"], "canonical fills differ")
    _require(
        metrics["open_positions"] == len(compact["open_instruments"]),
        "canonical open positions differ",
    )
    _require(
        abs(float(metrics["fees_inr"]) - float(compact["fees_inr"])) <= 0.02,
        "canonical fees differ",
    )
    _require(
        abs(float(metrics["turnover_inr"]) - float(compact["turnover_inr"])) <= 0.02,
        "canonical turnover differ",
    )
    _require(
        metrics["evaluation_sessions"] == len(context.days),
        "canonical sessions differ",
    )
    _require(
        abs(
            float(metrics["time_in_market_pct"])
            - 100.0 * float(metrics["sessions_with_exposure"]) / len(context.days)
        )
        <= 1e-9,
        "time in market denominator differs",
    )
    bench = contract["benchmark_relative"]
    metadata = bench.get("metadata") if isinstance(bench.get("metadata"), dict) else {}
    if bench["status"] == "AVAILABLE":
        _require(
            metadata.get("basis") == "TOTAL_RETURN"
            and metadata.get("portfolio_basis")
            == "PRICE_RETURN_EXCLUDING_CASH_DIVIDENDS",
            "benchmark basis disclosure incomplete",
        )
        coverage = metadata.get("coverage")
        _require(
            isinstance(coverage, dict)
            and coverage.get("exact_sessions") is True
            and coverage.get("sessions") == len(context.days)
            and coverage.get("start") == context.days[0].isoformat()
            and coverage.get("end") == context.days[-1].isoformat(),
            "benchmark coverage does not match exact evaluated sessions",
        )
        _require(
            _is_sha256(metadata.get("sha256")),
            "benchmark evidence digest missing",
        )
        _require(
            metadata.get("evidence_file")
            == "research/rotation_challenger/official_nifty500_tri.json",
            "benchmark evidence file is not the sanitized relative path",
        )
        _require(
            bench.get("paired_return_count") == len(context.days) - 1,
            "benchmark paired return count mismatch",
        )
        _require(
            bench.get("alpha_annualized_pct") is not None
            and bench.get("beta") is not None,
            "benchmark regression unavailable at full coverage",
        )
    elif require_benchmark:
        raise ValueError(f"{cost_bps}: benchmark unavailable: {bench.get('reason')}")
    summary = _metric_summary(contract)
    return {
        "cost_bps": cost_bps,
        "nav_sha256": nav_sha,
        "fills_sha256": fills_sha,
        "sessions": len(context.days),
        "fills": len(replay.fills),
        "review_events": len(replay.selection_events),
        "closed_round_trips": compact["closed_round_trips"],
        "ending_equity_inr": compact["ending_equity_inr"],
        "legacy_metrics_match": True,
        "nav_and_fills_hashes_match": True,
        "canonical_reconciles_legacy": True,
        "legacy_summary": {
            compact_key: compact[compact_key] for compact_key, _ in PAIRING_FIELDS
        },
        "canonical": summary,
    }


def run_verification(
    data_root: Path,
    *,
    retained_path: Path = DEFAULT_RETAINED,
    require_benchmark: bool = False,
    verification_date: str = "2026-12-26",
) -> dict[str, Any]:
    data_root = data_root.resolve()
    _require(data_root.is_dir(), "data root does not exist")
    retained_path = retained_path.resolve()
    retained = json.loads(retained_path.read_text())
    retained_panel = retained["panels"]["corrected_nifty500"]
    context = allocation.corrected_context(data_root)
    _require(
        context.context_sha256 == retained_panel["context_sha256"],
        "context hash differs from retained rotation evidence",
    )
    _require(
        context.data_sha256 == retained_panel["data_content_sha256"],
        "data content hash differs from retained rotation evidence",
    )
    costs: dict[str, Any] = {}
    for cost_bps in (25, 50):
        costs[str(cost_bps)] = _replay_cost(
            context,
            retained,
            cost_bps,
            require_benchmark=require_benchmark,
        )
    summary: dict[str, Any] = {
        "schema": SCHEMA,
        "verification_date": date.fromisoformat(verification_date).isoformat(),
        "contract_schema": "backtest-performance@v1",
        "read_only_data_root": True,
        "no_network_or_provider_acquisition": True,
        "no_artifact_rewrite": True,
        "retained_evidence": {
            "file": retained_path.name,
            "sha256": _sha256_bytes(retained_path.read_bytes()),
        },
        "window": {
            "start": context.days[0].isoformat(),
            "end": context.days[-1].isoformat(),
            "sessions": len(context.days),
        },
        "context_sha256": context.context_sha256,
        "data_content_sha256": context.data_sha256,
        "costs": costs,
        "benchmark_required": require_benchmark,
        "limitations": [
            "Metrics are reporting-only diagnostics; no strategy, signal, ranking, sizing, execution, universe, cost, calendar, baseline, policy, scheduled-paper, broker or live behavior changed.",
            "Benchmark coverage uses locally retained gitignored official Nifty 500 total-return evidence; a clean checkout without that file keeps benchmark fields unavailable while the account contract remains complete.",
            "Total-return benchmark includes cash dividends while the portfolio replay is price-only excluding cash dividends; comparison is conservative for omitted dividends and not dividend-equivalent.",
            "Static-exposure-matched passive return is a labelled diagnostic, not a timing-neutral replication; timing claims still require seeded random-entry twins, exposure-matched passive/equal-weight controls and multiple-testing context.",
            "Rotation trade ledgers do not store R multiples; R-based fields are null with R_UNAVAILABLE.",
            "Reported metrics do not prove skill or authorize promotion, default changes or a new backtest window.",
        ],
    }
    canonical = _canonical_json(summary)
    return {**summary, "payload_sha256": _sha256_bytes(canonical.encode())}


def run_historical_profile_verification(
    data_root: Path,
    *,
    retained_path: Path = DEFAULT_RETAINED,
    require_benchmark: bool = True,
    verification_date: str = "2026-12-26",
) -> dict[str, Any]:
    """Read-only real verification of the historical rotating profile report."""
    from swing_trading_ai_assistant.historical_evaluation import (  # noqa: PLC0415
        research_profiles as profiles,
    )

    data_root = data_root.resolve()
    _require(data_root.is_dir(), "data root does not exist")
    retained_path = retained_path.resolve()
    retained = json.loads(retained_path.read_text())
    legacy = retained["panels"]["symmetric_nifty500"]["results"]["25"]["Rotation-4"]
    report = profiles.run_profile(
        "selective-sizing",
        universe="NIFTY_500",
        storage_root=data_root,
        cost_bps=25.0,
        capital_inr=1_000_000.0,
    )
    result = report["result"]
    metrics = result["metrics"]
    contract = report["performance_contract"]
    _require(
        contract == result["performance_contract"], "profile contract copy differs"
    )
    _require(contract["schema"] == "backtest-performance@v1", "profile schema")
    _require(contract["scope"] == "ACCOUNT", "profile scope")
    _require(contract["status"] == "COMPLETE", "profile contract status")
    _require(report["profile"] == "selective-sizing", "profile identity")
    _require(
        result["engine_profile"] == "selective-sizing-rotating",
        "profile engine identity",
    )
    _require(
        report["synthetic"] is False and result["synthetic"] is False,
        "profile synthetic flag",
    )
    _require(
        report["research_only"] is True
        and report["scheduled_paper_changed"] is False
        and report["broker_actions"] == [],
        "profile report changed paper/broker posture",
    )
    for compact_key, legacy_key in (
        ("net_cagr_pct", "net_cagr_pct"),
        ("win_rate_pct", "win_rate_pct"),
        ("max_drawdown_pct", "max_drawdown_pct"),
        ("mean_exposure_pct", "mean_exposure_pct"),
        ("fees_inr", "fees_inr"),
        ("turnover_inr", "turnover_inr"),
        ("ending_equity_inr", "ending_equity_inr"),
    ):
        _require(
            abs(float(metrics[compact_key]) - float(legacy[legacy_key])) <= 1e-6,
            f"profile metric differs: {compact_key}",
        )
    _require(
        metrics["nav_sha256"] == legacy["nav_sha256"]
        and metrics["fills_sha256"] == legacy["fills_sha256"]
        and metrics["sessions"] == 2961,
        "profile NAV/fills/session parity failed",
    )
    canonical_metrics = contract["metrics"]
    _require(
        abs(float(canonical_metrics["cagr_pct"]) - float(metrics["net_cagr_pct"]))
        <= 1e-6
        and abs(
            float(canonical_metrics["max_drawdown_pct"])
            + float(metrics["max_drawdown_pct"])
        )
        <= 1e-6
        and abs(
            float(canonical_metrics["win_rate_pct"]) - float(metrics["win_rate_pct"])
        )
        <= 1e-6,
        "profile canonical metrics do not reconcile legacy metrics",
    )
    bench = contract["benchmark_relative"]
    metadata = bench.get("metadata") if isinstance(bench.get("metadata"), dict) else {}
    if bench["status"] == "AVAILABLE":
        coverage = metadata.get("coverage")
        _require(
            metadata.get("basis") == "TOTAL_RETURN"
            and metadata.get("portfolio_basis")
            == "PRICE_RETURN_EXCLUDING_CASH_DIVIDENDS"
            and isinstance(coverage, dict)
            and coverage.get("exact_sessions") is True
            and coverage.get("sessions") == 2961
            and _is_sha256(metadata.get("sha256")),
            "profile benchmark metadata/coverage invalid",
        )
    elif require_benchmark:
        raise ValueError(f"profile benchmark unavailable: {bench.get('reason')}")
    summary: dict[str, Any] = {
        "schema": PROFILE_SCHEMA,
        "verification_date": date.fromisoformat(verification_date).isoformat(),
        "contract_schema": "backtest-performance@v1",
        "read_only_data_root": True,
        "no_network_or_provider_acquisition": True,
        "no_artifact_rewrite": True,
        "benchmark_required": require_benchmark,
        "retained_evidence": {
            "file": retained_path.name,
            "sha256": _sha256_bytes(retained_path.read_bytes()),
        },
        "profile_report": {
            "profile": report["profile"],
            "engine": result["engine"],
            "engine_profile": result["engine_profile"],
            "status": result["status"],
            "synthetic": result["synthetic"],
            "research_only": report["research_only"],
            "scheduled_paper_changed": report["scheduled_paper_changed"],
            "broker_actions": report["broker_actions"],
            "identity": report["identity"],
            "panel": "symmetric_reconstructed_nifty500",
            "sessions": metrics["sessions"],
            "nav_sha256": metrics["nav_sha256"],
            "fills_sha256": metrics["fills_sha256"],
            "legacy_metrics_match": True,
            "canonical_reconciles_legacy": True,
            "legacy_summary": {
                key: metrics[key]
                for key in (
                    "net_cagr_pct",
                    "win_rate_pct",
                    "max_drawdown_pct",
                    "mean_exposure_pct",
                    "fees_inr",
                    "turnover_inr",
                    "ending_equity_inr",
                )
            },
            "canonical": _metric_summary(contract),
        },
        "limitations": [
            "Historical profile route uses the generic matched comparison runner's symmetric reconstructed Nifty 500 panel; corrected-panel Rotation-4 baseline standard/stress verification is recorded separately by the baseline verification mode.",
            "Reporting-only diagnostics; no strategy, execution, policy, promotion, scheduled-paper, broker or live change.",
            "Benchmark total-return evidence includes cash dividends while the portfolio replay is price-only; comparison is conservative for omitted dividends and not dividend-equivalent.",
            "Metrics do not prove skill or authorize promotion or a new backtest window.",
        ],
    }
    canonical = _canonical_json(summary)
    return {**summary, "payload_sha256": _sha256_bytes(canonical.encode())}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--retained-rotation", type=Path, default=DEFAULT_RETAINED)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verification-date", default="2026-12-26")
    parser.add_argument("--require-benchmark", action="store_true")
    parser.add_argument(
        "--mode",
        choices=("baseline", "historical-profile"),
        default="baseline",
    )
    args = parser.parse_args(argv)
    output = args.output.resolve()
    data_root = args.data_root.resolve()
    if output.is_relative_to(data_root):
        raise ValueError("verification output must not be written into the data root")
    if args.mode == "historical-profile":
        payload = run_historical_profile_verification(
            data_root,
            retained_path=args.retained_rotation,
            require_benchmark=args.require_benchmark,
            verification_date=args.verification_date,
        )
    else:
        payload = run_verification(
            data_root,
            retained_path=args.retained_rotation,
            require_benchmark=args.require_benchmark,
            verification_date=args.verification_date,
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, sort_keys=True, allow_nan=False, indent=2) + "\n"
    )
    output.chmod(0o644)
    if args.mode == "historical-profile":
        profile_block = payload["profile_report"]
        summary_print = {
            "schema": payload["schema"],
            "payload_sha256": payload["payload_sha256"],
            "profile": profile_block["profile"],
            "sessions": profile_block["sessions"],
            "benchmark_status": profile_block["canonical"]["benchmark_status"],
        }
    else:
        summary_print = {
            "schema": payload["schema"],
            "payload_sha256": payload["payload_sha256"],
            "window": payload["window"],
            "benchmark_statuses": {
                cost: block["canonical"]["benchmark_status"]
                for cost, block in payload["costs"].items()
            },
        }
    print(json.dumps(summary_print, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
