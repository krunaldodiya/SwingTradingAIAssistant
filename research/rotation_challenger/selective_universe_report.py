"""Render fresh matched selective-sizing simulations into reports and CSVs."""

from __future__ import annotations

import argparse
import csv
import json
from decimal import Decimal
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
                        "recovery": (
                            f"{rec.get('peak')} / {rec.get('trough')} / "
                            f"{rec.get('recovery')} "
                            f"({rec.get('peak_to_recovery_sessions')} sessions peak->recovery; "
                            f"{rec.get('trough_to_recovery_sessions')} trough->recovery)"
                        ),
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
            right_win = "n/a" if right["win_rate_pct"] is None else f"{right['win_rate_pct']:.2f}%"
            left_win = "n/a" if left["win_rate_pct"] is None else f"{left['win_rate_pct']:.2f}%"
            win_delta = "n/a" if delta["win_pp"] is None else f"{delta['win_pp']:+.2f} pp"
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


def render(payload: dict, *, parity: dict | None = None, q01: dict | None = None):  # noqa: C901 - full report rendering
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
        lines.append("")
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
                rec = m["recovery"]
                win_text = (
                    "n/a" if m["win_rate_pct"] is None else f"{m['win_rate_pct']:.2f}%"
                )
                lines.append(
                    f"| {extra} | {arm} | {_inr(m['ending_equity_inr'])} | "
                    f"{m['net_cagr_pct']:.2f}% | {win_text} | "
                    f"{m.get('closed_round_trips')} | {m['max_drawdown_pct']:.2f}% | "
                    f"{rec['peak']} → {rec['trough']} → {rec.get('recovery')} "
                    f"({rec.get('peak_to_recovery_sessions')} sessions peak→recovery; "
                    f"{rec.get('trough_to_recovery_sessions')} trough→recovery) | "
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
        "Nifty 500 minus Nifty 200 (positive means Nifty 500 better; drawdown improvement means smaller maximum decline on Nifty 500).",
        "",
        "Extra bps | Arm | CAGR (500 vs 200) | CAGR delta | Win rate (500 vs 200) | Win delta | Max DD (500 vs 200) | Drawdown improvement",
        "|---:|---|---:|---:|---:|---:|---:|---:|",
        *_universe_comparison_lines(payload),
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
    lines += [
        "",
        "## Evidence limits and window",
        "",
        "- The full reconstructed window is 1 January 2015 through 14 December 2026 "
        "(2,961 common sessions) for both universes; Nifty 500 and Nifty 200 use the "
        "same archived dates and costs. Partial 2026 is kept separate in annual/monthly rows.",
        "- The dated membership overlay is incomplete. Nifty 200 is known to lack dated "
        "constituent lists on 1,546 of 2,961 sessions (1,415 with only derived coverage); "
        "the symmetric Nifty 500 panel omits Nifty 500-only 3-notice/recovered-quote "
        "supplements used in the corrected parity reference. Therefore this is exploratory "
        "reconstructed history, not point-in-time validation and has no validated 10–15 year "
        "common window. No winner is promoted.",
        "- The retained historical archive has no raw tick table; the pooled planner applies "
        "the standard NSE EQ ₹0.05 tick ceiling and whole-share reservations. Adjusted prices "
        "and incomplete corporate-action/identity evidence remain limitations.",
        "- Research only. No scheduled paper, broker or live setting changed.",
        "",
    ]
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
    args = parser.parse_args(argv)
    payload = json.loads(args.input.read_text())
    parity = json.loads(args.parity.read_text()) if args.parity.exists() else None
    q01 = {
        "Standard pooled first batch": pooled.run_q01_fixture(stress=0),
        "Stress +25 bps pooled first batch": pooled.run_q01_fixture(stress=25),
        "25% reservation fails": pooled.run_q01_fixture(
            stress=0, reserve_fraction=Decimal("0.25"), per_name_weight=0.025
        ),
    }
    markdown, summary, monthly, annual = render(payload, parity=parity, q01=q01)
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
