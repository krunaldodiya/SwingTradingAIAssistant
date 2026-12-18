# Daily buying below the portfolio peak

18 December 2026 · [Aggregate accounts](delivery_peak_budget_v1.json) · [Replay](delivery_peak_budget.py)

**Reject the reduction.** It reduced growth and win rate at both costs, delayed recovery and left both drawdowns above 25%. Keeping the daily weak-market retention control here does not clear it for trading.

## Continuous portfolio

Nifty 500, ₹10 lakh starting cash, 1 January 2015 through 14 December 2026. Standard uses modeled Angel One delivery costs. Stress adds 25 basis points round trip. Both apply a shared 0.5% volume limit. Recovery counts sessions from peak until that peak was regained. Win rate uses closed instrument positions across allocations after costs.

| Costs | Buys | Net CAGR | Win rate | Max decline | Recovery | Closed positions | Mean invested |
|---|---|---:|---:|---:|---:|---:|---:|
| Standard | Control | 13.66% | 46.75% | 26.95% | 496 | 1,339 | 69.07% |
| Standard | Reduced | 12.06% | 46.06% | 26.42% | 549 | 1,359 | 64.40% |
| Stress | Control | 11.22% | 45.15% | 29.66% | 546 | 1,351 | 69.03% |
| Stress | Reduced | 9.62% | 44.87% | 27.53% | 572 | 1,375 | 63.30% |

At standard costs growth fell 1.60 points, win rate fell 0.69 and maximum decline improved 0.54. Under stress those changes were −1.60, −0.28 and 2.13 points of protection. Only the stressed risk improvement exceeded one point. Measured from the low, recovery took 172 versus 119 sessions at standard cost, and 195 versus 169 under stress.

Each evening, compare the sum of four closing account values with the highest such value including starting cash. At or below 87.5% of peak, halve already funded purchase quantities including additions, rounding down. Do not redistribute savings, raise price limits or alter sales. The trial reduced 5,420 reservations on 1,197 evenings at standard cost and 6,635 on 1,423 evenings under stress. These counts describe planned buys, not fills. Control intervention counters are disabled. Lower exposure persisted across recovery periods. In 2020 the standard trial gained 22.06% versus 28.60% for control. In 2023 it gained 53.18% versus 59.31%.

## Checks and scope

- Standard 2016–25 geometric growth fell from 13.95% to 12.05%. Stress fell from 11.49% to 9.73%. Use the product of the ten annual factors with holdings carried through. Including 2015 but excluding partial 2026 gave standard growth of 12.89% versus 11.11% and stressed growth of 10.48% versus 8.82%. The recorded annual factors through partial 2026 reproduce each terminal balance within one paisa.
- Reproduce the frozen daily accounts and compare synchronized curves, dated fills, sell obligations and metrics. Compare each four-book total to the resulting curve. On 545 sessions per account at least one book needed a separately verified close. Rebuild affected valuations from shares and cash and require agreement within half a paisa. These marks cannot authorize trades.
- Run this script from the [isolated simulator checkout](https://github.com/krunaldodiya/SwingTradingAIAssistant/tree/72e8b088b4e8c4bdfa3a5b24ef09207ab7035c27), placing its root, src and research/rotation_challenger first on PYTHONPATH. Supply --original-repo pointing to the main checkout with retained index evidence. Use a fresh script destination with no existing receipt. The wrapper uses the frozen simulator for control checks and replaces its candidate callback. Only the wrapper receipt describes the peak rule.
- Historical diagnostic only. Uses the synchronized simulator's frozen input vintage. The later split-corrected control comparison matched daily control NAV and fills, but the candidate was not retested on revised features. Neither unseen validation nor operational promotion is implied.
