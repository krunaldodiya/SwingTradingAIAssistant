# Selective exposure during sideways markets with elevated volatility

## Protocol · 19 December 2026 IST

The [earlier diagnostic](delivery_exposure_volatility_v1.md) identified this subgroup after examining outcomes. The full-target account had a positive 4-session mean advantage but deeper lower-tail losses in both halves. This is exploratory development on previously studied data. No independent validation claim.

In the reviewed allocation only, restore normal full weight of 10% per selected stock when the market is sideways and the shadow daily control's trailing 20-session volatility exceeds its trailing 252-session volatility. Use the daily control at the matching cost level and returns ending at the decision close. Preserve any empty slots. Keep all original targets on other dates including warm-up. No changes to rankings, retention, allocation rotation, liquidity constraints, cash timing or pricing. Changed target weights can affect reductions as well as buys. Count eligible dates and actual target changes separately.

Reproduce all 6 references, measure utilization, annualized return, closed-trade wins and peak decline at standard and stressed costs, and compare 2016–2020, 2021–2025 and excluding 2021. Keep 1 percentage point as the comparison tolerance, 25% as the primary risk limit, and 30% only as a separate research screen with gains of at least 3 points in both growth and wins. Keep the scheduled strategy unchanged.

## Results · 19 December 2026 IST

[Replay](delivery_sideways_exposure.py) · [Test cases](test_delivery_sideways_exposure.py) · [Results and annual balances](delivery_sideways_exposure_v1.json)

All 6 reference runs reproduced exactly. From January 2015 through 14 December 2026 the trial changed targets on 104 of 325 eligible dates at ordinary costs, and 108 of 331 under stress. These are target changes, not executed orders. Both accounts started with ₹10 lakh.

| Measure | Daily | Trial | Daily +25 bps | Trial +25 bps |
|---|---:|---:|---:|---:|
| CAGR | 13.66% | 14.69% | 11.22% | 12.63% |
| Closed company trade wins | 46.75% | 46.94% | 45.15% | 44.79% |
| Max drawdown magnitude | 26.95% | 26.11% | 29.66% | 28.34% |
| Trough to recovery, sessions | 119 | 119 | 169 | 168 |
| Peak to recovery, sessions | 496 | 651 | 546 | 700 |
| Average invested | 69.07% | 70.31% | 69.02% | 70.23% |
| Closes at ≥95% out of 2,961 | 166 | 179 | 158 | 170 |
| Closing NAV, ₹ lakh | 46.20 | 51.47 | 35.65 | 41.44 |
| 2016–2020 annualized | 7.44% | 8.16% | 4.93% | 6.18% |
| 2021–2025 annualized | 20.86% | 22.66% | 18.46% | 20.10% |
| 2016–2025 annualized | 13.95% | 15.18% | 11.49% | 12.92% |
| 2016–2025 excluding 2021 | 9.49% | 10.01% | 6.99% | 7.95% |

The trial led in all 6 overlapping 5-year windows at both cost levels, but the 9-year sensitivity excluding 2021 reduced the advantage to 0.53 and 0.96 points, inside tolerance. The stressed drawdown improvement of 1.32 points merits separate attention. Both trials peaked in January 2018 instead of September 2018, spending longer below their peak despite similar recoveries from 23 March 2020.

**Decision.** Retain as an exploratory comparison only. Neither risk gate passed. Win-rate differences are small and change sign under stress. Utilization remains far short of 95%. Compare the 104 changed dates against the same exposure change without the volatility condition to isolate whether the subgroup matters. Keep the shadow portfolio separate and preserve all daily controls. No live or scheduled change.
