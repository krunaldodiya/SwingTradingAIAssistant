import csv
import json
import statistics
from pathlib import Path

p = Path(__file__).resolve().parent
prior = json.loads((p / "portfolio_research.json").read_text())
new = json.loads((p / "selective_results.json").read_text())
price = json.loads((p / "selective_price_audit.json").read_text())
monthly = list(csv.DictReader((p / "selective_monthly_all.csv").open()))
controls = {(x["model"], x["bps"]): x for x in prior["results"]}
candidates = {(x["model"], x["bps"]): x for x in new["results"]}
audit = {(x["model"], x["bps"]): x for x in price["results"]}
models = [
    "swing-growth-v3",
    "swing-growth-v4",
    "fast",
    "fast_selective",
    "breadth",
    "breadth_selective",
    "breadth_sector",
    "defensive",
    "defensive_selective",
]
lines = [
    "# Selective deployment and sector participation: 2015–2026",
    "",
    "Retrospective Nifty 200 current-cohort research, 1 January 2015 to 14 December 2026; final December is partial. ₹1 million, long-only, prior-close decisions, next-open modeled execution and 25/50/100 bps round-trip cost assumptions. [Rules were declared before this run](selective_hypotheses.md), but after earlier results had been observed. V3/V4 and family baselines use the existing matched [portfolio results](portfolio_research.json). No variant passes all three independent family-improvement gates at any cost.",
    "",
    "## Results at 25 bps",
    "",
    "| Model | CAGR % | Closed instrument win % | Maximum drawdown % | Mean invested % | Worst 252 sessions % | Longest completed recovery sessions |",
    "|---|---:|---:|---:|---:|---:|---:|",
]
for m in models:
    x = (candidates if (m, 25) in candidates else controls)[m, 25]
    q = x.get("quality", x.get("return_quality"))
    exposure = x.get("mean_exposure_pct")
    if exposure is None:
        us = json.loads((p / "portfolio_utilization.json").read_text())["results"]
        exposure = next(
            t["mean_exposure_pct"] for t in us if t["model"] == m and t["bps"] == 25
        )
    lines.append(
        f"| {m} | {x['cagr']:.2f} | {x['win_rate_pct']:.2f} | {x['dd']:.2f} | {exposure:.1f} | {q['worst_252_session_return_pct']:.2f} | {q['longest_completed_recovery_sessions']} |"
    )
lines += [
    "",
    "Win rate is fee-inclusive aggregate instrument flat-to-flat closed episodes; open exposures are excluded. Family comparisons require each of CAGR and win rate to increase and drawdown to decrease separately. All four candidates improve all three against V3 and V4 in this retrospective panel at all tested costs, but none improves all three against its family baseline. Fast selective and Breadth selective reduce drawdown at the cost of lower CAGR and accuracy; Defensive selective raises CAGR but worsens accuracy and drawdown. Sector participation reduces drawdown but also return and accuracy. These differences are associations within the simulation, not evidence of future effects.",
    "",
    "## Cost stress",
    "",
    "| Candidate | Cost bps | CAGR % | Win % | Drawdown % | Family gate: CAGR / win / drawdown |",
    "|---|---:|---:|---:|---:|---|",
]
for (m, b), x in candidates.items():
    family = {
        "fast_selective": "fast",
        "breadth_selective": "breadth",
        "breadth_sector": "breadth",
        "defensive_selective": "defensive",
    }[m]
    g = x["gates"][family]
    lines.append(
        f"| {m} | {b} | {x['cagr']:.2f} | {x['win_rate_pct']:.2f} | {x['dd']:.2f} | {' / '.join('pass' if g[k] else 'fail' for k in ('cagr', 'win_rate', 'drawdown'))} |"
    )
lines += [
    "",
    "## Monthly returns and positions at 25 bps",
    "",
    "Monthly net returns are calendar-month closing NAV divided by the prior month end NAV, after modeled fees and liquidation reserve. Mean and median include all 144 observed months and partial December 2026. New positions are instrument flat-to-positive episodes, not signals; repeat entries count separately. A zero-holdings month has no held instrument on any session.",
    "",
    "| Model | Mean monthly net % | Median monthly net % | Months with 1 new position | Months with 20–30 new positions | Zero-holdings months |",
    "|---|---:|---:|---:|---:|---:|",
]
for m in models:
    a = [x for x in monthly if x["model"] == m and int(x["bps"]) == 25]
    vals = [float(x["net_return_pct"]) for x in a]
    lines.append(
        f"| {m} | {statistics.mean(vals):.2f} | {statistics.median(vals):.2f} | {sum(int(x['new_entries']) == 1 for x in a)} | {sum(20 <= int(x['new_entries']) <= 30 for x in a)} | {sum(float(x['mean_holdings']) == 0 for x in a)} |"
    )
lines += [
    "",
    "The [monthly CSV](selective_monthly_all.csv) includes all models, costs, monthly holdings, zero-holding sessions and exposure. Do not treat a count as a quota.",
    "",
    "## Regime and data sensitivity",
    "",
    "Regime labels are based on the prior-session cohort median 20-session return: rally > +2%, bear < −2%, otherwise sideways. Per-regime session counts and mean daily returns are in [candidate results](selective_results.json) and [control results](portfolio_research.json). They are descriptive and not independent samples.",
    "",
    "| Model | Held instrument-sessions with >35% absolute close jump | Absolute prior quantity × close change, ₹ | Missing same-day bars / open mismatches |",
    "|---|---:|---:|---:|",
]
for m in models:
    a = audit[m, 25]
    lines.append(
        f"| {m} | {a['held_instrument_sessions_abs_close_jump_over_35pct']} | {a['absolute_prior_quantity_times_close_change_inr']:,.0f} | {a['missing_same_day_bars_or_held_marks']} / {a['open_price_mismatches']} |"
    )
lines += [
    "",
    "This large-jump screen is a sensitivity flag, not a corrected P&L or a corporate-action detector: ordinary moves can qualify, smaller unbooked actions can matter, and execution may occur on the same date. Absolute prior quantity times price change is an unnetted exposure proxy, not an estimate of CAGR error. No same-day open mismatch or missing held mark was found in these modeled records, but adjusted bars, missing identity/entitlement history, and availability timestamps mean freshness and historical tradability are not established. Intraday stop prices are not checked against opens; skipped or stale orders cannot be fully reconstructed from filled orders alone. [Full audit](selective_price_audit.json).",
    "",
    "The sector map is static, omits historical classification changes, and depends on today’s survivor-biased cohort; missing classifications are excluded. Incomplete historical constituents, unresolved dividends/demergers and price adjustment provenance prevent an investable conclusion. Simulated fills are complete and do not model partial fills or market impact. The standard CAGR target is not established and no candidate is promoted. Walk-forward and Nifty 500 remain deferred.",
    "",
    'Reproduce with `PYTHONPATH=research/rotation_challenger:. .venv/bin/python research/rotation_challenger/selective_study.py "$HOME/SwingTradingAIAssistantData"` followed by the same invocation of `selective_audit.py`. [Candidate fills](selective_fills.csv), [hypotheses](selective_hypotheses.md), [source/data hashes and joint gates](selective_results.json), and the [previous full portfolio report](PORTFOLIO_REPORT.md) provide detail.',
]
(p / "SELECTIVE_REPORT.md").write_text("\n".join(lines) + "\n")
