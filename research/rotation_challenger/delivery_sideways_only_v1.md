# Does volatility add value to sideways sizing?

## Pre-replay protocol · 19 December 2026 IST

Compare [selective sizing](delivery_sideways_exposure_v1.md) with a matched rule restoring the same full targets on all sideways closes after the same 252 returns have become available. The first 251 closes stay unchanged in both arms to avoid a different start date. Hold the original daily control, ranking, stock retention, per-allocation rotation, participation, exposure outside sideways periods, and fee models fixed. Check that every selective date is included. Compare the 2 trials against each other and the unchanged daily control at both costs, including 2016–2025, its 2 halves and the sensitivity excluding 2021.

Treat gaps below 1 percentage point as ties and evaluate downside separately. Report the 25% maximum drawdown gate and the conditional 30% research screen requiring at least 3 points of improvement in both CAGR and win rate versus the daily control. Compare utilization with 95–100%. This is a retrospective ablation. No automatic promotion.

## Results · 19 December 2026 IST

[Replay](delivery_sideways_only.py) · [Saved comparison](delivery_sideways_only_v1.json) · [Score checks](test_delivery_sideways_scorecard.py)

All 6 reference runs matched. The broader rule was eligible on 782 of 2,961 dates and changed targets on 357 at each cost level. Selective sizing changed 104 and 108 respectively. These counts describe allocation targets. Actual fills depend on positions, available cash, prices and liquidity.

| Measure | Selective | Sideways only | Selective +25 bps | Sideways only +25 bps |
|---|---:|---:|---:|---:|
| Average invested | 70.31% | 73.41% | 70.23% | 73.34% |
| Closes at ≥95% | 179 | 229 | 170 | 225 |
| Full period CAGR | 14.69% | 13.80% | 12.63% | 11.67% |
| Closed trade win rate | 46.94% | 46.17% | 44.79% | 44.63% |
| Maximum drawdown magnitude | 26.11% | 30.19% | 28.34% | 31.10% |
| Trough to recovery, sessions | 119 | 379 | 168 | 382 |
| Ending NAV in ₹ lakh | 51.47 | 46.91 | 41.44 | 37.40 |
| 2016–2020 CAGR | 8.16% | 6.70% | 6.18% | 4.23% |
| 2021–2025 CAGR | 22.66% | 22.54% | 20.10% | 20.61% |
| 2016–2025 CAGR | 15.18% | 14.35% | 12.92% | 12.12% |
| Excluding 2021 from that decade | 10.01% | 9.32% | 7.95% | 7.04% |

Relative to selective sizing, the broader rule lost less than 1 point on full-period growth and wins at both costs, but increased maximum drawdown by 4.08 and 2.76 points respectively. These are differences between maxima on different dates. The selective account bottomed on 23 March 2020. Both broader accounts peaked on 19 August 2015 and bottomed on 24 June 2016. In the shadow records, counting eligible decision dates from that peak inclusive until the trough exclusive gives 22 sideways dates after warm-up and 0 with elevated volatility in either fee model. This does not establish how much each of those decisions contributed.

**Decision.** Reject indiscriminate sideways expansion. Neither version satisfies the 25% risk gate or the conditional research screen. Retain the simpler daily control. The modest improvement in average utilization leaves a large gap to 95%. Next isolate whether the early losses came from new positions, additions, or reductions deferred by the larger targets. Compare both portfolios over identical peak-to-trough dates before attributing losses to the volatility condition.
