# Selective deployment and sector participation: 2015–2026

Retrospective Nifty 200 current-cohort research, 1 January 2015 to 14 December 2026; final December is partial. ₹1 million, long-only, prior-close decisions, next-open modeled execution and 25/50/100 bps round-trip cost assumptions. [Rules were declared before this run](selective_hypotheses.md), but after earlier results had been observed. V3/V4 and family baselines use the existing matched [portfolio results](portfolio_research.json). No variant passes all three independent family-improvement gates at any cost.

## Results at 25 bps

| Model | CAGR % | Closed instrument win % | Maximum drawdown % | Mean invested % | Worst 252 sessions % | Longest completed recovery sessions |
|---|---:|---:|---:|---:|---:|---:|
| swing-growth-v3 | 8.90 | 40.84 | -33.04 | 70.3 | -25.20 | 1498 |
| swing-growth-v4 | 10.20 | 40.72 | -31.76 | 63.1 | -30.22 | 1458 |
| fast | 16.79 | 47.07 | -31.63 | 68.5 | -20.83 | 545 |
| fast_selective | 14.49 | 44.64 | -25.50 | 58.6 | -14.35 | 695 |
| breadth | 15.89 | 53.33 | -21.15 | 64.7 | -13.28 | 651 |
| breadth_selective | 13.30 | 52.39 | -18.06 | 52.5 | -14.09 | 696 |
| breadth_sector | 10.94 | 51.65 | -18.51 | 56.6 | -13.84 | 501 |
| defensive | 9.66 | 53.75 | -13.73 | 38.8 | -7.92 | 651 |
| defensive_selective | 11.22 | 52.57 | -14.07 | 41.0 | -11.55 | 654 |

Win rate is fee-inclusive aggregate instrument flat-to-flat closed episodes; open exposures are excluded. Family comparisons require each of CAGR and win rate to increase and drawdown to decrease separately. All four candidates improve all three against V3 and V4 in this retrospective panel at all tested costs, but none improves all three against its family baseline. Fast selective and Breadth selective reduce drawdown at the cost of lower CAGR and accuracy; Defensive selective raises CAGR but worsens accuracy and drawdown. Sector participation reduces drawdown but also return and accuracy. These differences are associations within the simulation, not evidence of future effects.

## Cost stress

| Candidate | Cost bps | CAGR % | Win % | Drawdown % | Family gate: CAGR / win / drawdown |
|---|---:|---:|---:|---:|---|
| fast_selective | 25 | 14.49 | 44.64 | -25.50 | fail / fail / pass |
| breadth_selective | 25 | 13.30 | 52.39 | -18.06 | fail / fail / pass |
| defensive_selective | 25 | 11.22 | 52.57 | -14.07 | pass / fail / fail |
| breadth_sector | 25 | 10.94 | 51.65 | -18.51 | fail / fail / pass |
| fast_selective | 50 | 13.43 | 43.78 | -26.92 | fail / fail / pass |
| breadth_selective | 50 | 12.41 | 51.44 | -19.41 | fail / fail / pass |
| defensive_selective | 50 | 10.46 | 50.78 | -15.18 | pass / fail / fail |
| breadth_sector | 50 | 9.71 | 51.78 | -19.27 | fail / fail / pass |
| fast_selective | 100 | 11.55 | 41.32 | -29.60 | fail / fail / pass |
| breadth_selective | 100 | 10.63 | 49.68 | -21.90 | fail / fail / pass |
| defensive_selective | 100 | 8.92 | 47.59 | -17.36 | pass / fail / fail |
| breadth_sector | 100 | 7.28 | 48.65 | -22.12 | fail / fail / pass |

## Monthly returns and positions at 25 bps

Monthly net returns are calendar-month closing NAV divided by the prior month end NAV, after modeled fees and liquidation reserve. Mean and median include all 144 observed months and partial December 2026. New positions are instrument flat-to-positive episodes, not signals; repeat entries count separately. A zero-holdings month has no held instrument on any session.

| Model | Mean monthly net % | Median monthly net % | Months with 1 new position | Months with 20–30 new positions | Zero-holdings months |
|---|---:|---:|---:|---:|---:|
| swing-growth-v3 | 0.81 | 0.49 | 4 | 0 | 3 |
| swing-growth-v4 | 0.91 | 0.06 | 5 | 0 | 14 |
| fast | 1.43 | 1.22 | 0 | 0 | 0 |
| fast_selective | 1.22 | 0.92 | 1 | 0 | 0 |
| breadth | 1.33 | 0.98 | 6 | 0 | 0 |
| breadth_selective | 1.11 | 0.78 | 5 | 0 | 0 |
| breadth_sector | 0.93 | 1.01 | 0 | 1 | 0 |
| defensive | 0.80 | 0.67 | 5 | 0 | 0 |
| defensive_selective | 0.93 | 0.50 | 4 | 0 | 0 |

The [monthly CSV](selective_monthly_all.csv) includes all models, costs, monthly holdings, zero-holding sessions and exposure. Do not treat a count as a quota.

## Regime and data sensitivity

Regime labels are based on the prior-session cohort median 20-session return: rally > +2%, bear < −2%, otherwise sideways. Per-regime session counts and mean daily returns are in [candidate results](selective_results.json) and [control results](portfolio_research.json). They are descriptive and not independent samples.

| Model | Held instrument-sessions with >35% absolute close jump | Absolute prior quantity × close change, ₹ | Missing same-day bars / open mismatches |
|---|---:|---:|---:|
| swing-growth-v3 | 0 | 0 | 0 / 0 |
| swing-growth-v4 | 0 | 0 | 0 / 0 |
| fast | 2 | 72,158 | 0 / 0 |
| fast_selective | 2 | 121,202 | 0 / 0 |
| breadth | 3 | 262,009 | 0 / 0 |
| breadth_selective | 3 | 206,624 | 0 / 0 |
| breadth_sector | 4 | 196,544 | 0 / 0 |
| defensive | 3 | 124,134 | 0 / 0 |
| defensive_selective | 3 | 115,426 | 0 / 0 |

This large-jump screen is a sensitivity flag, not a corrected P&L or a corporate-action detector: ordinary moves can qualify, smaller unbooked actions can matter, and execution may occur on the same date. Absolute prior quantity times price change is an unnetted exposure proxy, not an estimate of CAGR error. No same-day open mismatch or missing held mark was found in these modeled records, but adjusted bars, missing identity/entitlement history, and availability timestamps mean freshness and historical tradability are not established. Intraday stop prices are not checked against opens; skipped or stale orders cannot be fully reconstructed from filled orders alone. [Full audit](selective_price_audit.json).

The sector map is static, omits historical classification changes, and depends on today’s survivor-biased cohort; missing classifications are excluded. Incomplete historical constituents, unresolved dividends/demergers and price adjustment provenance prevent an investable conclusion. Simulated fills are complete and do not model partial fills or market impact. The standard CAGR target is not established and no candidate is promoted. Walk-forward and Nifty 500 remain deferred.

Reproduce with `PYTHONPATH=research/rotation_challenger:. .venv/bin/python research/rotation_challenger/selective_study.py "$HOME/SwingTradingAIAssistantData"` followed by the same invocation of `selective_audit.py`. [Candidate fills](selective_fills.csv), [hypotheses](selective_hypotheses.md), [source/data hashes and joint gates](selective_results.json), and the [previous full portfolio report](PORTFOLIO_REPORT.md) provide detail.
