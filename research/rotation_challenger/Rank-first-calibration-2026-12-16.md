# Rank-first forecast audit · 16 December 2026

## Protocol fixed before inspecting full-pool outcomes

Use the existing calibration estimator on the original and volatility-scaled shortlists separately. Keep observations for every scheduled review and rank slot. A positive event means a strictly positive modeled 20-session return after costs from the permitted next open. A zero return is a non-win. Missing prices, unresolved actions, unavailable fills and censored observations are unscored. Report their counts. These labels measure signal outcomes and do not represent the win rate of a funded portfolio.

Use the prior regime and five rank groups of two shortlist slots each. For a decision at session t admit a prior label from s only if s + 20 < t. Require 100 observed outcomes on at least ten different review dates. Use the same earlier pooled probability if the group is sparse. Exclude rows without a pooled estimate. Preserve the actual five-session review spacing even across missing observations.

Compute mean predicted and observed frequency, Brier loss (mean squared probability error), pooled Brier and a fixed 50% reference. Report 10-percentage-point reliability bands, forecast counts, backoff frequency and yearly breakdown for 25 and 50 basis points. Keep the years through 2025 separate from partial 2026. Report matched names by date if useful. Use equal observation weighting. Treat overlapping outcomes as dependent. No model selection, tuning or deployment from this audit. A lower loss on these retrospective dates cannot establish performance on fresh data.

## Timing verification

A synthetic test changed the outcomes for the session 100 review from gains to losses. Neither forecast changed through session 120. The pooled estimate first responded on session 125, the next scheduled review. An initial ten outcomes per review produced the first valid probability at session 70 after ten fully mature cohorts. The comparison uses the existing [calibration implementation](portfolio_research.py) and is distinct from the earlier [whole-universe calibration](NIFTY500_CORE_RANK_CALIBRATION.md).

## Retrospective results

[Full-pool source](nifty500_full_pool_volatility_diagnostic_2026-12-16.json) · 593 scheduled reviews, January 2015 through 14 December 2026. Year refers to the decision date. The complete-years subset excludes any observation that matured after December 2025.

Loss is the mean squared error of the win probability. Lower is better. A constant 50% forecast scores 0.25. Backoff counts forecasts that used the pooled estimate for lack of group history.

### Rank-first

observed 5208, action or exit uncertain 602, next open above limit 58, entry ineligible 22, right censored 40.

#### 25 bps · 137 observed labels before first forecast

| Period or forecast band | Scored | Backoff | Predicted | Observed | Group loss | Pooled loss |
|---|---:|---:|---:|---:|---:|---:|
| All | 5071 | 1432 | 52.19% | 52.93% | 0.251015 | 0.250584 |
| Matured through 2025 | 4657 | 1432 | 52.17% | 52.74% | 0.251250 | 0.250809 |
| 2015 | 302 | 302 | 49.46% | 50.99% | 0.257787 | 0.257787 |
| 2016 | 427 | 427 | 48.86% | 51.05% | 0.253906 | 0.253906 |
| 2017 | 441 | 393 | 51.27% | 56.01% | 0.251973 | 0.250446 |
| 2018 | 424 | 235 | 51.66% | 46.93% | 0.251999 | 0.252189 |
| 2019 | 445 | 75 | 51.72% | 57.08% | 0.251529 | 0.248836 |
| 2020 | 452 | 0 | 53.11% | 57.74% | 0.245353 | 0.247197 |
| 2021 | 444 | 0 | 53.85% | 56.76% | 0.250574 | 0.246771 |
| 2022 | 434 | 0 | 53.71% | 47.70% | 0.251628 | 0.252990 |
| 2023 | 421 | 0 | 53.10% | 61.05% | 0.245585 | 0.244580 |
| 2024 | 445 | 0 | 53.21% | 46.52% | 0.252529 | 0.253881 |
| 2025 | 462 | 0 | 52.91% | 47.40% | 0.251767 | 0.252531 |
| 2026 | 374 | 0 | 52.55% | 55.88% | 0.249429 | 0.247659 |
| 40–50% | 1098 | 492 | 46.96% | 54.01% | 0.253476 | 0.253770 |
| 50–60% | 3943 | 940 | 53.59% | 52.88% | 0.249769 | 0.249587 |
| 60–70% | 30 | 0 | 60.50% | 20.00% | 0.324733 | 0.264967 |

#### 50 bps · 137 observed labels before first forecast

| Period or forecast band | Scored | Backoff | Predicted | Observed | Group loss | Pooled loss |
|---|---:|---:|---:|---:|---:|---:|
| All | 5071 | 1432 | 51.13% | 51.90% | 0.251558 | 0.251080 |
| Matured through 2025 | 4657 | 1432 | 51.10% | 51.71% | 0.251794 | 0.251264 |
| 2015 | 302 | 302 | 47.72% | 50.00% | 0.257465 | 0.257465 |
| 2016 | 427 | 427 | 47.60% | 49.88% | 0.254000 | 0.254000 |
| 2017 | 441 | 393 | 50.17% | 55.56% | 0.253396 | 0.251754 |
| 2018 | 424 | 235 | 50.69% | 46.23% | 0.251302 | 0.251521 |
| 2019 | 445 | 75 | 50.71% | 56.40% | 0.253150 | 0.249934 |
| 2020 | 452 | 0 | 52.09% | 56.64% | 0.246758 | 0.248574 |
| 2021 | 444 | 0 | 52.89% | 56.08% | 0.251203 | 0.247782 |
| 2022 | 434 | 0 | 52.74% | 46.08% | 0.252191 | 0.252804 |
| 2023 | 421 | 0 | 52.09% | 59.86% | 0.248259 | 0.246768 |
| 2024 | 445 | 0 | 52.26% | 45.39% | 0.251930 | 0.253156 |
| 2025 | 462 | 0 | 51.89% | 45.89% | 0.250725 | 0.252028 |
| 2026 | 374 | 0 | 51.54% | 54.81% | 0.250013 | 0.248811 |
| 40–50% | 1483 | 749 | 46.82% | 51.99% | 0.253504 | 0.253370 |
| 50–60% | 3573 | 683 | 52.88% | 52.03% | 0.250402 | 0.250086 |
| 60–70% | 15 | 0 | 60.08% | 13.33% | 0.334284 | 0.261371 |

### Volatility scaled

observed 5159, action or exit uncertain 658, next open above limit 55, incomplete price path 1, entry ineligible 17, right censored 40.

#### 25 bps · 147 observed labels before first forecast

| Period or forecast band | Scored | Backoff | Predicted | Observed | Group loss | Pooled loss |
|---|---:|---:|---:|---:|---:|---:|
| All | 5012 | 1411 | 53.68% | 54.43% | 0.249387 | 0.249194 |
| Matured through 2025 | 4598 | 1411 | 53.68% | 54.05% | 0.249894 | 0.249590 |
| 2015 | 290 | 290 | 52.03% | 55.17% | 0.250825 | 0.250825 |
| 2016 | 423 | 423 | 51.67% | 53.66% | 0.253204 | 0.253204 |
| 2017 | 441 | 397 | 54.29% | 58.96% | 0.246104 | 0.245604 |
| 2018 | 424 | 225 | 53.91% | 46.23% | 0.254292 | 0.255793 |
| 2019 | 433 | 76 | 53.18% | 57.74% | 0.247565 | 0.246529 |
| 2020 | 447 | 0 | 53.84% | 54.81% | 0.248243 | 0.248483 |
| 2021 | 443 | 0 | 54.29% | 56.88% | 0.245815 | 0.246089 |
| 2022 | 426 | 0 | 54.45% | 48.59% | 0.252263 | 0.253365 |
| 2023 | 414 | 0 | 53.59% | 62.08% | 0.247802 | 0.242482 |
| 2024 | 435 | 0 | 54.26% | 52.64% | 0.248540 | 0.250000 |
| 2025 | 462 | 0 | 54.24% | 47.19% | 0.254913 | 0.254220 |
| 2026 | 374 | 0 | 53.76% | 60.70% | 0.242615 | 0.243287 |
| 40–50% | 538 | 166 | 47.32% | 54.28% | 0.251175 | 0.250934 |
| 50–60% | 4293 | 1245 | 54.17% | 54.83% | 0.248188 | 0.248715 |
| 60–70% | 181 | 0 | 60.96% | 45.30% | 0.272513 | 0.255383 |

#### 50 bps · 147 observed labels before first forecast

| Period or forecast band | Scored | Backoff | Predicted | Observed | Group loss | Pooled loss |
|---|---:|---:|---:|---:|---:|---:|
| All | 5012 | 1411 | 52.50% | 53.43% | 0.250286 | 0.250050 |
| Matured through 2025 | 4598 | 1411 | 52.49% | 53.02% | 0.250732 | 0.250384 |
| 2015 | 290 | 290 | 49.78% | 54.14% | 0.252937 | 0.252937 |
| 2016 | 423 | 423 | 50.25% | 52.96% | 0.253601 | 0.253601 |
| 2017 | 441 | 397 | 53.14% | 57.82% | 0.248171 | 0.247536 |
| 2018 | 424 | 225 | 52.79% | 45.52% | 0.253467 | 0.254678 |
| 2019 | 433 | 76 | 52.08% | 57.04% | 0.248527 | 0.247788 |
| 2020 | 447 | 0 | 52.76% | 53.47% | 0.249683 | 0.249551 |
| 2021 | 443 | 0 | 53.26% | 56.43% | 0.246275 | 0.247031 |
| 2022 | 426 | 0 | 53.44% | 46.24% | 0.251879 | 0.253757 |
| 2023 | 414 | 0 | 52.47% | 61.59% | 0.250394 | 0.244644 |
| 2024 | 435 | 0 | 53.16% | 51.26% | 0.249986 | 0.250634 |
| 2025 | 462 | 0 | 53.20% | 46.32% | 0.253932 | 0.253344 |
| 2026 | 374 | 0 | 52.70% | 59.89% | 0.244792 | 0.245314 |
| 40–50% | 1003 | 319 | 47.46% | 55.13% | 0.252202 | 0.252151 |
| 50–60% | 3930 | 1092 | 53.62% | 53.21% | 0.249248 | 0.249424 |
| 60–70% | 79 | 0 | 60.88% | 43.04% | 0.277605 | 0.254477 |

## Decision

Retain the pooled frequency as the research comparison. Across both rankings and costs, the more detailed forecasts had higher Brier loss. On the original ranking at 25 bps, the average estimate was 52.19% and the observed frequency was 52.93%, yet even the pooled model scored slightly worse than a constant 50%. A close overall average can conceal poor discrimination between setups. Do not publish individual confidence scores based on these estimates.

The two rankings have different missing outcomes. On the 162 dates with all ten outcomes for both lists, volatility scaling raised the 20-session hit rate from 54.38% to 56.54% at normal costs. Average basket returns differed by −0.030 percentage points, with a similar result at doubled costs and −0.044 points through 2025. Those differences are effectively ties under the project's comparison tolerance. The predeclared profitability check failed. This screen cannot establish the effect on portfolio drawdown. Retain standard Rank-first for paper research.
