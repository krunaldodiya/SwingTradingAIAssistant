"""CSV and Markdown report for stock-selection research milestone."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


def _fmt(value: Any, digits: int = 2, suffix: str = "") -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        return f"{value:,.{digits}f}{suffix}"
    return str(value) + suffix


def _csv_value(value: Any) -> Any:
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, sort_keys=True, separators=(",", ":"))
    return value


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("")
        return
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(
            {key: _csv_value(value) for key, value in row.items()} for row in rows
        )


def phase0_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    p0 = result["phase0"]
    rows = [
        {
            "record": "exact_10_to_0_0_0",
            "numerator": p0["exact_10_to_0_0_0"]["numerator"],
            "eligible_starts": p0["exact_10_to_0_0_0"]["eligible_starts"],
            "pct_of_complete_starts": p0["exact_10_to_0_0_0"][
                "percentage_of_complete_starts"
            ],
            "detail": json.dumps(
                {
                    "dates": p0["exact_10_to_0_0_0"]["dates"],
                    "by_year": p0["exact_10_to_0_0_0"]["by_year"],
                }
            ),
        },
        {
            "record": "valid_full_shortlist_starts",
            "numerator": p0["full_shortlist_starts"]["valid_full_starts"],
            "eligible_starts": p0["full_shortlist_starts"][
                "complete_three_scan_windows"
            ],
            "pct_of_complete_starts": None,
            "detail": json.dumps(
                {
                    "censored_end": p0["full_shortlist_starts"][
                        "censored_end_of_sample"
                    ],
                    "censored_unknown": p0["full_shortlist_starts"][
                        "censored_unknown_scan"
                    ],
                    "unknown_reasons": p0["full_shortlist_starts"]["unknown_reasons"],
                }
            ),
        },
    ]
    for key, value in p0["broader_windows"]["consecutive_empty_after_full"].items():
        rows.append(
            {
                "record": f"consecutive_empty_{key}",
                "numerator": value["complete_windows"],
                "eligible_starts": p0["full_shortlist_starts"][
                    "complete_three_scan_windows"
                ],
                "pct_of_complete_starts": value["pct_of_complete_starts"],
                "detail": None,
            }
        )
    for key, value in p0["broader_windows"]["no_new_vs_first_shortlist"].items():
        rows.append(
            {
                "record": f"no_new_vs_first_{key}",
                "numerator": value["complete_windows"],
                "eligible_starts": p0["full_shortlist_starts"][
                    "complete_three_scan_windows"
                ],
                "pct_of_complete_starts": value["pct_of_complete_starts"],
                "detail": None,
            }
        )
    for cost, blocks in p0["broader_windows"]["no_new_vs_baseline_holdings"].items():
        for key, value in blocks.items():
            rows.append(
                {
                    "record": f"no_new_vs_holdings_{key}",
                    "numerator": value["complete_windows"],
                    "eligible_starts": p0["full_shortlist_starts"][
                        "complete_three_scan_windows"
                    ],
                    "pct_of_complete_starts": value["pct_of_complete_starts"],
                    "detail": f"cost={cost}",
                }
            )
    for key in ("no_funded_buys", "no_actual_fills"):
        for cost, value in p0["broader_windows"][key].items():
            rows.append(
                {
                    "record": key,
                    "numerator": value["complete_windows"],
                    "eligible_starts": p0["full_shortlist_starts"][
                        "complete_three_scan_windows"
                    ],
                    "pct_of_complete_starts": value["pct_of_complete_starts"],
                    "detail": f"cost={cost}",
                }
            )
    return rows


def shortlist_size_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    scans = result["phase0"]["scans"]
    rows = [
        {
            "scope": "all",
            "year": None,
            "partial_2026": False,
            "shortlist_size": size,
            "count": scans["shortlist_size_counts"].get(str(size), 0),
        }
        for size in range(11)
    ]
    for year, counts in scans["shortlist_size_by_year"].items():
        rows.extend(
            {
                "scope": "year",
                "year": year,
                "partial_2026": str(year) == "2026",
                "shortlist_size": size,
                "count": counts.get(str(size), 0),
            }
            for size in range(11)
        )
    return rows


def evening_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "day": row["day"],
            "next_session": row.get("next_session"),
            "valid": row["valid"],
            "unknown_reason": row.get("unknown_reason"),
            **{f"funnel_{k}": v for k, v in row["funnel_counts"].items()},
            "raw_ranking": ";".join(row["raw_ranking"]),
            "shortlist": ";".join(row["shortlist"]),
            "next_10_eligible_alternatives": ";".join(
                row["next_10_eligible_alternatives"]
            ),
            "displaced_by_industry": ";".join(
                item["symbol"] for item in row["displaced_by_industry"]
            ),
            "holdings_at_close": ";".join(row["holdings_at_close"]),
            "review_orders_json": json.dumps(row["review_orders"]),
            "executed_fills_json": json.dumps(row["executed_fills"]),
            "next_open_fills_json": json.dumps(row["next_open_fills"]),
            "missed_entries_json": json.dumps(row["missed_entries"]),
            "censored_entries_json": json.dumps(row["censored_entries"]),
        }
        for row in result["evening_records"]
    ]


def phase1_group_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for group, per_cost in result["phase1"]["groups"].items():
        for cost, per_horizon in per_cost.items():
            for horizon, stats in per_horizon.items():
                rows.append(
                    {
                        "group": group,
                        "cost_bps": int(cost),
                        "horizon_sessions": int(horizon),
                        **{
                            key: value
                            for key, value in stats.items()
                            if key
                            not in {
                                "by_year",
                                "by_regime",
                                "group",
                                "cost_bps",
                                "horizon_sessions",
                            }
                        },
                    }
                )
    return rows


def experiment_account_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for arm, block in result["portfolio_experiments"].items():
        for cost, accounts in block["accounts"].items():
            for label, metrics in accounts.items():
                delta = block["deltas"][cost].get(label, {})
                rows.append(
                    {
                        "arm": arm,
                        "cost_bps": int(cost),
                        "account": label,
                        **metrics,
                        **{f"delta_{k}": v for k, v in delta.items()},
                    }
                )
    return rows


def scanner_arm_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for arm, block in result["experimental_scanner_arms"].items():
        criteria = block["criteria"]
        for cost, per_horizon in block["outcomes"].items():
            for horizon, stats in per_horizon.items():
                rows.append(
                    {
                        "arm": arm,
                        "cost_bps": int(cost),
                        "horizon_sessions": int(horizon),
                        "valid_full_shortlist_evenings": block[
                            "valid_full_shortlist_evenings"
                        ],
                        **criteria,
                        **{
                            key: value
                            for key, value in stats.items()
                            if key
                            not in {
                                "by_year",
                                "by_regime",
                                "group",
                                "cost_bps",
                                "horizon_sessions",
                            }
                        },
                    }
                )
    return rows


def monthly_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"cost_bps": int(cost), **row}
        for cost, block in result["monthly_attribution"].items()
        for row in block["months"]
    ]


def winner_loser_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "cost_bps": int(cost),
            "category": category,
            **block[category],
        }
        for cost, block in result["winner_loser_conditions"].items()
        for category in ("all", "winners", "losers")
    ]


def filter_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for arm, block in result["filter_discard_audit"].items():
        rows.append(
            {
                "arm": arm,
                "cost_bps": block.get("cost_bps"),
                **block["counts"],
                "discarded_net_pnl_inr": block["discarded_net_pnl_inr"],
                "discarded_profitable_pnl_inr": block["discarded_profitable_pnl_inr"],
                "discarded_losing_pnl_inr": block["discarded_losing_pnl_inr"],
            }
        )
    return rows


def render_markdown(evidence: dict[str, Any]) -> str:  # noqa: C901 - report template
    result = evidence["result"]
    p0 = result["phase0"]
    lines = [
        "# Stock-selection research · Phase 0 empty scans, Phase 1 scanner comparison and frozen next experiments",
        "",
        "**Status: exploratory reconstructed research only (21 December 2026 IST); no promotion, default switch, paper/live/broker change, and no strategy logic change outside explicitly labelled experimental arms.** Primary panel: corrected Nifty 500 (2015-01-01–2026-12-14, 2,961 sessions; partial 2026 isolated and flagged in year/month tables).",
        "",
        "## Phase 0 — how often does a full shortlist precede 3 empty sessions?",
        "",
        "Definitions are frozen in the long-horizon PRD. A valid scan is the unchanged Rank-First/Selective scanner's up-to-ten `breadth` shortlist before account filters; missing, stale, failed, incomplete or end-of-sample scans are unknown/censored and never counted as zero.",
        "",
        f"- Scans: {_fmt(p0['scans']['valid_scans'], 0)} valid / {_fmt(p0['scans']['unknown_scans'], 0)} unknown of {_fmt(p0['scans']['sessions'], 0)} sessions.",
        f"- Valid full-shortlist starts (size 10): **{_fmt(p0['full_shortlist_starts']['valid_full_starts'], 0)}**; complete three-scan windows: **{_fmt(p0['full_shortlist_starts']['complete_three_scan_windows'], 0)}**; censored end-of-sample {_fmt(p0['full_shortlist_starts']['censored_end_of_sample'], 0)}, unknown scan {_fmt(p0['full_shortlist_starts']['censored_unknown_scan'], 0)}.",
        f"- **Exact 10→0→0→0 sequence:** numerator **{_fmt(p0['exact_10_to_0_0_0']['numerator'], 0)}**, eligible starting dates {_fmt(p0['exact_10_to_0_0_0']['eligible_starts'], 0)}, percentage of complete valid starts **{_fmt(p0['exact_10_to_0_0_0']['percentage_of_complete_starts'], 4)}%**. Matches: {p0['exact_10_to_0_0_0']['dates']}; yearly breakdown: {p0['exact_10_to_0_0_0']['by_year']}.",
        f"- All-cash replay and first-basket matched comparison: **{p0['all_cash_replay']['status']}** with {p0['all_cash_replay']['observations']} observations. Closely matched conditions and evidence are not estimated from an empty sample.",
        "",
        "Shortlist size frequency across all valid scans:",
        "",
        "| Shortlist size | " + " | ".join(str(k) for k in range(11)) + " |",
        "|---|" + "---:|" * 11,
        "| Valid scans | "
        + " | ".join(
            _fmt(p0["scans"]["shortlist_size_counts"].get(str(k), 0), 0)
            for k in range(11)
        )
        + " |",
        "",
        "Broader windows (all denominators are complete valid three-scan windows; broader cases are distinct from the exact event):",
        "",
        "| Broader case | Count | % complete starts |",
        "|---|---:|---:|",
    ]
    for label, block in p0["broader_windows"].items():
        if label in {"consecutive_empty_after_full", "no_new_vs_first_shortlist"}:
            for k, row in block.items():
                lines.append(
                    f"| {label} k={k} | {_fmt(row['complete_windows'], 0)} | {_fmt(row['pct_of_complete_starts'], 3)} |"
                )
        elif label == "no_new_vs_baseline_holdings":
            for cost, rows in block.items():
                for k, row in rows.items():
                    lines.append(
                        f"| {label} cost={cost} k={k} | {_fmt(row['complete_windows'], 0)} | {_fmt(row['pct_of_complete_starts'], 3)} |"
                    )
        else:
            for cost, row in block.items():
                lines.append(
                    f"| {label} cost={cost} | {_fmt(row['complete_windows'], 0)} | {_fmt(row['pct_of_complete_starts'], 3)} |"
                )
    lines += [
        "",
        f"**Conclusion:** the exact 10→0→0→0 pattern occurs in {_fmt(p0['exact_10_to_0_0_0']['numerator'], 0)} of {_fmt(p0['exact_10_to_0_0_0']['eligible_starts'], 0)} eligible complete windows ({_fmt(p0['exact_10_to_0_0_0']['percentage_of_complete_starts'], 4)}%); when the numerator is zero, no all-cash replay or first-basket comparison is estimated from an empty sample and priority proceeds directly to stock-selection improvements. Broader empty/no-new/no-fill frequencies remain recorded separately. Shortlist size 0 is a valid complete scan only when the scanner actually returned no names.",
        "",
        "## Phase 1 — does the current scanner select the better stocks?",
        "",
        f"- Corrected Nifty 500 Rotation-4 baseline parity: **{'PASS' if all(result['baseline_parity'][cost].get('passed') for cost in ('25', '50')) else 'FAIL'}** at both costs; baseline standard {_fmt(result['baseline_replay_metrics']['25']['net_cagr_pct'], 4)}% net CAGR, {_fmt(result['baseline_replay_metrics']['25']['win_rate_pct'], 4)}% win, {_fmt(result['baseline_replay_metrics']['25']['max_drawdown_pct'], 4)}% max DD, ending ₹{_fmt(result['baseline_replay_metrics']['25']['ending_equity_inr'], 2)}; stress {_fmt(result['baseline_replay_metrics']['50']['net_cagr_pct'], 4)}%, {_fmt(result['baseline_replay_metrics']['50']['win_rate_pct'], 4)}%, {_fmt(result['baseline_replay_metrics']['50']['max_drawdown_pct'], 4)}%, ending ₹{_fmt(result['baseline_replay_metrics']['50']['ending_equity_inr'], 2)}.",
        "- Retained Rank-First Daily and pooled/rotating controls are kept in the evidence JSON; V3/V4 reference files are SHA-256 pinned in the evidence; V5 is excluded. Qualification-streak buckets are reused descriptively from the retained rotation experiment JSON (`selective_rotation_allocations_v1.json`, `panels.*.qualification_streaks`) and never feed selection.",
        "- Evening detail (funnel, full raw ranking, final shortlist, next-10 alternatives, industry-displaced names, actual R4 holdings, review orders, same-session fills from the prior review, next-open fills for that decision evening, missed entries and end-of-sample censored orders) is in `stock_selection_evening_records.csv` and the evidence JSON.",
        "",
        "Aggregate scanner funnel counts summed across all decision evenings:",
        "",
    ]
    funnel_labels = {
        "dated_universe": "Dated cohort",
        "missing_series": "Missing series",
        "missing_session": "Missing session",
        "insufficient_history": "Insufficient history",
        "history_session_mismatch": "History calendar mismatch",
        "safety_failed": "Safety rule failed",
        "price_floor": "Raw price below ₹50",
        "below_trend": "Below 200-session trend",
        "zero_volatility": "Zero volatility",
        "nonpositive_momentum": "Non-positive slow momentum",
        "eligible_pool": "Eligible pool",
        "missing_classification": "Missing Industry classification",
        "industry_cap_excluded": "Excluded by two-per-industry cap (whole ranked pool)",
        "beyond_ten_name_shortlist": "Eligible names beyond ten-name shortlist",
        "selected_shortlist": "Selected shortlist names",
        "raw_rank_1_10": "Raw ranks 1–10 records",
        "raw_rank_11_20": "Raw ranks 11–20 records",
        "raw_rank_21_50": "Raw ranks 21–50 records",
    }
    lines += [
        "| Stage | Count across evenings |",
        "|---|---:|",
    ]
    funnel = result.get("scanner_funnel_totals", {})
    for key, label in funnel_labels.items():
        lines.append(f"| {label} | {_fmt(funnel.get(key, 0), 0)} |")
    lines += [
        "",
        "### Scanner funnel and cohort after-cost outcomes",
        "",
        "Outcomes are next executable open (session i+1) to the open 5/10/20 sessions later (session i+1+H), using modeled 25/50 bps delivery costs, a 2.5% baseline-NAV slot, the 3% buy limit, 0.5% prior-value participation cap and event/lock censoring. Each evening is weighted equally: per-evening mean/win rate/average winner-loser/worst-5%-tail/top-trimmed means are computed first and then averaged across evenings (median and p05 are over evening means); sample size shows symbol observations and evenings. Partial fill means filled quantity below reserved quantity across all filled entries regardless of later horizon censoring; reservation below the naive close-price target from fee/limit buffers is reported separately and is not a partial fill. Headline cohort rows are in the cohort CSV; year/regime, new-versus-addition, tail and matched-cell detail are in the JSON, and matched cells have their own Markdown table below.",
        "",
        "| Cohort | Cost | H | Obs | Evenings | Mean net % | Median net % | Win % | Worst 5% mean % | Partial % | Reserved < close % | Missed/censored counts |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for group in (
        "final_shortlist",
        "next_10_eligible_alternatives",
        "raw_rank_1_10",
        "raw_rank_11_20",
        "raw_rank_21_50",
        "raw_industry_displaced_top50",
    ):
        for cost in ("25", "50"):
            for h in ("5", "10", "20"):
                stats = result["phase1"]["groups"][group][cost][h]
                status = stats["status_counts"]
                lines.append(
                    f"| {group} | {cost} | {h} | {_fmt(stats['observations'], 0)} | {_fmt(stats.get('evenings'), 0)} | {_fmt(stats['mean_return_pct'], 4)} | {_fmt(stats['median_return_pct'], 4)} | {_fmt(stats['win_rate_pct'], 2)} | {_fmt(stats['worst_5pct_mean_return_pct'], 3)} | {_fmt(stats['partial_fill_pct'], 2)} | {_fmt(stats.get('reservation_below_close_target_pct'), 2)} | {status} |"
                )
    lines += [
        "",
        "Matched industry × liquidity quintile comparisons (final shortlist minus next-10 eligible alternatives, same evening and cell). Headline mean is the equal-evening mean of each evening's mean matched cell gap; the cell-equal mean weights distinct cells equally, so both are shown with distinct cells, matched cell-days and matched evenings:",
        "",
        "The final decision evening's shortlist rows are included in each cohort as censored/end_of_sample outcomes so status counts reconcile to funnel selected_shortlist; tail-trimmed means use per-evening max(1, ceil(n×5%)) and max(1, ceil(n×1%)); decision-evening appearances are aligned with next-open fills in evening records, with no separate intraday first-appearance latency claim.",
        "",
        "| Cost | H | Distinct cells | Cell-days | Evenings | Mean final−next pp (evening-weighted) | Median pp (evening) | Cell-equal mean pp | Cells ahead | Cell-days ahead | Final/Next unmatched obs |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for cost, per_h in result["phase1"]["matched_industry_liquidity"].items():
        for h, row in per_h.items():
            lines.append(
                f"| {cost} | {h} | {row['matched_distinct_cells']} | {_fmt(row['matched_cell_days'], 0)} | {row['matched_evenings']} | {_fmt(row['mean_final_minus_next_pp'], 3)} | {_fmt(row['median_final_minus_next_pp'], 3)} | {_fmt(row['cell_equal_weight_mean_final_minus_next_pp'], 3)} | {row['cells_final_ahead']} | {row['cell_days_final_ahead']} | {row['final_unmatched']} / {row['next_unmatched']} |"
            )
    lines += [
        "",
        "Final shortlist new-entry versus addition, non-overlapping and tail-dependence statistics are in the JSON; headline cohort rows (including non-overlapping status counts) are in the cohort CSV.",
        "",
        "### Losing months, winner/loser conditions and filter discard",
        "",
        "Monthly FIFO attribution reconciles every month exactly to NAV change: existing-holding component + new-purchase component − fees = monthly NAV change (residual tolerance ₹0.05). Losing-month summary:",
        "",
    ]
    for cost, block in result["monthly_attribution"].items():
        s = block["losing_summary"]
        lines.append(
            f"- Cost {cost} bps: {s['losing_months']} losing months / {s['months']}; existing-holding component ₹{_fmt(s['losing_months_existing_component_inr'], 2)} (realized ₹{_fmt(s['losing_months_realized_existing_inr'], 2)}), new-purchase component ₹{_fmt(s['losing_months_new_purchases_component_inr'], 2)} (realized ₹{_fmt(s['losing_months_realized_new_inr'], 2)}), fees positive cost ₹{_fmt(s['losing_months_fees_inr'], 2)}; max residual ₹{_fmt(s['max_abs_residual_inr'], 6)}."
        )
    lines += [
        "- Full monthly rows including missed-order counts are in `stock_selection_monthly_attribution.csv`.",
        "- Winner/loser pre-entry/pre-exit conditions and proposed-filter discard audit:",
        "",
        "| Cost | Group | Trips | Net P&L ₹ | Entry regime counts | Entry vol counts | Entry raw rank median | Entry streak median | Exit above SMA200 % | Exit 20d return median % |",
        "|---:|---|---:|---:|---|---|---:|---:|---:|---:|",
    ]
    for cost, block in result["winner_loser_conditions"].items():
        for category in ("all", "winners", "losers"):
            row = block[category]
            if not row.get("trips"):
                continue
            lines.append(
                f"| {cost} | {category} | {row['trips']} | {_fmt(row['net_pnl_inr'], 0)} | {row['entry_regime_counts']} | {row['entry_volatility_counts']} | {_fmt(row['entry_raw_rank_median'], 1)} | {_fmt(row['entry_shortlist_streak_median'], 1)} | {_fmt(row['exit_close_above_sma200_pct'], 1)} | {_fmt(row['exit_trailing_20_session_return_median_pct'], 2)} |"
            )
    lines += [
        "",
        "Filter-discard audit computed against the 25 bps baseline closed-trip replay:",
        "",
        "| Filter arm | Cost bps | Discarded trips | Discarded profitable trips | Discarded losing trips | Discarded net P&L ₹ | Discarded profitable P&L ₹ |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for arm, block in result["filter_discard_audit"].items():
        c = block["counts"]
        lines.append(
            f"| {arm} | {block.get('cost_bps')} | {c.get('discarded_trips', 0)} | {c.get('discarded_profitable_trips', 0)} | {c.get('discarded_losing_trips', 0)} | {_fmt(block['discarded_net_pnl_inr'], 0)} | {_fmt(block['discarded_profitable_pnl_inr'], 0)} |"
        )
    lines += [
        "",
        "## Next experiments — frozen single-change arms, sizing and four accounts",
        "",
        "Exact arm definitions and predeclared screens are in the PRD. Scanner final-shortlist 20-session outcomes at 25 bps:",
        "",
        "| Signal arm | Evenings | Mean net % | Baseline mean % | Mean gain pp | Win % | Win gain pp | Promising screen | Discarded profitable trips |",
        "|---|---:|---:|---:|---:|---:|---:|---|---:|",
    ]
    baseline_20 = result["phase1"]["groups"]["final_shortlist"]["25"]["20"]
    for arm, block in result["experimental_scanner_arms"].items():
        stats = block["outcomes"]["25"]["20"]
        criteria = block["criteria"]
        discarded = result["filter_discard_audit"][arm]["counts"].get(
            "discarded_profitable_trips", 0
        )
        lines.append(
            f"| {arm} | {block['valid_full_shortlist_evenings']} | {_fmt(stats['mean_return_pct'], 4)} | {_fmt(baseline_20['mean_return_pct'], 4)} | {_fmt(criteria['standard_25bps_20session_mean_gain_pp'], 4)} | {_fmt(stats['win_rate_pct'], 2)} | {_fmt(criteria['standard_25bps_20session_win_gain_pp'], 4)} | {criteria['promising_predeclared_screen']} | {discarded} |"
        )
    lines += [
        "",
        "Four comparable whole-account accounts (original, sizing E5 only, signal only, both) — net CAGR % / win % / max DD % / ending ₹:",
        "",
        "| Arm | Cost | Original | Sizing only | Signal only | Signal+sizing | Material ≥1 pp improvement(s) | Material ≥1 pp regression(s) | Any pass 25% DD & 15% CAGR? |",
        "|---|---:|---|---|---|---|---|---|---|",
    ]
    for arm, block in result["portfolio_experiments"].items():
        for cost, accounts in block["accounts"].items():

            def cell(name: str, accounts: dict[str, Any] = accounts) -> str:
                m = accounts[name]
                if m.get("status") == "BLOCKED":
                    return f"BLOCKED: {m.get('reason', 'engine refusal')}"
                return f"{_fmt(m['net_cagr_pct'], 4)} / {_fmt(m['win_rate_pct'], 4)} / {_fmt(m['max_drawdown_pct'], 4)} / ₹{_fmt(m['ending_equity_inr'], 0)}"

            material = [
                name
                for name, d in block["deltas"][cost].items()
                if d.get("material_improvement_any_primary")
            ]
            material_regressions = [
                name
                for name, d in block["deltas"][cost].items()
                if d.get("material_regression_any_primary")
            ]
            passes = [
                name
                for name, d in block["deltas"][cost].items()
                if d.get("passes_25pct_drawdown_ceiling")
                and d.get("meets_15pct_fallback_floor")
            ]
            lines.append(
                f"| {arm} | {cost} | {cell('original')} | {cell('sizing_only_E5')} | {cell('signal_only')} | {cell('signal_plus_sizing')} | {', '.join(material) or 'none'} | {', '.join(material_regressions) or 'none'} | {', '.join(passes) or 'none'} |"
            )
    lines += [
        "",
        "A `BLOCKED` account means the unchanged engine refused to mark an unverified holding gap on that altered scanner path; it is not treated as zero return or silently skipped. Full whole-account metrics — expectancy, turnover, fees, company/sector concentration, exposure percentiles and time in the 95–100% band, drawdown/recovery episodes, annual returns, performance excluding 2021 and rolling windows — are in the JSON and account CSV. No experimental arm is promoted. All results are exploratory reconstructed history; repeated looks and multiple arms are disclosed. Any material improvement remains subject to separate pre-registration, out-of-sample validation and the strict 25% drawdown ceiling.",
        "",
        "## Company and sector fundamentals evidence gap",
        "",
        "The retained [filing coverage assessment](../../research/rotation_challenger/NIFTY500_FILING_COVERAGE.md) and its [recovery follow-up](../../research/rotation_challenger/NIFTY500_FILING_RECOVERY_STUDY.md) show the current evidence gap: the initial inventory admitted 948 legacy annual sets across 561 tickers, but a consistency check quarantined 121 allocations and reduced the admitted legacy structured sample to 827 sets. The page-reviewed PDF bridge added 20 fact sets across six issuers (847 sets across 490 tickers) and recovered 302 of 123,930 three-year observations (0.24%, up from zero), while all 1,184 nonempty ranks still failed the predeclared 80% and 10-name per-rank gate; the later recovery study evaluated 88 reviewed PDF fact sets from 32 issuers and 1,037 verified three-year observations but still fails the per-rank gate everywhere, and its single-year overlay passed coverage in only 2015/2023/2024/2025 while all eight overlay accounts trailed matched momentum by 0.11–0.83 pp. Reliable point-in-time sales/earnings growth, operating margin, cash conversion, leverage and valuation panels covering the universe are therefore unavailable; no modern fundamentals were backfilled and no fundamentals portfolio arm is claimed. Price-based work proceeds with the matched price-only baseline above. Exit/retention/trim/replacement-quality experiments beyond the independent E5 sizing arm remain explicitly unresolved and are listed for subsequent pre-registered work rather than fitted post hoc.",
        "",
        "## Evidence files and limitations",
        "",
        "- `stock_selection_research_v1.json` — complete machine-readable evidence and source/input fingerprints",
        "- `stock_selection_research_v1.md` — this report",
        "- `stock_selection_phase0_summary.csv`, `stock_selection_shortlist_sizes.csv`, `stock_selection_evening_records.csv`",
        "- `stock_selection_phase1_cohorts.csv`, `stock_selection_experimental_arms.csv`, `stock_selection_experiment_accounts.csv`",
        "- `stock_selection_monthly_attribution.csv`, `stock_selection_winner_loser_conditions.csv`, `stock_selection_filter_discard.csv`",
        "",
        "Limitations: corrected Nifty 500 exploratory reconstructed membership, static October 2026 Industry proxy for the two-per-industry-per-sleeve rule and reported sector-proxy concentration diagnostics (this rotating experiment does not apply the pooled planner's portfolio-wide 25% sector cap), partial corporate-action evidence, no point-in-time validation or walk-forward holdout; all years inspected; no V5; no live/scheduled/broker changes. The global software-engineering handbook index was unavailable in the environment; the repository canonical adapter and local policies were applied.",
    ]
    return "\n".join(lines) + "\n"


def write_artifacts(evidence: dict[str, Any], output_json: Path) -> dict[str, Path]:
    output_json = Path(output_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    prefix = output_json.with_suffix("")
    result = evidence["result"]
    paths = {
        "json": output_json,
        "markdown": output_json.with_suffix(".md"),
        "phase0": prefix.parent / "stock_selection_phase0_summary.csv",
        "shortlist_sizes": prefix.parent / "stock_selection_shortlist_sizes.csv",
        "evening_records": prefix.parent / "stock_selection_evening_records.csv",
        "phase1_cohorts": prefix.parent / "stock_selection_phase1_cohorts.csv",
        "experimental_scanner_arms": prefix.parent
        / "stock_selection_experimental_arms.csv",
        "experiment_accounts": prefix.parent
        / "stock_selection_experiment_accounts.csv",
        "monthly": prefix.parent / "stock_selection_monthly_attribution.csv",
        "winner_loser": prefix.parent / "stock_selection_winner_loser_conditions.csv",
        "filter_discard": prefix.parent / "stock_selection_filter_discard.csv",
    }
    output_json.write_text(
        json.dumps(evidence, separators=(",", ":"), allow_nan=False) + "\n"
    )
    paths["markdown"].write_text(render_markdown(evidence))
    _write_csv(paths["phase0"], phase0_rows(result))
    _write_csv(paths["shortlist_sizes"], shortlist_size_rows(result))
    _write_csv(paths["evening_records"], evening_rows(result))
    _write_csv(paths["phase1_cohorts"], phase1_group_rows(result))
    _write_csv(paths["experimental_scanner_arms"], scanner_arm_rows(result))
    _write_csv(paths["experiment_accounts"], experiment_account_rows(result))
    _write_csv(paths["monthly"], monthly_rows(result))
    _write_csv(paths["winner_loser"], winner_loser_rows(result))
    _write_csv(paths["filter_discard"], filter_rows(result))
    return paths
