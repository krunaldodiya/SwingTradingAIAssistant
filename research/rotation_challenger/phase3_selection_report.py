"""CSV and Markdown report writer for Phase 3.1–3.2 diagnostics."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

SCHEMA = "phase3-selection-entry-diagnostics@v1"
PARTIAL_SCHEMA = "phase3-selection-entry-partial@v1"
UNFILLED_FILE = "phase3_unfilled_orders.csv"
MISSED_FILE = "phase3_missed_winners.csv"
TIMING_FILE = "phase3_entry_timing.csv"
SELECTION_FILE = "phase3_selection_evidence.csv"
BACKTEST_FILE = "phase3_backtest_arms.csv"


def _csv_value(value: Any) -> Any:
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return value


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("")
        return
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(
            {key: _csv_value(value) for key, value in row.items()} for row in rows
        )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _emit_unfilled_row(
    rows: list[dict[str, Any]],
    cost: str,
    dimension: str,
    value: str | None,
    summary: dict[str, Any],
    block: dict[str, Any],
) -> None:
    states = block.get("fill_states", summary["fill_states"])
    shortfall = block.get("shortfall_states", summary["shortfall_states"])
    shares = block.get("shares", summary["shares"])
    rows.append(
        {
            "cost_bps": int(cost),
            "dimension": dimension,
            "value": value,
            "requested_orders": block.get("requested_orders"),
            "active_requested_orders": block.get("active_requested_orders"),
            "censored_end_of_sample_orders": block.get("censored_end_of_sample_orders"),
            "filled_full": states.get("filled_full"),
            "partial_filled": states.get("partial_filled"),
            "reserved_unfilled": states.get("reserved_unfilled"),
            "unfunded": states.get("unfunded"),
            "fully_reserved": shortfall.get("fully_reserved"),
            "partially_reserved": shortfall.get("partially_reserved"),
            "unfunded_shortfall": shortfall.get("unfunded"),
            "requested_gt_reserved": block.get(
                "requested_gt_reserved_orders",
                summary.get("requested_gt_reserved_orders"),
            ),
            "requested_shares": shares.get("requested"),
            "reserved_shares": shares.get("reserved"),
            "filled_shares": shares.get("filled"),
            "unfilled_shares": shares.get("unfilled"),
            "clipped_before_reservation_shares": shares.get(
                "clipped_before_reservation"
            ),
            "reserved_unfilled_reasons": block.get(
                "reserved_unfilled_reasons",
                summary.get("reserved_unfilled_reasons")
                if dimension == "overall"
                else None,
            ),
        }
    )


def unfilled_csv_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for cost in ("25", "50"):
        summary = result["unfilled_orders"][cost]
        _emit_unfilled_row(rows, cost, "overall", "all", summary, summary)
        for dimension in ("by_kind", "by_year", "by_regime"):
            for value in sorted(summary.get(dimension, {})):
                _emit_unfilled_row(
                    rows, cost, dimension, value, summary, summary[dimension][value]
                )
    return rows


def missed_csv_rows(detail_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in detail_rows:
        outcomes = row["outcomes"]
        flat = {
            key: row.get(key)
            for key in (
                "cost_bps",
                "category",
                "day",
                "sleeve",
                "symbol",
                "kind",
                "regime",
                "requested_qty",
                "reserved_qty",
                "filled_qty",
                "fill_state",
                "shortfall_state",
                "reason",
            )
        }
        for horizon in ("5", "10", "20"):
            outcome = outcomes[horizon]
            flat[f"outcome_{horizon}_status"] = outcome["status"]
            flat[f"outcome_{horizon}_reason"] = outcome["reason"]
            flat[f"outcome_{horizon}_net_return_pct"] = outcome["net_return_pct"]
            flat[f"outcome_{horizon}_above_limit"] = outcome.get("above_limit")
        rows.append(flat)
    return rows


def timing_csv_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for cost in ("25", "50"):
        timing = result["entry_timing"][cost]
        for horizon in ("5", "10", "20"):
            horizon_block = timing["summary"][horizon]
            for arm in ("T1", "C1"):
                for scope in ("equal", "common"):
                    block = horizon_block[arm][scope]
                    arm_block = block["arm"]
                    for metric_name in ("all_opportunity", "filled"):
                        metric = arm_block[metric_name]
                        rows.append(
                            {
                                "cost_bps": int(cost),
                                "horizon_sessions": int(horizon),
                                "arm": arm,
                                "exit_scope": scope,
                                "metric": metric_name,
                                "opportunities": block["opportunities"],
                                "rows": metric.get("rows"),
                                "mean_return_pct": metric.get("mean_return_pct"),
                                "median_return_pct": metric.get("median_return_pct"),
                                "win_rate_pct": metric.get("win_rate_pct"),
                                "baseline_rows": metric.get("baseline_rows"),
                                "baseline_mean_return_pct": metric.get(
                                    "baseline_mean_return_pct"
                                ),
                                "baseline_win_rate_pct": metric.get(
                                    "baseline_win_rate_pct"
                                ),
                                "mean_delta_pp": metric.get("mean_delta_pp"),
                                "win_delta_pp": metric.get("win_delta_pp"),
                                "resolved_nonfill_counts": arm_block[
                                    "resolved_nonfill_counts"
                                ],
                                "unknown_counts": arm_block["unknown_counts"],
                                "censored_counts": arm_block["censored_counts"],
                                "non_overlapping": arm_block.get("non_overlapping"),
                                "bootstrap": arm_block.get("bootstrap"),
                            }
                        )
    return rows


def backtest_csv_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    arms = result["backtest_arms"]
    for cost in ("25", "50"):
        base = arms["baseline"][cost]
        base_metrics = base["metrics"]
        rows.append(
            {
                "arm": "BASELINE_R4",
                "cost_bps": int(cost),
                "ending_equity_inr": base_metrics.get("ending_equity_inr"),
                "net_cagr_pct": base_metrics.get("net_cagr_pct"),
                "win_rate_pct": base_metrics.get("win_rate_pct"),
                "max_drawdown_pct": base_metrics.get("max_drawdown_pct"),
                "drawdown_peak": base_metrics.get("drawdown_peak"),
                "drawdown_trough": base_metrics.get("drawdown_trough"),
                "drawdown_recovery": base_metrics.get("drawdown_recovery"),
                "drawdown_peak_to_recovery_sessions": base_metrics.get(
                    "drawdown_peak_to_recovery_sessions"
                ),
                "mean_exposure_pct": base_metrics.get("mean_exposure_pct"),
                "median_exposure_pct": base_metrics.get("median_exposure_pct"),
                "sessions_95_100_pct": base_metrics.get("sessions_95_100_pct"),
                "fees_inr": base_metrics.get("fees_inr"),
                "turnover_inr": base_metrics.get("turnover_inr"),
                "closed_round_trips": base_metrics.get("closed_round_trips"),
                "sharpe_ratio_rf0": base_metrics.get("sharpe_ratio_rf0"),
                "annual_thresholds": base["annual_thresholds"],
                "bootstrap": base["bootstrap"],
                "deltas": None,
                "gates": None,
                "summary": None,
            }
        )
    for arm in sorted(arms["arms"]):
        arm_block = arms["arms"][arm]
        for cost in ("25", "50"):
            cost_block = arm_block.get("costs", {}).get(cost, {})
            summary = arm_block["summary"]
            if cost_block.get("status") == "BLOCKED":
                rows.append(
                    {
                        "arm": arm,
                        "cost_bps": int(cost),
                        "status": "BLOCKED",
                        "reason": cost_block.get("reason"),
                        "deltas": None,
                        "gates": None,
                        "summary": {
                            "block_stats": arm_block["block_stats"],
                            "disposition": summary["disposition"],
                            "continuation_candidate": summary["continuation_candidate"],
                            "failed_gates": summary["failed_gates"],
                        },
                    }
                )
                continue
            metrics = cost_block["metrics"]
            cost_gates = summary["per_cost"][cost]
            rows.append(
                {
                    "arm": arm,
                    "cost_bps": int(cost),
                    "status": "COMPLETE",
                    "ending_equity_inr": metrics.get("ending_equity_inr"),
                    "net_cagr_pct": metrics.get("net_cagr_pct"),
                    "win_rate_pct": metrics.get("win_rate_pct"),
                    "max_drawdown_pct": metrics.get("max_drawdown_pct"),
                    "drawdown_peak": metrics.get("drawdown_peak"),
                    "drawdown_trough": metrics.get("drawdown_trough"),
                    "drawdown_recovery": metrics.get("drawdown_recovery"),
                    "drawdown_peak_to_recovery_sessions": metrics.get(
                        "drawdown_peak_to_recovery_sessions"
                    ),
                    "mean_exposure_pct": metrics.get("mean_exposure_pct"),
                    "median_exposure_pct": metrics.get("median_exposure_pct"),
                    "sessions_95_100_pct": metrics.get("sessions_95_100_pct"),
                    "fees_inr": metrics.get("fees_inr"),
                    "turnover_inr": metrics.get("turnover_inr"),
                    "closed_round_trips": metrics.get("closed_round_trips"),
                    "sharpe_ratio_rf0": metrics.get("sharpe_ratio_rf0"),
                    "annual_thresholds": cost_block["annual_thresholds"],
                    "bootstrap": cost_block["bootstrap"],
                    "deltas": {
                        "net_cagr_delta_pp": cost_gates["net_cagr_delta_pp"],
                        "win_rate_delta_pp": cost_gates["win_rate_delta_pp"],
                        "drawdown_improvement_pp": cost_gates[
                            "drawdown_improvement_pp"
                        ],
                    },
                    "gates": cost_gates,
                    "summary": {
                        "block_stats": arm_block["block_stats"],
                        "disposition": summary["disposition"],
                        "continuation_candidate": summary["continuation_candidate"],
                        "failed_gates": summary["failed_gates"],
                    },
                }
            )
    return rows


def selection_csv_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    selection = result["selection_evidence"]
    for group, costs in selection.get("cohorts", {}).items():
        for cost, horizons in costs.items():
            for horizon, stats in horizons.items():
                rows.append(
                    {
                        "section": "cohort",
                        "key": f"{group}@{cost}bps@{horizon}s",
                        "detail": stats,
                    }
                )
    for key, costs in (selection.get("matched_final_minus_next") or {}).items():
        rows.append(
            {"section": "matched_final_minus_next", "key": key, "detail": costs}
        )
    for arm, data in (selection.get("arms") or {}).items():
        rows.append({"section": "scanner_arm", "key": arm, "detail": data})
    for cost, block in result["selection_missed_winners"].items():
        for horizon, stats in block["summary"].items():
            rows.append(
                {
                    "section": "selection_missed_winners",
                    "key": f"{cost}bps@{horizon}s",
                    "detail": stats,
                }
            )
    return rows


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        return f"{value:,.{digits}f}"
    return str(value)


def _write_markdown(path: Path, evidence: dict[str, Any]) -> None:  # noqa: C901 - report tables
    result = evidence["result"]
    selection = result["selection_evidence"]
    lines: list[str] = []
    add = lines.append
    add("# Phase 3.1–3.2 selection, entry timing and unfilled-order diagnostics")
    add("")
    add(
        "**Status: exploratory reconstructed history diagnostic only (26 December "
        "2026 IST). No promotion, default switch, scheduled paper, broker or live "
        "change; no baseline or strategy change.**"
    )
    add("")
    add(
        "Window 2015-01-01–2026-12-14 (2,961 sessions, corrected Nifty 500, "
        "Rotation-4 Selective Sizing, ₹10,00,000, 25/50 bps; partial 2026 isolated)."
    )
    add("")
    add("## Baseline and retained #568 selection evidence")
    add("")
    add("| Cost bps | Net CAGR % | Win rate % | Max DD % | Parity |")
    add("|---:|---:|---:|---:|---|")
    for cost in ("25", "50"):
        metrics = (selection.get("baseline_metrics") or {}).get(cost, {})
        parity = (selection.get("baseline_parity") or {}).get(cost, {})
        add(
            f"| {cost} | {_fmt(metrics.get('net_cagr_pct'))} | "
            f"{_fmt(metrics.get('win_rate_pct'))} | "
            f"{_fmt(metrics.get('max_drawdown_pct'))} | "
            f"{_fmt(bool(parity.get('passed')))} |"
        )
    add("")
    add("| Cohort | Cost bps | H | Obs | Evenings | Mean net % | Win % |")
    add("|---|---:|---:|---:|---:|---:|---:|")
    for group in ("final_shortlist", "next_10_eligible_alternatives"):
        for cost in ("25", "50"):
            for horizon in ("5", "10", "20"):
                stats = (
                    selection.get("cohorts", {})
                    .get(group, {})
                    .get(cost, {})
                    .get(horizon)
                )
                if not stats:
                    continue
                add(
                    f"| {group} | {cost} | {horizon} | "
                    f"{_fmt(stats.get('observations'))} | "
                    f"{_fmt(stats.get('evenings'))} | "
                    f"{_fmt(stats.get('mean_return_pct'))} | "
                    f"{_fmt(stats.get('win_rate_pct'))} |"
                )
    add("")
    add("Matched final minus next-10 (carried from #568):")
    add("")
    add(
        "| Cost bps | H | Evening-weighted pp | Cell-equal pp | Cells ahead | Cell-days ahead |"
    )
    add("|---:|---:|---:|---:|---:|---:|")
    matched = selection.get("matched_final_minus_next") or {}
    for cost in ("25", "50"):
        for horizon in ("5", "10", "20"):
            row = (matched.get(cost) or {}).get(horizon) or {}
            if not row:
                continue
            add(
                f"| {cost} | {horizon} | "
                f"{_fmt(row.get('mean_final_minus_next_pp'))} | "
                f"{_fmt(row.get('cell_equal_weight_mean_final_minus_next_pp'))} | "
                f"{_fmt(row.get('cells_final_ahead'))}/"
                f"{_fmt(row.get('matched_distinct_cells'))} | "
                f"{_fmt(row.get('cell_days_final_ahead'))}/"
                f"{_fmt(row.get('matched_cell_days'))} |"
            )
    add("")
    add(
        "Carried #568 scanner arms (all failed the predeclared screen and account gates):"
    )
    add("")
    add("| Arm | Discarded trips 25 | Discard net P&L ₹ | Signal-only 25 CAGR/Win/DD |")
    add("|---|---:|---:|---|")
    for arm, data in sorted((selection.get("arms") or {}).items()):
        discard = data.get("discard_25") or {}
        accounts = data.get("accounts") or {}
        signal = (accounts.get("25") or {}).get("signal_only") or {}
        add(
            f"| {arm} | {_fmt(discard.get('discarded_trips'))} | "
            f"{_fmt(discard.get('discarded_net_pnl_inr'))} | "
            f"{_fmt(signal.get('net_cagr_pct'))} / "
            f"{_fmt(signal.get('win_rate_pct'))} / "
            f"{_fmt(signal.get('max_drawdown_pct'))} |"
        )
    add("")
    add("## Unfilled purchase orders")
    add("")
    add(
        "Disjoint fill states exclude end-of-sample reviews; `unfunded` means "
        "`reserved=0`; `shortfall` counts `requested > reserved` separately."
    )
    add("")
    for cost in ("25", "50"):
        summary = result["unfilled_orders"][cost]
        add(f"### Cost {cost} bps")
        add("")
        add(
            f"- Reviews: {_fmt(summary['review_events'])}; requested orders active: "
            f"{_fmt(summary['active_requested_orders'])}; censored end-of-sample: "
            f"{_fmt(summary['censored_end_of_sample_orders'])}; "
            f"requested > reserved: {_fmt(summary['requested_gt_reserved_orders'])}"
        )
        add(
            f"- Fill states: filled_full={_fmt(summary['fill_states']['filled_full'])}, "
            f"partial_filled={_fmt(summary['fill_states']['partial_filled'])}, "
            f"reserved_unfilled={_fmt(summary['fill_states']['reserved_unfilled'])}, "
            f"unfunded={_fmt(summary['fill_states']['unfunded'])}"
        )
        add(
            f"- Shortfall states: fully_reserved="
            f"{_fmt(summary['shortfall_states']['fully_reserved'])}, "
            f"partially_reserved={_fmt(summary['shortfall_states']['partially_reserved'])}, "
            f"unfunded={_fmt(summary['shortfall_states']['unfunded'])}"
        )
        add(
            f"- Shares: requested={_fmt(summary['shares']['requested'])}, "
            f"reserved={_fmt(summary['shares']['reserved'])}, "
            f"filled={_fmt(summary['shares']['filled'])}, "
            f"unfilled={_fmt(summary['shares']['unfilled'])}, "
            f"clipped_before_reservation="
            f"{_fmt(summary['shares']['clipped_before_reservation'])}"
        )
        add(
            f"- Reserved-unfilled reasons: "
            f"{json.dumps(summary['reserved_unfilled_reasons'], sort_keys=True)}"
        )
        add("")
        add(
            "| Kind | Requested | Active | Filled full | Partial | Reserved unfilled | Unfunded |"
        )
        add("|---|---:|---:|---:|---:|---:|---:|")
        for kind in ("new_entry", "addition"):
            block = summary["by_kind"].get(kind, {})
            states = block.get("fill_states", {})
            add(
                f"| {kind} | {_fmt(block.get('requested_orders'))} | "
                f"{_fmt(block.get('active_requested_orders'))} | "
                f"{_fmt(states.get('filled_full'))} | "
                f"{_fmt(states.get('partial_filled'))} | "
                f"{_fmt(states.get('reserved_unfilled'))} | "
                f"{_fmt(states.get('unfunded'))} |"
            )
        add("")
    add("## Full-account Phase 3 backtest arms (primary)")
    add("")
    add(
        "Frozen corrected Nifty 500 Rotation-4 Selective Sizing account with only "
        "the pre-registered next-open purchase pause applied (existing engine and "
        "all other rules unchanged). Metrics are full-account net results at "
        "25/50 bps; bootstrap intervals are deterministic circular 20-session "
        "block resamples (1,000 draws, seed 20261226) on the replay curve."
    )
    add("")
    arms = result["backtest_arms"]
    add(
        "| Arm | Cost | Net CAGR % | Win % | Max DD % | Peak-Recovery sessions | Mean exp % | Fees ₹ | Turnover ₹ | Closed trips | Positive years | CAGR delta pp | Win delta pp | DD improvement pp | Bootstrap CAGR 95% | Bootstrap DD 95% | Status |"
    )
    add(
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|"
    )
    for cost in ("25", "50"):
        base = arms["baseline"][cost]
        metrics = base["metrics"]
        thresholds = base["annual_thresholds"]
        boot = base["bootstrap"]
        add(
            f"| BASELINE_R4 | {cost} | {_fmt(metrics.get('net_cagr_pct'))} | "
            f"{_fmt(metrics.get('win_rate_pct'))} | "
            f"{_fmt(metrics.get('max_drawdown_pct'))} | "
            f"{_fmt(metrics.get('drawdown_peak_to_recovery_sessions'))} | "
            f"{_fmt(metrics.get('mean_exposure_pct'))} | "
            f"{_fmt(metrics.get('fees_inr'))} | "
            f"{_fmt(metrics.get('turnover_inr'))} | "
            f"{_fmt(metrics.get('closed_round_trips'))} | "
            f"{_fmt(thresholds.get('positive_years'))}/"
            f"{_fmt(thresholds.get('complete_year_count'))} | - | - | - | "
            f"[{_fmt(boot['cagr_pct']['ci95_low'])}, "
            f"{_fmt(boot['cagr_pct']['ci95_high'])}] | "
            f"[{_fmt(boot['max_drawdown_pct']['ci95_low'])}, "
            f"{_fmt(boot['max_drawdown_pct']['ci95_high'])}] | baseline |"
        )
    for arm in sorted(arms["arms"]):
        arm_block = arms["arms"][arm]
        summary = arm_block["summary"]
        for cost in ("25", "50"):
            cost_block = arm_block["costs"].get(cost, {})
            if cost_block.get("status") == "BLOCKED":
                add(
                    f"| {arm} | {cost} | BLOCKED: {cost_block.get('reason')} | - | - | - | - | - | - | - | - | - | - | - | - | - | {summary['disposition']} |"
                )
                continue
            metrics = cost_block["metrics"]
            thresholds = cost_block["annual_thresholds"]
            boot = cost_block["bootstrap"]
            gates = summary["per_cost"][cost]
            add(
                f"| {arm} | {cost} | {_fmt(metrics.get('net_cagr_pct'))} | "
                f"{_fmt(metrics.get('win_rate_pct'))} | "
                f"{_fmt(metrics.get('max_drawdown_pct'))} | "
                f"{_fmt(metrics.get('drawdown_peak_to_recovery_sessions'))} | "
                f"{_fmt(metrics.get('mean_exposure_pct'))} | "
                f"{_fmt(metrics.get('fees_inr'))} | "
                f"{_fmt(metrics.get('turnover_inr'))} | "
                f"{_fmt(metrics.get('closed_round_trips'))} | "
                f"{_fmt(thresholds.get('positive_years'))}/"
                f"{_fmt(thresholds.get('complete_year_count'))} | "
                f"{_fmt(gates['net_cagr_delta_pp'])} | "
                f"{_fmt(gates['win_rate_delta_pp'])} | "
                f"{_fmt(gates['drawdown_improvement_pp'])} | "
                f"[{_fmt(boot['cagr_pct']['ci95_low'])}, "
                f"{_fmt(boot['cagr_pct']['ci95_high'])}] | "
                f"[{_fmt(boot['max_drawdown_pct']['ci95_low'])}, "
                f"{_fmt(boot['max_drawdown_pct']['ci95_high'])}] | "
                f"{summary['disposition']} |"
            )
    add("")
    add("Arm dispositions and failed predeclared gates:")
    add("")
    for arm in sorted(arms["arms"]):
        arm_block = arms["arms"][arm]
        summary = arm_block["summary"]
        add(
            f"- **{arm}**: `{summary['disposition']}`; blocked dates="
            f"{_fmt(arm_block['block_stats']['blocked_dates'])}, blocked symbol-days="
            f"{_fmt(arm_block['block_stats']['blocked_symbol_days'])}; failed gates="
            f"{json.dumps(summary['failed_gates'])}; promotion="
            f"{summary['promotion']}."
        )
    add("")
    add("Complete-year threshold counts (2015–2025; partial 2026 isolated):")
    add("")
    add("| Arm | Cost | Positive | ≥1% | ≥2% | ≥5% | Worst year % | Best year % |")
    add("|---|---:|---:|---:|---:|---:|---:|---:|")
    for cost in ("25", "50"):
        base = arms["baseline"][cost]
        thresholds = base["annual_thresholds"]
        add(
            f"| BASELINE_R4 | {cost} | {_fmt(thresholds['positive_years'])} | "
            f"{_fmt(thresholds['years_ge_1pct'])} | {_fmt(thresholds['years_ge_2pct'])} | "
            f"{_fmt(thresholds['years_ge_5pct'])} | "
            f"{_fmt(thresholds['worst_complete_year_pct'])} | "
            f"{_fmt(thresholds['best_complete_year_pct'])} |"
        )
    for arm in sorted(arms["arms"]):
        for cost in ("25", "50"):
            arm_block = arms["arms"][arm]
            cost_block = arm_block["costs"].get(cost, {})
            if cost_block.get("status") == "BLOCKED":
                continue
            thresholds = cost_block["annual_thresholds"]
            add(
                f"| {arm} | {cost} | {_fmt(thresholds['positive_years'])} | "
                f"{_fmt(thresholds['years_ge_1pct'])} | {_fmt(thresholds['years_ge_2pct'])} | "
                f"{_fmt(thresholds['years_ge_5pct'])} | "
                f"{_fmt(thresholds['worst_complete_year_pct'])} | "
                f"{_fmt(thresholds['best_complete_year_pct'])} |"
            )
    add("")
    add("## Missed winners")
    add("")
    add(
        "Execution-missed winner = active selected purchase order with filled=0 "
        "and observed positive 20-session normalized forward net return; partial "
        "orders and no-order new candidates are separate categories. No rupee NAV "
        "impact is claimed."
    )
    add("")
    add(
        "| Cost bps | Category | H | Rows | Observed | Winners | Win % | Mean net % | Median net % | Censored | Unknown |"
    )
    add("|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for cost in ("25", "50"):
        missed = result["missed_winners"][cost]
        for category in ("missed_order", "partial", "no_order"):
            for horizon in ("5", "10", "20"):
                stats = missed["summary"][category][horizon]
                add(
                    f"| {cost} | {category} | {horizon} | {_fmt(stats['rows'])} | "
                    f"{_fmt(stats['observed'])} | {_fmt(stats['winners'])} | "
                    f"{_fmt(stats['win_rate_pct'])} | "
                    f"{_fmt(stats['mean_return_pct'])} | "
                    f"{_fmt(stats['median_return_pct'])} | "
                    f"{_fmt(stats['censored'])} | {_fmt(stats['unknown'])} |"
                )
        denom = missed["denominators"]
        add(
            f"| {cost} | denominators | - | active new-entry requested="
            f"{_fmt(denom['active_requested_new_entry_orders'])}; missed new-entry="
            f"{_fmt(denom['missed_new_entry_orders'])}; partial="
            f"{_fmt(denom['partial_new_entry_orders'])}; no-order="
            f"{_fmt(denom['no_order_new_candidates'])} | | | | | | | |"
        )
    add("")
    add("Selection-missed next-10 alternatives (not unfilled orders):")
    add("")
    add(
        "| Cost bps | H | Rows | Observed | Winners | Win % | Mean net % | Distinct symbols |"
    )
    add("|---:|---:|---:|---:|---:|---:|---:|---:|")
    for cost in ("25", "50"):
        selection_missed = result["selection_missed_winners"][cost]["summary"]
        for horizon in ("5", "10", "20"):
            stats = selection_missed[horizon]
            add(
                f"| {cost} | {horizon} | {_fmt(stats['rows'])} | "
                f"{_fmt(stats['observed'])} | {_fmt(stats['winners'])} | "
                f"{_fmt(stats['win_rate_pct'])} | "
                f"{_fmt(stats['mean_return_pct'])} | "
                f"{_fmt(stats['distinct_symbols'])} |"
            )
    add("")
    add("## Entry timing and confirmation matched-order tests")
    add("")
    add(
        "Identical baseline R4 new-entry fills; T1 waits one session, C1 also "
        "requires T+1 close > decision close. Resolved rule non-fills count as 0% "
        "in all-opportunity means; unknown/censored rows are excluded. Diagnostic "
        "only; no whole-account NAV or promotion claim."
    )
    add("")
    for cost in ("25", "50"):
        timing = result["entry_timing"][cost]
        add(f"### Cost {cost} bps")
        add("")
        add(
            f"- Baseline buy fills: {_fmt(timing['counts']['baseline_buy_fills'])}; "
            f"new-entry fills: {_fmt(timing['counts']['baseline_new_entry_fills'])}; "
            f"additions excluded: {_fmt(timing['counts']['baseline_additions_excluded'])}"
        )
        add("")
        add(
            "| H | Arm | Scope | Opportunities | Arm rows | Arm mean % | Baseline mean % | Mean delta pp | Arm win % | Baseline win % | Filled rows | Non-fills | Unknown | Censored |"
        )
        add("|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|")
        for horizon in ("5", "10", "20"):
            for arm in ("T1", "C1"):
                for scope in ("equal", "common"):
                    block = timing["summary"][horizon][arm][scope]
                    metric = block["arm"]["all_opportunity"]
                    arm_block = block["arm"]
                    add(
                        f"| {horizon} | {arm} | {scope} | "
                        f"{_fmt(block['opportunities'])} | "
                        f"{_fmt(metric.get('rows'))} | "
                        f"{_fmt(metric.get('mean_return_pct'))} | "
                        f"{_fmt(metric.get('baseline_mean_return_pct'))} | "
                        f"{_fmt(metric.get('mean_delta_pp'))} | "
                        f"{_fmt(metric.get('win_rate_pct'))} | "
                        f"{_fmt(metric.get('baseline_win_rate_pct'))} | "
                        f"{_fmt(arm_block['filled'].get('rows'))} | "
                        f"{json.dumps(arm_block['resolved_nonfill_counts'], sort_keys=True)} | "
                        f"{_fmt(sum(arm_block['unknown_counts'].values()))} | "
                        f"{_fmt(sum(arm_block['censored_counts'].values()))} |"
                    )
        add("")
    add("## Uncertainty and limitations")
    add("")
    add(
        "Deterministic circular block bootstrap over decision-day order "
        "(20-session blocks, 1,000 resamples, seed 20261226) is reported in JSON/CSV "
        "for primary 20-session missed-winner means and timing deltas."
    )
    add("")
    add(
        "- Exploratory reconstructed corrected Nifty 500 history; incomplete "
        "point-in-time membership/identity/actions/calendar and static October 2026 "
        "Industry proxy; no unseen walk-forward validation."
    )
    add(
        "- Missed-winner and timing figures are normalized opportunity diagnostics, "
        "not portfolio P&L, not avoidable profit and not a promotion signal. No "
        "cash, replacement, compounding or tax modeling is performed."
    )
    add(
        "- Partial 2026 is isolated in year tables; benchmarks/alpha are out of "
        "scope and remain owned by backtest reporting. No scheduled/paper/broker/live change."
    )
    add("")
    add("## Evidence files")
    add("")
    for entry in evidence["evidence_files"]:
        add(f"- `{entry['path']}` — SHA-256 `{entry['sha256']}`")
    path.write_text("\n".join(lines) + "\n")


def write_artifacts(partial: dict[str, Any], output_json: Path) -> dict[str, Path]:
    output_json = Path(output_json)
    if partial.get("schema") != PARTIAL_SCHEMA:
        raise ValueError("invalid Phase 3 partial schema")
    result = partial["result"]
    details = partial.get("detail_rows") or {}
    output_json.parent.mkdir(parents=True, exist_ok=True)
    csv_paths = {
        "unfilled": output_json.parent / UNFILLED_FILE,
        "missed": output_json.parent / MISSED_FILE,
        "timing": output_json.parent / TIMING_FILE,
        "selection": output_json.parent / SELECTION_FILE,
        "backtest": output_json.parent / BACKTEST_FILE,
    }
    write_csv(csv_paths["unfilled"], unfilled_csv_rows(result))
    write_csv(csv_paths["missed"], missed_csv_rows(details.get("missed_winners", [])))
    write_csv(csv_paths["timing"], timing_csv_rows(result))
    write_csv(csv_paths["selection"], selection_csv_rows(result))
    write_csv(csv_paths["backtest"], backtest_csv_rows(result))
    evidence_files = [
        {"path": path.name, "sha256": _sha256(path)} for path in csv_paths.values()
    ]
    evidence = {
        "schema": SCHEMA,
        "status": "EXPLORATORY_RECONSTRUCTED_HISTORY_DIAGNOSTIC",
        "window": ["2015-01-01", "2026-12-14"],
        "capital_inr": 1_000_000.0,
        "cost_levels_bps": [25, 50],
        "panel": "corrected_nifty500",
        "result": result,
        "definitions": {
            "selection": "retained #568 E1-E4/matched controls carried and re-validated; no new selection arm",
            "unfilled_orders": "disjoint fill states (filled_full/partial_filled/reserved_unfilled/unfunded) among active requested purchase orders; shortfall states reported separately; end-of-sample censored excluded from active fill states",
            "missed_winners": "active requested execution-missed order filled=0 with observed positive 20-session normalized next-open-to-open after-cost return; partial and no-order candidates separate; no rupee portfolio impact",
            "normalized_outcome": "hypothetical T+1 open to T+1+H open one-share net return after modeled delivery costs; action/lock/missing/censored marked unknown/censored never zero; above-limit flagged separately",
            "full_account_arms": "frozen R4 engine replayed with only next-open purchase pauses merged into existing entry_blocked dates; T_EXTENSION_PAUSE blocks close above trailing 20-session mean+2 population std; C_SMA20_CONFIRMATION blocks close <= 20-session SMA or unavailable history; sells/exits/rankings/sizing/cash unchanged; full portfolio_metrics and deterministic curve bootstrap reported with predeclared disposition and no promotion",
            "entry_timing": "identical baseline R4 new-entry fills; T1 delays one session with refreshed 3% limit; C1 also requires T+1 close > decision close; resolved rule non-fills=0 in all-opportunity means; unknown/censored excluded; equal and common-calendar exits; row-weighted and non-overlapping date views",
            "uncertainty": "deterministic circular block bootstrap, 20-session blocks, 1000 resamples, seed 20261226 over decision-day order",
        },
        "disclosures": {
            "research_only": True,
            "promotion": "none; diagnostic only; timing arms require separate pre-registered whole-account replay and gates",
            "partial_2026": "December 2026 through 14 December is partial and isolated",
            "membership": "reconstructed, incomplete dated membership; static October 2026 Industry proxy; not point-in-time or walk-forward",
            "corporate_actions": "partial retained action/lock evidence; in-window events censor normalized outcomes",
            "no_portfolio_claim": "normalized opportunity diagnostics do not model cash, replacement, compounding or taxes",
        },
        "evidence_files": evidence_files,
        "metadata": {
            "source_fingerprints": partial["source_fingerprints"],
            "stock_selection_evidence": partial["stock_selection_evidence"],
            "partial_schema": PARTIAL_SCHEMA,
        },
    }
    output_json.write_text(
        json.dumps(evidence, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    markdown_path = output_json.with_suffix(".md")
    _write_markdown(markdown_path, evidence)
    result_paths = {
        "json": output_json,
        "markdown": markdown_path,
        **csv_paths,
    }
    return result_paths
