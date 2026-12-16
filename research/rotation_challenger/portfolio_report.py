import csv
import json
import statistics
from pathlib import Path

p = Path(__file__).resolve().parent
r = json.loads((p / "portfolio_research.json").read_text())
U = json.loads((p / "portfolio_utilization.json").read_text())["results"]
u = {(x["model"], x["bps"]): x for x in U}
rows = r["results"]
lookup = {(x["model"], x["bps"]): x for x in rows}
di = list(csv.DictReader((p / "portfolio_diagnostics.csv").open()))
gates = json.loads((p / "portfolio_gates.json").read_text())["results"]
models = [x["model"] for x in rows if x["bps"] == 25]
lines = [
    "# 2015–2026 matched portfolio and capital-utilization study",
    "",
    "Retrospective research, 2015-01-01 through 2026-12-14 (2026 is partial); not promotion evidence. ₹1,000,000 starting capital, long-only, same retained Nifty 200 cohort and data, prior-close order selection and next-open execution, with control stop exits modeled intraday and estimated liquidation fees in NAV. Nominal 25, 50 and 100 bps round-trip cost scenarios. Rotation uses four staggered sleeves; simulated fills are complete, subject to open/gap constraints.",
    "",
    "The fixed-cohort universe is survivorship-biased; point-in-time membership is incomplete, prices are adjusted, and distributions/demergers remain unresolved. Historical eligibility and actual execution are not verified. The hypotheses were declared after observing earlier tests. These limitations prevent a reliable performance or promotion claim. No candidate clears all three independent improvements over its own family baseline at any tested cost.",
    "",
    "## Matched results at 25 bps",
    "",
    "| Model | Net CAGR % | Win % | Max drawdown % | Mean / median exposure % | Idle / full sessions | Mean holdings | Worst 252 sessions % | Longest completed recovery sessions |",
    "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
]
for m in models:
    x = lookup[m, 25]
    a = u[m, 25]
    q = x["return_quality"]
    lines.append(
        f"| {m} | {x['cagr']:.2f} | {x['win_rate_pct']:.2f} | {x['dd']:.2f} | {a['mean_exposure_pct']:.1f} / {a['median_exposure_pct']:.1f} | {a['idle_sessions']} / {a['fully_deployed_sessions']} | {a['mean_holdings']:.1f} | {q['worst_252_session_return_pct']:.2f} | {q['longest_completed_recovery_sessions']} |"
    )
lines.extend(
    ["", "| Model | Worst calendar year | Calendar return % |", "|---|---:|---:|"]
)
for m in models:
    annual = lookup[m, 25]["annual_return_pct"]
    year = min(annual, key=annual.get)
    lines.append(f"| {m} | {year} | {annual[year]:.2f} |")
lines += [
    "",
    "Win rate counts fee-inclusive instrument-level flat-to-flat closed episodes aggregated across sleeves. Open positions are excluded. Same-open cross-sleeve transfers stay in one episode, but gross simulated transaction fees remain. Idle means no invested value; fully deployed means cash/NAV ≤ 1% with a position. Exposure is gross close-marked stock value / NAV after estimated exit fees, so exposure and cash percentages can slightly exceed 100% in total without leverage. Recovery counts sessions, and an unfinished drawdown is excluded from completed recovery.",
    "",
    "## Cost stress and higher deployment",
    "",
    "| Model | Cost bps | CAGR % | Win % | Drawdown % | Mean cash % | Fees ₹ | Turnover ₹ |",
    "|---|---:|---:|---:|---:|---:|---:|---:|",
]
for m in (
    "swing-growth-v3",
    "swing-growth-v4",
    "fast",
    "fast_guard",
    "breadth",
    "breadth_buffer",
    "breadth_narrow75",
    "defensive",
    "defensive_recovery",
):
    for b in (25, 50, 100):
        x = lookup[m, b]
        a = u[m, b]
        lines.append(
            f"| {m} | {b} | {x['cagr']:.2f} | {x['win_rate_pct']:.2f} | {x['dd']:.2f} | {a['mean_cash_pct']:.1f} | {a['fees_inr']:,.0f} | {a['turnover_inr']:,.0f} |"
        )
lines += [
    "",
    "Breadth narrow75 changes only the narrow-market target from 50% to 75%; broad-market target remains 100%. At 25 bps it increases mean exposure from {:.1f}% to {:.1f}% and CAGR by {:.2f} percentage points, while drawdown worsens by {:.2f} points and crosses the 25% ceiling. At 100 bps its win rate is lower than Breadth. These matched simulations isolate the rule change within this dataset, but do not establish future causality.".format(
        u["breadth", 25]["mean_exposure_pct"],
        u["breadth_narrow75", 25]["mean_exposure_pct"],
        lookup["breadth_narrow75", 25]["cagr"] - lookup["breadth", 25]["cagr"],
        lookup["breadth", 25]["dd"] - lookup["breadth_narrow75", 25]["dd"],
    ),
    "",
    "## Monthly trade episodes and holdings",
    "",
    "| Model | Months with 1 new episode | Months with 20–30 new episodes | Total new episodes | Mean holdings |",
    "|---|---:|---:|---:|---:|",
]
for m in models:
    a = u[m, 25]
    lines.append(
        f"| {m} | {a['months_one_new']} | {a['months_20_to_30_new']} | {a['new_entries']} | {a['mean_holdings']:.1f} |"
    )
lines += [
    "",
    "These are instrument flat-to-positive episodes, including repeat entries in different months, not raw signals or recommendations; sleeve transfers are netted. Monthly figures and turnover are in [the monthly CSV](portfolio_utilization_monthly.csv); the final month is partial. There is no trade quota.",
    "",
    "## Exposure and returns by prior-close regime",
    "",
    "Regime uses prior session cohort median 20-session return > 2% for rally, < −2% for bear, and otherwise sideways. Daily return is the mean daily portfolio return in the regime, not an annualized regime CAGR. Entry-regime win rates classify closed episodes by the regime at entry. Counts represent the observed sessions, not independent events.",
    "",
    "| Model | Regime | Sessions | Mean exposure % | Mean daily return bps | Closed episodes / win % |",
    "|---|---|---:|---:|---:|---:|",
]
for m in models:
    x = lookup[m, 25]
    a = u[m, 25]
    for reg in ("rally", "sideways", "bear"):
        z = x["daily_regimes"][reg]
        v = a["regimes"][reg]
        t = x["entry_regimes"].get(reg, {})
        n = t.get("closed", 0)
        win = 100 * t.get("wins", 0) / n if n else 0
        lines.append(
            f"| {m} | {reg} | {z['sessions']} | {v['mean_exposure_pct']:.1f} | {z['mean_daily_bps']:.2f} | {n} / {win:.1f} |"
        )
lines += [
    "",
    "## Cash drivers and diagnostics",
    "",
    "Rotation target weights deliberately reserve cash in narrow or defensive regimes. Actual exposure also differs from target because of staggered review dates, cash reservations, integer sizing, gap limits and price changes. The following counts are sleeve review/execution events, not unique portfolio signals; a difference between desired and planned buys cannot be attributed to one cause from these records. Control signal and plan counts include portfolio constraints and held names.",
    "",
    "| Model | Reviews or signal sessions | Zero-target or zero-ranked | Mean target weight % (reviews) | Desired / planned buys (reviews) | Missing open / gap skips |",
    "|---|---:|---:|---:|---:|---:|",
]
for m in models:
    events = [d for d in di if d["model"] == m and d["bps"] == "25"]
    rot = not m.startswith("swing-growth")
    typ = "REVIEW" if rot else "SIGNAL"
    ev = [d for d in events if d["stage"] == typ]
    zero = sum(float(d["count_a"]) == 0 for d in ev)
    if rot:
        target = statistics.mean(float(d["target_weight"]) for d in ev) * 100
        desired = sum(int(d["count_b"]) for d in ev)
        planned = sum(int(d["count_c"]) for d in ev)
        execute = [d for d in events if d["stage"] == "EXECUTION"]
        missing = sum(int(d["count_b"]) for d in execute)
        gap = sum(int(d["count_c"]) for d in execute)
        data = f"{target:.1f} | {desired} / {planned} | {missing} / {gap}"
    else:
        missing = sum(d["stage"] == "MISSING_OPEN" for d in events)
        gap = sum(d["stage"] == "GAP_OR_STOP_REJECT" for d in events)
        data = f"— | — | {missing} / {gap}"
    lines.append(f"| {m} | {len(ev)} | {zero} | {data} |")
lines += [
    "",
    "Gap/stop rejects in controls combine both reasons. More detailed evidence is in [diagnostics](portfolio_diagnostics.csv), [daily utilization](portfolio_utilization_daily.csv), [round trips](portfolio_round_trips.csv), [fills](portfolio_fills.csv), [open positions](portfolio_open_positions.csv), [results including annual returns and quality metrics](portfolio_research.json), and [independent gates](portfolio_gates.json). [Hypotheses and execution assumptions](portfolio_hypotheses.md) describe the variants. Cash association alone does not prove missed returns.",
    "",
    "No strategy is promoted. Accurate historical constituents, instrument identity and corporate-action/entitlement-adjusted total-return data remain necessary; chronological out-of-sample validation is deferred by current scope. The 25–30% objective has not been demonstrated.",
]
(p / "PORTFOLIO_REPORT.md").write_text("\n".join(lines) + "\n")
