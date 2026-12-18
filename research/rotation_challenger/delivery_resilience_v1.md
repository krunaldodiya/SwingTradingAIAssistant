# Stock selection by relative strength on declining days

18 December 2026 · [Accounts](delivery_resilience_v1.json) · [Runner](delivery_resilience.py) · [Matched baseline](delivery_split_controls_v1.json) · [Benchmark windows](NIFTY500_FUND_PERIODS.md)

**Keep experimental.** The 2016–25 return improved, particularly in 2016–20, but the advantage largely disappears without 2021. Full-period win rate declined, recovery slowed and both maximum declines exceeded 25%.

| Portfolio | 2016–20 CAGR | 2021–25 CAGR | 2016–25 CAGR | Full CAGR | Wins | Max decline | Peak to recovery |
|---|---:|---:|---:|---:|---:|---:|---:|
| Daily control | 7.44% | 20.86% | 13.95% | 13.66% | 46.75% | 26.95% | 496 sessions |
| Relative strength | 10.71% | 21.16% | 15.81% | 14.56% | 45.98% | 26.47% | 595 sessions |
| Control stressed | 4.93% | 18.46% | 11.49% | 11.22% | 45.15% | 29.66% | 546 sessions |
| Relative strength stressed | 7.87% | 18.10% | 12.87% | 11.78% | 43.76% | 28.83% | Unrecovered |

The full simulation starts with ₹10 lakh on 1 January 2015 and ends 14 December 2026. All periods carry holdings forward. Win rates cover 1,581 closed positions for the candidate and 1,554 under stress. With the same modeled Angel One delivery costs and volume limits, the ten complete years led Nifty 500 TRI by about 1.05 points and trailed Parag Parikh Flexi Cap Direct by about 2.44 points using [published December 2025 returns](https://amc.ppfas.com/downloads/digital-factsheet/2025/december-2025/). Stress adds 25 basis points round trip. The higher-cost portfolio had not regained its July 2024 peak at the cutoff.

For each of the ten annual factors remove one and take the ninth root of the remaining product for each account. The candidate advantage ranges from 0.20 to 2.97 points, or −0.17 to 2.57 under stress. Omitting 2021 produces both minima. In that year the candidate gained 25.60 points more than control at standard costs, then trailed in 2023, 2024 and 2025. This check does not reset subsequent positions. Both annual paths reproduce final balances within one paisa.

## Method

Compute the median close-to-close return of the preceding session's dated cohort, requiring at least 100 aligned valid price pairs and excluding flagged uncertainties. All 3,204 changes including warmup had enough observations. On each review, use the last 60 changes through the decision close. Compare each of the first twenty ranked stocks with the median on negative-median days. With at least ten such days prefer a positive average difference, preserving rank within each group. Keep unmeasurable slots in place. Reapply the two-per-industry limit. Use the revised ranking in normal retention logic. This measures a change to selection and retention together.

The test changed shortlist membership on 2,651 of 2,961 evenings. The 7,272 promoted appearances count repeated names, not completed trades. Use the [split-controlled ranking procedure](delivery_steady_v1.md) with this runner and the unchanged steady-ranking framework. The reference must reproduce exactly first. Historical membership publication and industry label timing remain incomplete. These are retrospective comparisons, not independent walk-forward evidence. No change to the daily report.
