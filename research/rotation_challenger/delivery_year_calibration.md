# Rank forecast reliability by decision year

[Calculation](delivery_year_calibration.py) · [Episode definitions](delivery_episode_rank_v1.md) · [Annual observations](delivery_episode_rank_v1.json)

Use only scored trades from 2016–25 decision cohorts in the archived comparison. Predictions use exits known strictly before each decision. The realized label can arrive later, including in 2026. Open trades, early observations without sufficient prior history and 2026 decisions are excluded. These are conditional win probabilities among filled, eventually closed trades. They cannot be transferred to every watchlist candidate.

| Account | Scored | Mean rank forecast | Realized | Annual gap | Rank Brier | Pooled Brier |
|---|---:|---:|---:|---:|---:|---:|
| Daily control | 1052 | 46.48% | 47.81% | 3.17 pp | 0.251342 | 0.250765 |
| Industry retention | 867 | 46.19% | 45.67% | 6.00 pp | 0.249609 | 0.248836 |
| Daily control stressed | 1065 | 44.27% | 46.29% | 3.56 pp | 0.250400 | 0.250006 |
| Industry retention stressed | 869 | 44.00% | 44.30% | 5.82 pp | 0.248231 | 0.247633 |

Annual gap averages the absolute difference between predicted and realized win rates by year, weighted by scored trades. It measures time drift and cannot assess calibration within probability bins. Every account had its largest rank underprediction in 2023 (10.80–13.91 points). The pooled forecast had lower squared error in all four comparisons. A constant 50% forecast scores 0.25. Differences are small and dependent trades limit inference.

Keep probabilities out of position sizing. Next compare forecasts with a fixed outcome horizon and include all eligible signals, tracking unfilled and censored cases separately. This is retrospective evidence, with no unseen validation claim.
