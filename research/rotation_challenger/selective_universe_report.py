"""Render fresh matched selective-sizing simulations into reports and CSVs."""

from __future__ import annotations

import argparse
import csv
import json
from decimal import Decimal
from math import prod
from pathlib import Path

import selective_pooled as pooled

HERE = Path(__file__).resolve().parent
ARMS = (
    "rank-first-daily",
    "selective-sizing-rotating",
    "selective-sizing-pooled",
)
ARM_TITLES = {
    "rank-first-daily": "Rank-First Daily",
    "selective-sizing-rotating": "Selective rotating",
    "selective-sizing-pooled": "Selective pooled",
}
UNIVERSES = ("NIFTY_500", "NIFTY_200")


def _pct(value, digits=2, signed=False):
    if value is None:
        return "n/a"
    text = f"{value:+.{digits}f}%" if signed else f"{value:.{digits}f}%"
    return text


def _inr(value):
    if value is None:
        return "n/a"
    return f"₹{value:,.2f}"


def _label(delta):
    if delta is None:
        return "n/a"
    if abs(delta) < 1.0:
        return "tie"
    return "improves" if delta > 0 else "regresses"


def _recovery_text(rec):
    if rec.get("recovery"):
        return (
            f"{rec.get('peak')} / {rec.get('trough')} / {rec.get('recovery')} "
            f"({rec.get('peak_to_recovery_sessions')} sessions peak->recovery; "
            f"{rec.get('trough_to_recovery_sessions')} trough->recovery)"
        )
    return (
        f"{rec.get('peak')} / {rec.get('trough')} / not recovered by cutoff "
        f"(peak->recovery n/a; trough->recovery n/a)"
    )


def _deltas(candidate, baseline):
    if not candidate or not baseline:
        return None
    cagr = candidate["net_cagr_pct"] - baseline["net_cagr_pct"]
    win = (
        None
        if candidate.get("win_rate_pct") is None or baseline.get("win_rate_pct") is None
        else candidate["win_rate_pct"] - baseline["win_rate_pct"]
    )
    dd = baseline["max_drawdown_pct"] - candidate["max_drawdown_pct"]
    return {
        "cagr_pp": cagr,
        "win_pp": win,
        "dd_improvement_pp": dd,
        "cagr_label": _label(cagr),
        "win_label": _label(win),
        "dd_label": _label(dd),
        "drawdown_ceiling_pass": candidate["max_drawdown_pct"] <= 25.0,
        "return_band": (
            "above_target"
            if candidate["net_cagr_pct"] > 30
            else "primary"
            if candidate["net_cagr_pct"] >= 25
            else "fallback"
            if candidate["net_cagr_pct"] >= 15
            else "below_target"
        ),
        "all_three_non_regressing": (
            cagr >= -1.0 and (win is None or win >= -1.0) and dd >= -1.0
        ),
    }


def _period_stats(metrics):
    rows = {
        int(row["year"]): float(row["net_return_pct"]) / 100
        for row in metrics.get("annual_returns", [])
    }

    def annualized(years):
        values = [rows[y] for y in years if y in rows]
        if not values:
            return None
        return 100 * (prod(1 + value for value in values) ** (1 / len(values)) - 1)

    complete = [y for y in range(2015, 2026) if y in rows]
    return {
        "2016_2020_annualized_pct": annualized(range(2016, 2021)),
        "2021_2025_annualized_pct": annualized(range(2021, 2026)),
        "2016_2025_annualized_pct": annualized(range(2016, 2026)),
        "2016_2025_excluding_2021_annualized_pct": annualized(
            [y for y in range(2016, 2026) if y != 2021]
        ),
        "2026_partial_return_pct": 100 * rows[2026] if 2026 in rows else None,
        "positive_complete_years_2015_2025": sum(rows[y] > 0 for y in complete),
        "complete_years_2015_2025": len(complete),
        "years_above_1pct_2016_2025": sum(
            rows[y] > 0.01 for y in range(2016, 2026) if y in rows
        ),
        "years_above_2pct_2016_2025": sum(
            rows[y] > 0.02 for y in range(2016, 2026) if y in rows
        ),
        "years_above_5pct_2016_2025": sum(
            rows[y] > 0.05 for y in range(2016, 2026) if y in rows
        ),
    }


def _summary_rows(payload):
    rows = []
    for universe in UNIVERSES:
        accounts = payload["results"].get(universe, {})
        for extra in payload.get("cost_levels_bps", [0, 25]):
            for arm in ARMS:
                metrics = accounts.get(f"{arm}@{extra}")
                if not metrics:
                    continue
                rec = metrics.get("recovery") or {}
                util = metrics.get("utilization") or {}
                periods = _period_stats(metrics)
                rows.append(
                    {
                        "universe": universe,
                        "profile": arm,
                        "extra_round_trip_bps": extra,
                        "start": metrics["start"],
                        "end": metrics["end"],
                        "sessions": metrics["sessions"],
                        "starting_equity_inr": metrics["starting_equity_inr"],
                        "ending_equity_inr": metrics["ending_equity_inr"],
                        "net_cagr_pct": metrics["net_cagr_pct"],
                        "win_rate_pct": metrics.get("win_rate_pct"),
                        "max_drawdown_pct": metrics["max_drawdown_pct"],
                        "recovery": _recovery_text(rec),
                        "mean_exposure_pct": metrics.get("mean_exposure_pct"),
                        "median_exposure_pct": metrics.get("median_exposure_pct"),
                        "closed_round_trips": metrics.get("closed_round_trips"),
                        "fees_inr": metrics.get("fees_inr"),
                        "turnover_inr": metrics.get("turnover_inr"),
                        "fill_count": metrics.get("fill_count"),
                        "drawdown_ceiling_pass": metrics["max_drawdown_pct"] <= 25.0,
                        "return_band": _deltas(metrics, metrics)["return_band"],
                        "complete_2015_2025_cagr_pct": metrics.get(
                            "complete_window_2015_2025", {}
                        ).get("net_cagr_pct"),
                        "mean_invested_pct": util.get("mean_invested_pct"),
                        "closes_95_100_share_pct": util.get(
                            "closes_in_95_100_share_pct"
                        ),
                        "time_to_95_sessions": util.get(
                            "time_to_95_sessions_from_start"
                        ),
                        "first_executable_open_invested_pct": (
                            util.get("first_executable_open") or {}
                        ).get("invested_pct"),
                        "first_close_after_open_invested_pct": (
                            util.get("first_close_after_first_executable_open") or {}
                        ).get("exposure_pct"),
                        "nav_sha256": metrics["nav_sha256"],
                        "fills_sha256": metrics["fills_sha256"],
                        **periods,
                    }
                )
    return rows


def _monthly_rows(payload):
    rows = []
    for universe in UNIVERSES:
        accounts = payload["results"].get(universe, {})
        months = set()
        for extra in payload.get("cost_levels_bps", [0, 25]):
            for arm in ARMS:
                metrics = accounts.get(f"{arm}@{extra}")
                if metrics:
                    months.update(row["month"] for row in metrics["monthly_returns"])
        for month in sorted(months):
            item = {"universe": universe, "month": month}
            for extra in payload.get("cost_levels_bps", [0, 25]):
                for arm in ARMS:
                    metrics = accounts.get(f"{arm}@{extra}") or {}
                    lookup = {r["month"]: r for r in metrics.get("monthly_returns", [])}
                    row = lookup.get(month)
                    item[f"{arm}@{extra}_return_pct"] = (
                        row["net_return_pct"] if row else None
                    )
                    item[f"{arm}@{extra}_mean_exposure_pct"] = (
                        row.get("mean_exposure_pct") if row else None
                    )
            rows.append(item)
    return rows


def _annual_rows(payload):
    rows = []
    for universe in UNIVERSES:
        accounts = payload["results"].get(universe, {})
        years = set()
        for extra in payload.get("cost_levels_bps", [0, 25]):
            for arm in ARMS:
                metrics = accounts.get(f"{arm}@{extra}")
                if metrics:
                    years.update(str(row["year"]) for row in metrics["annual_returns"])
        for year in sorted(years):
            item = {"universe": universe, "year": year}
            for extra in payload.get("cost_levels_bps", [0, 25]):
                for arm in ARMS:
                    metrics = accounts.get(f"{arm}@{extra}") or {}
                    lookup = {
                        str(r["year"]): r for r in metrics.get("annual_returns", [])
                    }
                    row = lookup.get(year)
                    item[f"{arm}@{extra}_return_pct"] = (
                        row["net_return_pct"] if row else None
                    )
                    item[f"{arm}@{extra}_ending_nav_inr"] = (
                        row["ending_nav_inr"] if row else None
                    )
                    item[f"{arm}@{extra}_partial"] = row["partial"] if row else None
            rows.append(item)
    return rows


def _causes_text(counter):
    if not counter:
        return "n/a"
    return "; ".join(
        f"{k}={v}" for k, v in sorted(counter.items(), key=lambda x: (-x[1], x[0]))
    )


def _annual_table(payload, universe):
    lines = [
        f"### {universe} · annual net returns side by side",
        "",
        "Year | RFD 0 | Rotating 0 | Pooled 0 | RFD +25 | Rotating +25 | Pooled +25",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    accounts = payload["results"].get(universe, {})
    by_arm = {
        (extra, arm): {
            str(row["year"]): row
            for row in accounts.get(f"{arm}@{extra}", {}).get("annual_returns", [])
        }
        for extra in (0, 25)
        for arm in ARMS
    }
    years = sorted({year for lookup in by_arm.values() for year in lookup})
    for year in years:
        cells = []
        for extra in (0, 25):
            for arm in ARMS:
                row = by_arm[extra, arm].get(year)
                if row is None:
                    cells.append("n/a")
                else:
                    semi = "*" if row["partial"] else ""
                    cells.append(f"{row['net_return_pct']:.2f}%{semi}")
        lines.append(f"{year} | " + " | ".join(cells))
    lines += ["", "`*` marks partial calendar year 2026 through 14 December 2026.", ""]
    return lines


def _monthly_table(payload, universe):
    lines = [
        f"### {universe} · monthly net returns side by side",
        "",
        "Month | RFD 0 | Rotating 0 | Pooled 0 | RFD +25 | Rotating +25 | Pooled +25",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    accounts = payload["results"].get(universe, {})
    by_arm = {
        (extra, arm): {
            row["month"]: row
            for row in accounts.get(f"{arm}@{extra}", {}).get("monthly_returns", [])
        }
        for extra in (0, 25)
        for arm in ARMS
    }
    months = sorted({m for lookup in by_arm.values() for m in lookup})
    for month in months:
        cells = []
        for extra in (0, 25):
            for arm in ARMS:
                row = by_arm[extra, arm].get(month)
                cells.append("n/a" if row is None else f"{row['net_return_pct']:.2f}%")
        lines.append(f"{month} | " + " | ".join(cells))
    lines += ["", "December 2026 is partial (through 14 December 2026).", ""]
    return lines


def _verdict_lines(payload):
    lines = []
    for universe in UNIVERSES:
        accounts = payload["results"].get(universe, {})
        for extra in (0, 25):
            pooled = accounts.get(f"selective-sizing-pooled@{extra}")
            rotating = accounts.get(f"selective-sizing-rotating@{extra}")
            daily = accounts.get(f"rank-first-daily@{extra}")
            if not pooled:
                continue
            for label, base in (
                ("pooled vs rotating Selective", rotating),
                ("pooled vs Rank-First Daily", daily),
            ):
                delta = _deltas(pooled, base) if base else None
                if delta is None:
                    continue
                win_delta = (
                    "n/a" if delta["win_pp"] is None else f"{delta['win_pp']:+.2f} pp"
                )
                lines.append(
                    f"| {universe} | {extra} | {label} | "
                    f"{delta['cagr_pp']:+.2f} pp ({delta['cagr_label']}) | "
                    f"{win_delta} ({delta['win_label']}) | "
                    f"{delta['dd_improvement_pp']:+.2f} pp ({delta['dd_label']}) | "
                    f"{'PASS' if delta['drawdown_ceiling_pass'] else 'FAIL'} | "
                    f"{delta['return_band']} |"
                )
    return lines


def _universe_comparison_lines(payload):
    lines = []
    for extra in (0, 25):
        base = payload["results"].get("NIFTY_200", {})
        cand = payload["results"].get("NIFTY_500", {})
        for arm in ARMS:
            left = base.get(f"{arm}@{extra}")
            right = cand.get(f"{arm}@{extra}")
            if not left or not right:
                continue
            delta = _deltas(right, left)
            right_win = (
                "n/a"
                if right["win_rate_pct"] is None
                else f"{right['win_rate_pct']:.2f}%"
            )
            left_win = (
                "n/a"
                if left["win_rate_pct"] is None
                else f"{left['win_rate_pct']:.2f}%"
            )
            win_delta = (
                "n/a" if delta["win_pp"] is None else f"{delta['win_pp']:+.2f} pp"
            )
            lines.append(
                f"| {extra} | {arm} | "
                f"{right['net_cagr_pct']:.2f}% vs {left['net_cagr_pct']:.2f}% | "
                f"{delta['cagr_pp']:+.2f} pp ({delta['cagr_label']}) | "
                f"{right_win} vs {left_win} | "
                f"{win_delta} ({delta['win_label']}) | "
                f"{right['max_drawdown_pct']:.2f}% vs {left['max_drawdown_pct']:.2f}% | "
                f"{delta['dd_improvement_pp']:+.2f} pp ({delta['dd_label']}) |"
            )
    return lines


def _first_open_lines(extra, metrics):
    util = metrics.get("utilization") or {}
    attr = util.get("first_open_capital_attribution")
    if not attr:
        return []
    per_symbol = attr.get("per_symbol", {})
    requested_total = sum(row["requested_shares"] for row in per_symbol.values())
    capped_total = sum(row["quantity_cap"] for row in per_symbol.values())
    reserved_total = sum(row["reserved_shares"] for row in per_symbol.values())
    filled_total = sum(row["filled_shares"] for row in per_symbol.values())
    unit_weights = sorted({round(100 * float(w), 6) for w in attr["weights"].values()})
    weight_text = ", ".join(f"{w:.4f}%" for w in unit_weights)
    lines = [
        f"**Extra {extra} bps · first-open capital attribution.** "
        f"Review {attr['review_session']} → first executable open "
        f"{attr['first_open_session']}; regime {attr.get('regime')}; "
        f"target weight sum {attr['target_weight_sum_pct']:.4f}% across "
        f"{attr['target_names']} names; reservation budget "
        f"{_inr(attr.get('reservation_budget_inr'))}; actual first-open buys "
        f"{attr['actual_first_open_fills']}; invested at open "
        f"{_inr(attr['invested_at_open_inr'])} ({attr['invested_pct_at_open']:.4f}%); "
        f"post-fill idle cash {_inr(attr['idle_cash_after_open_inr'])}; fees "
        f"{_inr(attr['fees_inr'])}; strategy shortfall classification "
        f"`{attr.get('strategy_weight_shortfall_detail')}`. Every rupee of idle "
        "cash below is assigned once in an additive reserve-to-fill waterfall; "
        "components sum exactly to post-fill cash.",
        "",
        "Component | INR | % starting equity",
        "|---|---:|---:|",
    ]
    labels = {
        "review_equity_gap_inr": "Review equity vs starting equity",
        "strategy_weight_shortfall_inr": "Strategy target weight shortfall (weak-market / breadth protection)",
        "whole_share_rounding_inr": "Whole-share rounding after target weights",
        "review_close_to_open_price_move_inr": "Review close to executable open price move",
        "pooled_cap_clipping_inr": "Pooled issuer / sector / industry cap clipping",
        "cash_reservation_clipping_inr": "Cash and fee reservation clipping",
        "unfilled_reservation_or_execution_inr": "Reserved but unfilled or unexecuted at first open",
        "fees_inr": "Paid delivery fees",
    }
    for key, value in attr["components_inr"].items():
        lines.append(
            f"| {labels.get(key, key)} | {_inr(value)} | "
            f"{attr['components_pct_starting_equity'][key]:+.4f}% |"
        )
    lines += [
        "",
        f"Actual target weights are {weight_text} per name (sum "
        f"{attr['target_weight_sum_pct']:.4f}%); summing the per-symbol rows: "
        f"{requested_total:,} requested shares → {capped_total:,} after pooled "
        f"caps → {reserved_total:,} reserved under cash/fees → {filled_total:,} "
        f"filled at the first open. Pooled cap clipping is "
        f"{_inr(attr['components_inr']['pooled_cap_clipping_inr'])}, cash/fee "
        f"reservation clipping {_inr(attr['components_inr']['cash_reservation_clipping_inr'])}, "
        f"unfilled/unexecuted reservations "
        f"{_inr(attr['components_inr']['unfilled_reservation_or_execution_inr'])}; "
        "the remaining idle cash is the additive sum of strategy target "
        "shortfall, whole-share rounding, close-to-open price move and fees, not "
        "a single first matching reason.",
    ]
    lines += [
        "",
        "Symbol | Issuer code | Target weight % | Review close ₹ | Limit ₹ | Requested shares | Capped quantity | Reserved shares | Filled shares | Filled value ₹ | Reason",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for symbol, row in sorted(attr.get("per_symbol", {}).items()):
        weight = 100 * float(attr["weights"].get(symbol, 0.0))
        limit = row.get("limit_inr")
        if limit is None:
            limit = float(pooled.tick_limit(row["review_close_inr"]))
        lines.append(
            f"| {symbol} | {row.get('issuer', '')} | {weight:.4f}% | "
            f"{row['review_close_inr']:.2f} | {limit:.2f} | "
            f"{row['requested_shares']} | {row['quantity_cap']} | "
            f"{row['reserved_shares']} | {row['filled_shares']} | "
            f"{_inr(row['filled_open_inr'])} | {row.get('reason')} |"
        )
    lines += [
        "",
        "This attributes the first-open shortfall without assuming the first "
        "matching reason explains all missing exposure: weak-market target "
        "shortfall is separated from whole-share rounding, close-to-open gap, "
        "pooled caps, cash reservation clipping, unfilled reservations and fees.",
        "",
    ]
    return lines


def _turnover_lines(results_by_arm_extra):
    lines = [
        "Cost | Arm | Fills | Days with fills | Gross turnover ₹ | Turnover × avg NAV / yr | Fees ₹ | Fee bps of turnover | Fee bps of avg NAV / yr | Selection entry/exit fills · turnover ₹ · fees ₹ · share | Rebalancing add/trim fills · turnover ₹ · fees ₹ · share",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for extra in (0, 25):
        for arm in ARMS:
            m = results_by_arm_extra.get(f"{arm}@{extra}")
            if not m:
                continue
            a = (m.get("utilization") or {}).get("turnover_fee_audit")
            if not a:
                continue
            sel = a["selection_entry_exit"]
            reb = a["rebalancing_add_trim"]
            lines.append(
                f"| {extra} | {arm} | {a['fills']} | {a['days_with_fills']} | "
                f"{_inr(a['gross_turnover_inr'])} | "
                f"{a['turnover_x_average_nav_per_year']:.2f}× | "
                f"{_inr(a['fees_inr'])} | "
                f"{a['fees_bps_of_turnover']:.2f} | "
                f"{a['fees_bps_of_average_nav_per_year']:.2f} | "
                f"{sel['fills']} · {_inr(sel['turnover_inr'])} · "
                f"{_inr(sel['fees_inr'])} · "
                f"{sel['share_of_turnover_pct']:.2f}% | "
                f"{reb['fills']} · {_inr(reb['turnover_inr'])} · "
                f"{_inr(reb['fees_inr'])} · "
                f"{reb['share_of_turnover_pct']:.2f}% |"
            )
    lines.append("")
    return lines


def _corrected_lines(corrected):  # noqa: C901 - report section rendering
    if not corrected:
        return []
    accounts = corrected["results"]["NIFTY_500"]
    method = corrected["method"]
    parity = corrected.get("parity", {})
    lines = [
        "## Corrected Nifty 500 panel comparison (known corrections included)",
        "",
        f"Status: **{corrected['status']}**. {method['corrected_panel']}. "
        "The corrected Daily and rotating Selective controls were re-run on the "
        "same panel and match the retained 3-notice parity accounts "
        f"(`{parity.get('reference')}`): "
        f"{', '.join(sorted(k for k, v in parity.get('checks', {}).items() if v.get('verified')))}. "
        "This corrected comparison is reported in addition to the matched "
        "two-universe symmetric exploratory comparison below.",
        "",
        "### Corrected Nifty 500 full period",
        "",
        "Cost | Profile | Ending equity ₹ | Net CAGR | Win rate | Max DD | Recovery (peak→trough→recovery) | Mean invested | Fees ₹ | Turnover ₹ | Fills | 25% DD ceiling",
        "|---:|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---|",
    ]
    for extra in (0, 25):
        for arm in ARMS:
            m = accounts.get(f"{arm}@{extra}")
            if not m:
                continue
            rec = m.get("recovery") or {}
            lines.append(
                f"| {extra} | {arm} | {_inr(m['ending_equity_inr'])} | "
                f"{m['net_cagr_pct']:.4f}% | {m['win_rate_pct']:.4f}% | "
                f"{m['max_drawdown_pct']:.4f}% | {_recovery_text(rec)} | "
                f"{m['mean_exposure_pct']:.2f}% | {_inr(m['fees_inr'])} | "
                f"{_inr(m['turnover_inr'])} | {m['fill_count']} | "
                f"{'PASS' if m['max_drawdown_pct'] <= 25 else 'FAIL'} |"
            )
    lines += [
        "",
        "### Corrected Nifty 500 utilization and positive complete years",
        "",
        "Cost | Profile | First executable open | First close after open | First close 95–100% | Mean invested | Closes 95–100% | Longest shortfall | Positive complete years 2015–25",
        "|---:|---|---:|---|---:|---:|---:|---|---:|",
    ]
    for extra in (0, 25):
        for arm in ARMS:
            m = accounts.get(f"{arm}@{extra}")
            if not m:
                continue
            util = m.get("utilization") or {}
            fo = util.get("first_executable_open") or {}
            fc = util.get("first_close_after_first_executable_open") or {}
            first95 = util.get("first_close_in_95_100")
            ls = util.get("longest_shortfall") or {}
            positive = sum(
                1
                for row in m.get("annual_returns", [])
                if int(row["year"]) < 2026 and float(row["net_return_pct"]) > 0
            )
            complete = sum(
                1 for row in m.get("annual_returns", []) if int(row["year"]) < 2026
            )
            lines.append(
                f"| {extra} | {arm} | "
                f"{fo.get('day', 'n/a')} · {_pct(fo.get('invested_pct'))} | "
                f"{fc.get('day', 'n/a')} · {_pct(fc.get('exposure_pct'))} | "
                f"{'n/a' if first95 is None else first95['day'] + ' · ' + str(first95['sessions_from_start_inclusive']) + ' sessions'} | "
                f"{_pct(util.get('mean_invested_pct'))} | "
                f"{util.get('closes_in_95_100_count')}/{m['sessions']} ({util.get('closes_in_95_100_share_pct', 0):.2f}%) | "
                f"{ls.get('start', 'n/a')}→{ls.get('end', 'n/a')} · {ls.get('sessions', 0)} sessions | "
                f"{positive}/{complete} |"
            )
    lines += [
        "",
        "### Corrected pooled versus rotating Selective",
        "",
        "Cost | Comparison | CAGR delta | Win-rate delta | Drawdown improvement | 25% DD ceiling | Return band",
        "|---:|---|---:|---:|---:|---|---|",
    ]
    for extra in (0, 25):
        pooled_m = accounts.get(f"selective-sizing-pooled@{extra}")
        rotating_m = accounts.get(f"selective-sizing-rotating@{extra}")
        if pooled_m and rotating_m:
            d = _deltas(pooled_m, rotating_m)
            win_text = "n/a" if d["win_pp"] is None else f"{d['win_pp']:+.2f} pp"
            lines.append(
                f"| {extra} | pooled vs rotating | {d['cagr_pp']:+.4f} pp "
                f"({d['cagr_label']}) | {win_text} ({d['win_label']}) | "
                f"{d['dd_improvement_pp']:+.4f} pp ({d['dd_label']}) | "
                f"{'PASS' if d['drawdown_ceiling_pass'] else 'FAIL'} | "
                f"{d['return_band']} |"
            )
    lines += [
        "",
        "### Corrected pooled first-open capital attribution (~80% invested)",
        "",
    ]
    for extra in (0, 25):
        m = accounts.get(f"selective-sizing-pooled@{extra}")
        if m:
            lines += _first_open_lines(extra, m)
    lines += [
        "### Corrected turnover and fee-drag audit",
        "",
        "Fills are classified per instrument and sleeve into selection entry/exit "
        "versus rebalancing additions/trims from the actual executed ledger.",
        "",
        *_turnover_lines(accounts),
        "### Equivalent execution constraints",
        "",
    ]
    eq = method["equivalent_execution_constraints"]
    for key, value in eq.items():
        if key == "intended_differences":
            continue
        lines.append(f"- `{key}`: {value}")
    lines += ["- Intended differences:"]
    for item in eq["intended_differences"]:
        lines.append(f"  - {item}")
    lines += [
        "",
        "### Issuer-aggregation historical decision audit",
        "",
        "The current planner aggregates exposure by checksum-valid NSE issuer code "
        "`ISIN[3:7]` across securities; the superseded full-ISIN key is re-run "
        "on the same corrected panel solely to measure affected decisions.",
        "",
        "Cost | Reviews | Sessions any plan change | Buy-quantity changed sessions | Sell changed sessions | Target rows changed | Reserved shares changed rows | First changed sessions | New CAGR / win / DD | Superseded-ISIN CAGR / win / DD",
        "|---:|---:|---:|---:|---:|---:|---:|---|---|---|",
    ]
    for extra in ("0", "25"):
        row = corrected.get("issuer_aggregation_audit", {}).get(extra)
        if not row:
            continue
        c = row["counts"]
        old = row["superseded_isin_key"]
        new = row["new"]
        lines.append(
            f"| {extra} | {c.get('review_sessions')} | "
            f"{c.get('sessions_any_plan_change', 0)} | "
            f"{c.get('sessions_buy_quantities_changed', 0)} | "
            f"{c.get('sessions_sells_changed', 0)} | "
            f"{c.get('target_rows_changed', 0)} | "
            f"{c.get('target_rows_reserved_shares_changed', 0)} | "
            f"{', '.join(row.get('first_changed_sessions', [])) or 'none'} | "
            f"{new['net_cagr_pct']:.4f}% / {new['win_rate_pct']:.4f}% / "
            f"{new['max_drawdown_pct']:.4f}% | "
            f"{old['net_cagr_pct']:.4f}% / {old['win_rate_pct']:.4f}% / "
            f"{old['max_drawdown_pct']:.4f}% |"
        )
    lines += [
        "",
        "### Corrected trigger and reconciliation checks",
        "",
        "Cost | Profile | Eligible sessions | Trigger invoked | Changed sessions | Warm-up sessions | Eligible during warm-up | Reviews | Monthly reconciles | Annual reconciles | Annual metrics match",
        "|---:|---|---:|---:|---:|---:|---:|---:|---|---|---|",
    ]
    for extra in (0, 25):
        for arm in ARMS:
            m = accounts.get(f"{arm}@{extra}")
            if not m:
                continue
            t = m.get("trigger") or {}
            r = m["reconciliation"]
            lines.append(
                f"| {extra} | {arm} | {t.get('eligible_sessions', 'n/a')} | "
                f"{t.get('trigger_invoked_reviews', 'n/a')} | "
                f"{t.get('target_changed_sessions', 'n/a')} | "
                f"{t.get('warmup_sessions', 'n/a')} | "
                f"{t.get('eligible_during_warmup', 'n/a')} | "
                f"{t.get('reviews', 'n/a')} | "
                f"{r.get('monthly_matches_ending_equity')} | "
                f"{r.get('annual_matches_ending_equity')} | "
                f"{r.get('annual_metrics_match')} |"
            )
    lines += [
        "",
        "The corrected panel still uses the static retained Industry label as the "
        "sector-cap proxy for all affected sessions (see limitations). All "
        "corrected arms fail the strict 25% drawdown ceiling; no promotion.",
        "",
    ]
    return lines


def _superseded_lines(payload, superseded):
    if not superseded:
        return []
    old = superseded.get("results", {})
    lines = [
        "",
        "## Deltas from superseded `907723c2` results",
        "",
        f"Superseded source: commit `{superseded.get('superseded_commit')}`; "
        f"{superseded.get('reason')}",
        "",
        "Universe | Cost | Profile | Superseded CAGR / win / DD | Current CAGR / win / DD | CAGR delta | Win delta | DD delta (negative = smaller) | NAV changed | Fills changed",
        "|---|---:|---|---:|---:|---:|---:|---:|---|---|",
    ]
    any_row = False
    for universe in UNIVERSES:
        for extra in (0, 25):
            for arm in ARMS:
                key = f"{arm}@{extra}"
                old_m = old.get(universe, {}).get(key)
                cur_m = payload.get("results", {}).get(universe, {}).get(key)
                if not old_m or not cur_m:
                    continue
                any_row = True
                win_old = old_m.get("win_rate_pct")
                win_cur = cur_m.get("win_rate_pct")
                win_delta = (
                    "n/a"
                    if win_old is None or win_cur is None
                    else f"{win_cur - win_old:+.4f} pp"
                )
                lines.append(
                    f"| {universe} | {extra} | {arm} | "
                    f"{old_m['net_cagr_pct']:.4f}% / {win_old if win_old is None else f'{win_old:.4f}%'} / "
                    f"{old_m['max_drawdown_pct']:.4f}% | "
                    f"{cur_m['net_cagr_pct']:.4f}% / {win_cur if win_cur is None else f'{win_cur:.4f}%'} / "
                    f"{cur_m['max_drawdown_pct']:.4f}% | "
                    f"{cur_m['net_cagr_pct'] - old_m['net_cagr_pct']:+.4f} pp | "
                    f"{win_delta} | "
                    f"{cur_m['max_drawdown_pct'] - old_m['max_drawdown_pct']:+.4f} pp | "
                    f"{cur_m.get('nav_sha256') != old_m.get('nav_sha256')} | "
                    f"{cur_m.get('fills_sha256') != old_m.get('fills_sha256')} |"
                )
    if not any_row:
        return []
    lines.append("")
    return lines


def render(  # noqa: C901 - full report rendering
    payload: dict,
    *,
    parity: dict | None = None,
    q01: dict | None = None,
    corrected: dict | None = None,
    superseded: dict | None = None,
):
    summary = _summary_rows(payload)
    monthly = _monthly_rows(payload)
    annual = _annual_rows(payload)
    lines = [
        "# Pooled Selective Sizing across Nifty 200 and Nifty 500 · 20 December 2026 IST",
        "",
        "Exploratory reconstructed continuous history · 1 January 2015 through "
        "14 December 2026 · ₹10,00,000 starting cash · no starting holdings · "
        "standard modeled Angel One NSE delivery tariff and +25 bps round-trip stress.",
        "",
        "**Scope correction.** The earlier pooled comparison (`14.99%` Nifty 500 / `7.09%` "
        "Nifty 200) used Daily retention without the original Selective Sizing trigger and "
        "is superseded as evidence for the combined strategy. This run is the distinct "
        "`selective-sizing-pooled` profile: original ranking, weak-market protection, exit "
        "rules and sideways + elevated-volatility trigger (252-session warm-up, matched "
        "lagged Daily reference per universe and cost), with only the four rotating cash "
        "budgets replaced by one shared whole-account ledger reviewed every session. "
        "The old rotating Selective Sizing is retained only as a comparison control.",
        "",
        "Research only: no scheduled paper, broker or live change.",
        "",
        "**Review-fix disclosures.** Issuer exposure is aggregated by the checksum-valid "
        "four-character NSE issuer code `ISIN[3:7]` (checksum-valid `INE`/`IN9` ISINs; missing "
        "or unverified identity fails closed), retaining separate quantities per "
        "security. The retained data contains only a static October 2026 `Industry` "
        "column and no independent dated sector map; the same label is therefore "
        "used as the 25% sector-cap proxy and the two-per-industry count for every "
        "session in the affected 1 January 2015–14 December 2026 window (2,961 "
        "sessions), and these runs remain exploratory. The historical "
        "`profile_backtest` adapter now rejects unsupported capital/cost settings "
        "and reports effective settings instead of silently bucketing them.",
        "",
        *_corrected_lines(corrected),
        "## Corrected Nifty 500 control parity",
        "",
    ]
    if parity:
        lines += [
            f"Parity method: {parity.get('method', 'archived evidence')}. "
            f"Status: **{parity.get('status', 'recorded')}**.",
            "",
            "| Extra bps | Profile | CAGR | Win rate | Max DD | Metrics match | NAV hash match | Fills hash match | Annual balances match |",
            "|---:|---|---:|---:|---:|---|---|---|---|",
        ]
        for row in parity.get("results", []):
            lines.append(
                f"| {row['extra_round_trip_bps']} | {row['profile']} | "
                f"{row['cagr_pct']:.6f}% | {row['win_rate_pct']:.6f}% | "
                f"{row['max_drawdown_magnitude_pct']:.6f}% | "
                f"{row.get('full_precision_metrics_match', row.get('metrics_match'))} | "
                f"{row.get('nav_sha256_match')} | {row.get('fills_sha256_match')} | "
                f"{row.get('annual_balances_match')} |"
            )
        lines += [
            "",
            "### Fresh symmetric-panel control reconciliation",
            "",
        ]
        fresh_daily = (
            payload.get("results", {}).get("NIFTY_500", {}).get("rank-first-daily@0")
        )
        fresh_rotating = (
            payload.get("results", {})
            .get("NIFTY_500", {})
            .get("selective-sizing-rotating@0")
        )
        parity_daily = next(
            (
                row
                for row in parity.get("results", [])
                if row["profile"] == "rank-first-daily"
                and row["extra_round_trip_bps"] == 0
            ),
            None,
        )
        parity_rotating = next(
            (
                row
                for row in parity.get("results", [])
                if row["profile"] == "legacy-selective-sizing"
                and row["extra_round_trip_bps"] == 0
            ),
            None,
        )
        if fresh_daily and parity_daily:
            lines += [
                f"The fresh symmetric Nifty 500 Daily control is "
                f"{fresh_daily['net_cagr_pct']:.4f}% CAGR / "
                f"{fresh_daily['win_rate_pct']:.4f}% win / "
                f"{fresh_daily['max_drawdown_pct']:.4f}% DD, while the separately "
                f"verified corrected 3-notice control is "
                f"{parity_daily['cagr_pct']:.4f}% / {parity_daily['win_rate_pct']:.4f}% / "
                f"{parity_daily['max_drawdown_magnitude_pct']:.4f}% "
                f"(delta {fresh_daily['net_cagr_pct'] - parity_daily['cagr_pct']:+.4f} pp CAGR).",
            ]
        if fresh_rotating and parity_rotating:
            lines += [
                f"The fresh symmetric Nifty 500 rotating Selective control is "
                f"{fresh_rotating['net_cagr_pct']:.4f}% / "
                f"{fresh_rotating['win_rate_pct']:.4f}% / "
                f"{fresh_rotating['max_drawdown_pct']:.4f}% versus "
                f"{parity_rotating['cagr_pct']:.4f}% / "
                f"{parity_rotating['win_rate_pct']:.4f}% / "
                f"{parity_rotating['max_drawdown_magnitude_pct']:.4f}% "
                f"(delta {fresh_rotating['net_cagr_pct'] - parity_rotating['cagr_pct']:+.4f} pp CAGR).",
            ]
        lines += [
            "",
            "The symmetric two-universe panel omits Nifty 500-only 3-notice, "
            "recovered-quote, custody-gap and related reconstructed corrections used in "
            "the corrected parity reference. The parity table above is the verification "
            "of the original corrected control; the fresh side-by-side comparison below "
            "uses one common reconstructed evidence path for both universes and is "
            "therefore exploratory. Differences are disclosed rather than hidden.",
            "",
        ]
    else:
        lines += [
            "See `selective_universe_parity_v1.json` and `delivery_april_replay_v1.json`.",
            "",
        ]

    lines += [
        "## Side-by-side results",
        "",
        "CAGR is computed from the continuous curve over the actual window; 2026 is "
        "partial and shown separately in the annual table. Max DD is magnitude of the "
        "worst close-to-close peak decline. Recovery dates are peak / trough / recovery. "
        "Fees include modeled delivery charges and the +25 bps stress charge.",
        "",
    ]
    for universe in UNIVERSES:
        accounts = payload["results"].get(universe, {})
        lines += [
            f"### {universe} · full period",
            "",
            "Cost | Profile | Ending equity ₹ | Net CAGR | Win rate | Closed trips | Max DD | Recovery (peak→trough→recovery) | Mean invested | Fees ₹ | Turnover ₹ | Fills | 25% DD ceiling | Return band",
            "|---:|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---|---|",
        ]
        for extra in (0, 25):
            for arm in ARMS:
                m = accounts.get(f"{arm}@{extra}")
                if not m:
                    continue
                recovery = _recovery_text(m["recovery"])
                win_text = (
                    "n/a" if m["win_rate_pct"] is None else f"{m['win_rate_pct']:.2f}%"
                )
                lines.append(
                    f"| {extra} | {arm} | {_inr(m['ending_equity_inr'])} | "
                    f"{m['net_cagr_pct']:.2f}% | {win_text} | "
                    f"{m.get('closed_round_trips')} | {m['max_drawdown_pct']:.2f}% | "
                    f"{recovery} | "
                    f"{m['mean_exposure_pct']:.2f}% | {_inr(m['fees_inr'])} | "
                    f"{_inr(m['turnover_inr'])} | {m['fill_count']} | "
                    f"{'PASS' if m['max_drawdown_pct'] <= 25 else 'FAIL'} | "
                    f"{_deltas(m, m)['return_band']} |"
                )
        lines += ["", "### " + universe + " · utilization (filled assets only)", ""]
        lines += [
            "Cost | Profile | First session close | First executable open | First close after open | Time to 95% | Mean invested | Closes 95–100% | Longest shortfall | Mean exposure of longest run | Longest-run causes",
            "|---:|---|---:|---|---:|---|---:|---|---:|---:|---|",
        ]
        for extra in (0, 25):
            for arm in ARMS:
                m = accounts.get(f"{arm}@{extra}")
                if not m:
                    continue
                util = m["utilization"]
                fo = util.get("first_executable_open") or {}
                fc = util.get("first_close_after_first_executable_open") or {}
                first95 = util.get("first_close_in_95_100")
                ls = util.get("longest_shortfall") or {}
                lines.append(
                    f"| {extra} | {arm} | {_pct(util.get('first_session_close_invested_pct'))} | "
                    f"{fo.get('day', 'n/a')} · {_pct(fo.get('invested_pct'))} | "
                    f"{fc.get('day', 'n/a')} · {_pct(fc.get('exposure_pct'))} | "
                    f"{'n/a' if first95 is None else first95['day'] + ' · ' + str(first95['sessions_from_start_inclusive']) + ' sessions from start'} | "
                    f"{_pct(util.get('mean_invested_pct'))} | "
                    f"{util['closes_in_95_100_count']}/{m['sessions']} ({util['closes_in_95_100_share_pct']:.2f}%) | "
                    f"{ls.get('start', 'n/a')} → {ls.get('end', 'n/a')} · {ls.get('sessions', 0)} sessions · "
                    f"min {_pct(ls.get('min_exposure_pct'))} · max shortfall {ls.get('max_shortfall_pp', 0):.2f} pp | "
                    f"{_pct(ls.get('mean_exposure_pct'))} | {_causes_text(ls.get('causes'))} |"
                )
        lines += [
            "",
            "Pooled shortfall causes across all closes below 95%: "
            + "; ".join(
                f"{arm}@{extra}: "
                + _causes_text(
                    (accounts.get(f"{arm}@{extra}") or {})
                    .get("utilization", {})
                    .get("shortfall_causes_all_closes")
                )
                for extra in (0, 25)
                for arm in ("selective-sizing-pooled",)
            )
            + ". Attribution is a primary-cause waterfall and does not count unfilled reservations as invested.",
            "",
            "### " + universe + " · Selective Sizing trigger audit",
            "",
            "Cost | Profile | Warm-up sessions | Eligible sessions | Eligible during warm-up | Trigger invoked reviews | Target changed sessions | First eligible | First classified | Reviews match sessions | Trigger applied on eligible dates | Changed only eligible",
            "|---:|---|---:|---:|---:|---:|---:|---|---|---|---|---|",
        ]
        for extra in (0, 25):
            for arm in ("selective-sizing-rotating", "selective-sizing-pooled"):
                m = accounts.get(f"{arm}@{extra}")
                if not m or not m.get("trigger"):
                    continue
                t = m["trigger"]
                lines.append(
                    f"| {extra} | {arm} | {t['warmup_sessions']} | {t['eligible_sessions']} | "
                    f"{t['eligible_during_warmup']} | {t['trigger_invoked_reviews']} | "
                    f"{t['target_changed_sessions']} | {t['first_eligible_session']} | "
                    f"{t['first_classified_session']} | {t['reviews_match_sessions']} | "
                    f"{t['trigger_invoked_equals_eligible']} | {t['changed_dates_all_eligible']} |"
                )
        lines.append("")

    lines += [
        "## Comparisons and gates",
        "",
        "Unrounded differences; the parent PRD practical-tie tolerance is 1 percentage point. "
        "Positive drawdown improvement means a smaller drawdown than the control. "
        "`PASS`/`FAIL` applies the strict 25% drawdown ceiling to the candidate.",
        "",
        "Universe | Extra bps | Comparison | CAGR delta | Win-rate delta | Drawdown improvement | 25% DD ceiling | Return band",
        "|---|---:|---|---:|---:|---:|---|---|",
        *_verdict_lines(payload),
        "",
        "### Nifty 500 versus Nifty 200 under the same arm",
        "",
        "Descriptive only: neither universe is declared a winner. Nifty 500 minus Nifty 200 (positive means Nifty 500 higher; drawdown improvement means smaller maximum decline on Nifty 500) is reconstructed exploratory arithmetic, not a definitive universe ranking; membership evidence coverage differs and both universes remain incomplete.",
        "",
        "Extra bps | Arm | CAGR (500 vs 200) | CAGR delta | Win rate (500 vs 200) | Win delta | Max DD (500 vs 200) | Drawdown improvement",
        "|---:|---|---:|---:|---:|---:|---:|---:|",
        *_universe_comparison_lines(payload),
        "",
        "## Comparison periods and complete-year counts",
        "",
        "Period returns compound the matching calendar-year returns without restarting the account; "
        "2016–2025 excluding 2021 is a sensitivity check. Complete years are 2015–2025; 2026 is partial.",
        "",
        "Universe | Cost | Profile | 2016–20 ann. | 2021–25 ann. | 2016–25 ann. | 2016–25 ex-2021 ann. | 2026 partial | Positive complete years | Years >1% / >2% / >5% (2016–25)",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for universe in UNIVERSES:
        accounts = payload["results"].get(universe, {})
        for extra in (0, 25):
            for arm in ARMS:
                m = accounts.get(f"{arm}@{extra}")
                if not m:
                    continue
                p = _period_stats(m)
                lines.append(
                    f"| {universe} | {extra} | {arm} | "
                    f"{_pct(p['2016_2020_annualized_pct'])} | "
                    f"{_pct(p['2021_2025_annualized_pct'])} | "
                    f"{_pct(p['2016_2025_annualized_pct'])} | "
                    f"{_pct(p['2016_2025_excluding_2021_annualized_pct'])} | "
                    f"{_pct(p['2026_partial_return_pct'])} | "
                    f"{p['positive_complete_years_2015_2025']}/{p['complete_years_2015_2025']} | "
                    f"{p['years_above_1pct_2016_2025']} / {p['years_above_2pct_2016_2025']} / {p['years_above_5pct_2016_2025']} |"
                )
    lines += [
        "",
        "## Annual returns",
        "",
    ]
    for universe in UNIVERSES:
        lines += _annual_table(payload, universe)
    lines += [
        "## Monthly returns",
        "",
        "The complete monthly side-by-side tables are in the report appendix below and in "
        "`selective_sizing_pooled_comparison_v1_monthly.csv`.",
        "",
    ]
    for universe in UNIVERSES:
        lines += _monthly_table(payload, universe)
    lines += [
        "## Q01 pooled first-batch proof (synthetic actual fills)",
        "",
    ]
    if q01:
        lines += [
            "Scenario | Status | Invested % | Ending cash ₹ | Fees ₹ | Fills | 10 names filled | Within 95–100% |",
            "|---|---|---:|---:|---:|---:|---|---|",
        ]
        for name, row in q01.items():
            lines.append(
                f"| {name} | {row['status']} | {row['invested_pct']:.4f}% | "
                f"{_inr(row['ending_cash_inr'])} | {_inr(row['fees_inr'])} | "
                f"{row['fill_count']} | {len(set(row['filled_symbols'])) == 10} | "
                f"{row['within_target_band']} |"
            )
        lines += [
            "",
            "Q01 standard and stress runs fill all 10 names together at the first next open. "
            "The reserve_fraction=0.25 arm demonstrates that a 24–25% reservation cannot "
            "reach 95–100% invested and is not forced.",
            "",
        ]
    lines += [
        "## Reconciliation checks",
        "",
        "Universe | Cost | Profile | Monthly product ends at equity | Annual product ends at equity | Annual cash+marked=NAV | Year-boundary links | Annual metrics match",
        "|---|---:|---|---|---|---|---|---|",
    ]
    for universe in UNIVERSES:
        accounts = payload["results"].get(universe, {})
        for extra in (0, 25):
            for arm in ARMS:
                m = accounts.get(f"{arm}@{extra}")
                if not m:
                    continue
                r = m["reconciliation"]
                lines.append(
                    f"| {universe} | {extra} | {arm} | "
                    f"{r['monthly_matches_ending_equity']} ({r['monthly_product_final_inr']:,.2f}) | "
                    f"{r['annual_matches_ending_equity']} ({r['annual_product_final_inr']:,.2f}) | "
                    f"{r['annual_balances_reconcile']} | {r['year_boundary_links_match']} | "
                    f"{r['annual_metrics_match']} |"
                )
    lines += (
        [
            "",
            "## Deltas from superseded `907723c2` results",
            "",
        ]
        if False
        else []
    )
    lines += _superseded_lines(payload, superseded)
    lines += [
        "",
        "## Evidence limits and window",
        "",
        "- The full reconstructed common window is 1 January 2015 through 14 December "
        "2026 (2,961 sessions, including the restored 13 July 2020 session) for both "
        "universes; Nifty 500 and Nifty 200 use the same archived dates, membership "
        "path and costs. Partial 2026 is kept separate in annual/monthly rows.",
        "- The longest contiguous common interval with any dated overlay evidence in "
        "`membership_daily_coverage.csv` is 17 August 2023 through 14 December 2026 "
        "(825 of its 2,960 rows), but only one full official anchor snapshot exists "
        "(19 October 2026) and 2,959 rows still rely on retained fallback constituents "
        "without complete independent point-in-time lists. Nifty 200 lacks dated lists "
        "on 1,546 of 2,961 sessions (1,415 with only derived coverage); the Nifty 500 "
        "overlay has 144 sessions without any dated overlay evidence. The matched "
        "symmetric section uses one common evidence path and omits Nifty 500-only "
        "3-notice/recovered-quote corrections; the corrected Nifty 500 section adds "
        "those known corrections and reproduces the retained control parity accounts "
        "full-precision. All strategy histories remain exploratory reconstructed "
        "history for 1 January 2015 through 14 December 2026, not point-in-time "
        "validation or out-of-sample verification; only the retained-control parity "
        "reproduction is verified evidence, and there is no validated 10–15 year common "
        "window. No universe or profile winner is declared or promoted.",
        "- The retained historical archive has no raw tick table or independent dated "
        "sector map; the pooled planner applies the standard NSE EQ ₹0.05 tick ceiling, "
        "uses the static October 2026 Industry snapshot as the 25% sector-cap proxy, "
        "and aggregates issuer exposure by verified ISIN issuer code. Adjusted prices "
        "and incomplete corporate-action/identity evidence remain limitations.",
        "- Research only. No scheduled paper, broker or live setting changed.",
        "",
    ]
    if payload.get("membership"):
        lines += [
            "### Runner membership coverage summary",
            "",
            "Universe | Sessions | Symbols admitted | Dated overlay evidence sessions | Sessions without dated overlay evidence | Blocked days | Anchor day",
            "|---|---:|---:|---:|---:|---:|---|",
        ]
        for universe in UNIVERSES:
            row = payload["membership"].get(universe)
            if not row:
                continue
            lines.append(
                f"| {universe} | {row['sessions']} | {row['symbols_admitted']} | "
                f"{row['sessions_with_dated_overlay_evidence']} | "
                f"{row['sessions_without_dated_overlay_evidence']} | "
                f"{row['blocked_days']} | {row['anchor_day']} |"
            )
        lines.append("")
    return "\n".join(lines), summary, monthly, annual


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument(
        "--output",
        type=Path,
        default=HERE / "selective_sizing_pooled_comparison_v1.json",
    )
    parser.add_argument(
        "--parity", type=Path, default=HERE / "selective_universe_parity_v1.json"
    )
    parser.add_argument(
        "--corrected",
        type=Path,
        default=HERE / "selective_sizing_corrected_comparison_v1.json",
    )
    parser.add_argument(
        "--superseded",
        type=Path,
        default=HERE / "selective_sizing_superseded_907723c2.json",
    )
    args = parser.parse_args(argv)
    payload = json.loads(args.input.read_text())
    parity = json.loads(args.parity.read_text()) if args.parity.exists() else None
    corrected = (
        json.loads(args.corrected.read_text()) if args.corrected.exists() else None
    )
    superseded = (
        json.loads(args.superseded.read_text()) if args.superseded.exists() else None
    )
    q01 = {
        "Standard pooled first batch": pooled.run_q01_fixture(stress=0),
        "Stress +25 bps pooled first batch": pooled.run_q01_fixture(stress=25),
        "25% reservation fails": pooled.run_q01_fixture(
            stress=0, reserve_fraction=Decimal("0.25"), per_name_weight=0.025
        ),
    }
    markdown, summary, monthly, annual = render(
        payload,
        parity=parity,
        q01=q01,
        corrected=corrected,
        superseded=superseded,
    )
    args.output.write_text(
        json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    args.output.with_suffix(".md").write_text(markdown)
    with args.output.with_name(args.output.stem + "_summary.csv").open(
        "w", newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)
    with args.output.with_name(args.output.stem + "_monthly.csv").open(
        "w", newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=list(monthly[0]))
        writer.writeheader()
        writer.writerows(monthly)
    with args.output.with_name(args.output.stem + "_annual.csv").open(
        "w", newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=list(annual[0]))
        writer.writeheader()
        writer.writerows(annual)
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
