# Rank-First Daily after 2 dated Nifty 500 corrections

[Source evidence](delivery_notice_supplement_v1.md) · [Replay](delivery_notice_trial.py) · [8 accounts](delivery_notice_trial_v1.json) · [Annual checks](delivery_notice_scorecard.py) · [Tests](test_delivery_notice_scorecard.py)

**Decision** — Retain selective sizing as a research candidate. Neither profile clears the 25% drawdown ceiling. Both still have 4 losing years among 11 complete years, in 2016, 2018, 2022 and 2025. No change to daily trading rules.

## Continuous accounts from 1 January 2015 to 14 December 2026

Each account started with ₹10 lakh. Results include modeled delivery costs before personal taxes. The stress case adds 25 basis points per round trip. Win rates use completed positions. Drawdown is the magnitude of the largest peak-to-trough loss. Recovery counts sessions from that peak.

| Profile | Cost | Roster | CAGR | Win rate | Drawdown | Invested | Ending ₹ lakh | Recovery |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Daily | Standard | Frozen | 13.66% | 46.75% | 26.95% | 69.07% | 46.20 | 496 |
| Daily | Standard | Revised | 13.71% | 47.11% | 26.96% | 69.08% | 46.46 | 496 |
| Selective | Standard | Frozen | 14.69% | 46.94% | 26.11% | 70.31% | 51.47 | 651 |
| Selective | Standard | Revised | 14.76% | 46.76% | 26.19% | 70.32% | 51.87 | 651 |
| Daily | Stress | Frozen | 11.22% | 45.15% | 29.66% | 69.02% | 35.65 | 546 |
| Daily | Stress | Revised | 11.16% | 45.16% | 29.30% | 69.02% | 35.41 | 546 |
| Selective | Stress | Frozen | 12.63% | 44.79% | 28.34% | 70.23% | 41.44 | 700 |
| Selective | Stress | Revised | 12.40% | 44.71% | 28.80% | 70.26% | 40.43 | 700 |

All within-profile corrections moved CAGR by less than 1 percentage point. Comparing the revised strategies, selective sizing led by 1.05 points at standard costs and 1.24 points under stress. Drawdown improved by 0.78 and 0.51 points respectively, while win rate fell by 0.35 and 0.45 points. At standard costs both recovered 119 sessions after the 23 March 2020 trough. Selective sizing peaked earlier, increasing time under water by 155 sessions.

## Separate complete-year comparison

| Revised account | 2016–2020 | 2021–2025 | 2016–2025 | Excluding 2021 from 2016–2025 |
|---|---:|---:|---:|---:|
| Daily | 7.41% | 20.81% | 13.91% | 9.38% |
| Selective | 8.11% | 22.94% | 15.29% | 10.05% |
| Daily stress | 5.01% | 18.28% | 11.45% | 6.92% |
| Selective stress | 6.04% | 19.90% | 12.76% | 7.83% |

These geometric means use the annual returns of the continuous accounts. Omitting 2021 does not reset holdings or remove its impact on later portfolio state. Without that year, both comparative advantages shrink below 1 point. The revised standard selective decade clears the 15% fallback floor, while the full period and higher-cost decade miss it.

## Validation and remaining gaps

The original 6 controls reproduced. Both cost levels matched the frozen daily and selective balances and fills. The annual checks reconcile each of 96 annual or partial periods against the prior balance and closing assets. Run the scorecard module against the saved receipt to repeat the checks. All 2015 balances match before either change.

The dated overlay removed CAIRN from 36 reviews and eliminated 3 stale buys in each daily control comparison. Crompton lacked 241 sessions of continuous price history. The pinned 31 March 2016 archive contained no matching quote within the required lookback for any of those dates. The second notice removed KPIT and added Shilpa Medicare for 23 reviews. The revised simulation recomputed the eligible cohort, breadth, rankings, shadow portfolio and volatility flags. The 2 corrections were applied together, so the total difference cannot be assigned to either trade alone.

These results remain exploratory. The corrections do not verify the other historical changes, prove publication timing for the monthly reports, or recover all omitted names. Next, check entry dates against exclusions across the retained workbook, including trades opened and closed between month-ends. Require original dated announcements and security identity evidence before adding any further historical corrections.
