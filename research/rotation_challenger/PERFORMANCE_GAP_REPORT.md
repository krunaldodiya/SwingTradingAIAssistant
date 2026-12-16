# Breadth, Fast and Defensive performance gap

This study uses the corrected action-aware 2015–2026 replay on the same 196-name Nifty 200 and 475-name Nifty 500 frozen samples, ₹10 lakh starting cash, and 25, 50 and 100 bps modeled round-trip costs. It runs the three original rotation families and one change at a time. The complete run is retrospective and uses the already studied 2,960 sessions. The underlying cohort and corporate-action gaps remain material.

[The predeclared follow-up rules](practical_hypotheses.md) test positive returns over 20, 60 and 120 completed sessions, a one-name industry limit per sleeve, and a 15% peak-close exit. Existing execution, when rebalancing can occur, starting capital, action handling, transaction costs, and all unmodified ranking inputs remain fixed. Each candidate compares separately with the corresponding family and corrected V3/V4. The one-point practical comparison and absolute 25% drawdown ceiling apply to unrounded figures. The 15% fallback floor is separate from those comparisons.

## Results and decision

None of the 54 candidate accounts reached the 15% fallback CAGR. The highest candidate was Nifty 500 Breadth with one name per industry at 13.22% CAGR, 50.40% win rate and −26.40% drawdown at 25 bps. Its win rate regressed by 1.33 points versus Breadth, and it exceeded the drawdown ceiling. Nifty 200 Breadth with the same rule tied the family on all three metrics at 25 bps. At 50 bps it reduced drawdown by 1.14 points to −24.83%, with CAGR and win rate practically tied, but net CAGR was only 11.14%. No candidate qualifies.

The peak-close rule reduced Nifty 200 Fast drawdown from −36.04% to −28.31% at 25 bps, while CAGR fell from 13.28% to 11.72% and win rate from 45.39% to 43.27%. The persistence gate reduced CAGR and win rate in all six family-and-universe pairs at 25 bps.

Each result cell is net CAGR / closed-instrument win rate / max drawdown, in percent.

| Universe | Family | Rule | 25 bps | 50 bps | 100 bps |
|---|---|---|---:|---:|---:|
| Nifty 200 | Fast | Reference | 13.28 / 45.39 / -36.04 | 12.22 / 44.35 / -37.59 | 10.09 / 42.28 / -40.10 |
| Nifty 200 | Fast | Persistent leadership | 10.07 / 42.76 / -29.79 | 8.74 / 41.52 / -34.45 | 6.43 / 39.35 / -41.53 |
| Nifty 200 | Fast | One per industry | 11.07 / 43.95 / -34.90 | 9.91 / 42.93 / -36.19 | 7.63 / 40.89 / -40.48 |
| Nifty 200 | Fast | Peak-close exit | 11.72 / 43.27 / -28.31 | 10.44 / 42.36 / -29.80 | 7.81 / 39.18 / -33.60 |
| Nifty 200 | Breadth | Reference | 12.84 / 52.32 / -24.60 | 11.98 / 50.43 / -25.97 | 10.21 / 48.36 / -28.57 |
| Nifty 200 | Breadth | Persistent leadership | 10.60 / 43.98 / -23.65 | 9.51 / 43.25 / -25.24 | 7.21 / 40.55 / -28.55 |
| Nifty 200 | Breadth | One per industry | 11.99 / 52.13 / -23.73 | 11.14 / 51.10 / -24.83 | 9.21 / 48.11 / -27.57 |
| Nifty 200 | Breadth | Peak-close exit | 10.52 / 48.88 / -19.34 | 9.38 / 47.04 / -21.16 | 7.19 / 43.73 / -24.60 |
| Nifty 200 | Defensive | Reference | 8.01 / 53.97 / -15.04 | 7.43 / 52.15 / -16.02 | 6.45 / 48.34 / -17.66 |
| Nifty 200 | Defensive | Persistent leadership | 6.75 / 44.43 / -14.13 | 6.01 / 43.29 / -15.34 | 4.62 / 41.30 / -17.53 |
| Nifty 200 | Defensive | One per industry | 7.41 / 50.62 / -14.64 | 6.84 / 49.77 / -15.39 | 5.68 / 46.62 / -17.19 |
| Nifty 200 | Defensive | Peak-close exit | 6.40 / 50.06 / -11.80 | 5.70 / 47.99 / -12.92 | 4.55 / 44.57 / -14.74 |
| Nifty 500 | Fast | Reference | 11.50 / 45.54 / -30.61 | 10.43 / 44.22 / -31.68 | 8.35 / 41.84 / -34.38 |
| Nifty 500 | Fast | Persistent leadership | 9.60 / 42.67 / -26.11 | 8.41 / 42.22 / -27.75 | 5.74 / 38.79 / -34.91 |
| Nifty 500 | Fast | One per industry | 12.21 / 47.18 / -28.75 | 11.03 / 46.34 / -30.10 | 8.76 / 44.67 / -33.00 |
| Nifty 500 | Fast | Peak-close exit | 9.27 / 43.30 / -30.10 | 7.73 / 42.29 / -32.21 | 5.34 / 39.08 / -35.96 |
| Nifty 500 | Breadth | Reference | 12.94 / 51.73 / -26.53 | 11.97 / 51.16 / -27.30 | 10.09 / 49.28 / -28.50 |
| Nifty 500 | Breadth | Persistent leadership | 10.97 / 42.44 / -25.48 | 9.69 / 41.87 / -27.20 | 7.48 / 40.36 / -29.98 |
| Nifty 500 | Breadth | One per industry | 13.22 / 50.40 / -26.40 | 12.23 / 50.07 / -27.06 | 10.26 / 48.28 / -29.45 |
| Nifty 500 | Breadth | Peak-close exit | 11.13 / 47.21 / -25.70 | 9.95 / 46.78 / -26.77 | 7.47 / 44.09 / -28.84 |
| Nifty 500 | Defensive | Reference | 9.21 / 51.22 / -14.18 | 8.61 / 50.14 / -14.93 | 7.39 / 48.58 / -16.73 |
| Nifty 500 | Defensive | Persistent leadership | 8.23 / 43.99 / -15.54 | 7.41 / 43.08 / -16.45 | 5.87 / 40.89 / -18.70 |
| Nifty 500 | Defensive | One per industry | 8.74 / 50.06 / -15.13 | 8.18 / 49.37 / -15.84 | 6.92 / 47.10 / -16.84 |
| Nifty 500 | Defensive | Peak-close exit | 7.73 / 48.04 / -12.80 | 7.03 / 46.93 / -13.53 | 5.63 / 44.69 / -15.04 |

## Worst drawdown and failed leadership

| Universe and family | Worst drawdown peak to trough | NAV loss ₹ | Largest negative issuer contribution ₹ | Largest negative industry contribution ₹ | Failed 20-session entries |
|---|---|---:|---|---|---:|
| Nifty 200 Fast | 2018-01-23 to 2020-03-23 | -422,627 | ADANIENT -105,753 | Metals & Mining -205,762 | 341/726 (47.0%) |
| Nifty 200 Breadth | 2018-01-23 to 2020-03-23 | -350,404 | JINDALSTEL -58,218 | Metals & Mining -121,234 | 280/591 (47.4%) |
| Nifty 200 Defensive | 2018-01-23 to 2020-03-23 | -189,506 | JINDALSTEL -31,353 | Metals & Mining -59,713 | 290/614 (47.2%) |
| Nifty 500 Fast | 2024-07-08 to 2026-03-23 | -1,307,092 | GRSE -148,067 | Capital Goods -465,379 | 367/791 (46.4%) |
| Nifty 500 Breadth | 2022-04-11 to 2023-02-27 | -771,382 | BLS -182,810 | Consumer Services -149,188 | 323/705 (45.8%) |
| Nifty 500 Defensive | 2018-01-23 to 2020-03-23 | -188,073 | AVANTIFEED -29,623 | Fast Moving Consumer Goods -77,595 | 346/751 (46.1%) |

Metals & Mining was the largest negative contributor during the worst drawdown of all three Nifty 200 families. For Fast it contributed ₹205,762 of the ₹422,627 decline, with a 7.78% full-period average and 21.73% highest closing exposure. Capital Goods had the biggest negative contribution during Nifty 500 Fast’s worst drawdown (₹465,379), with 7.98% average exposure and 22.05% highest closing exposure. These marked losses do not identify an independent sector effect. About 46% to 47% of mature entries across the six baselines had a negative 20-session outcome. The persistence test based on positive returns across three horizons did not convert that observation into higher portfolio returns.

| Universe and family | Held unresolved non-dividend events | Unresolved event stress CAGR change (pp) | Held dividend events | Indicated gross dividend ₹ |
|---|---:|---:|---:|---:|
| Nifty 200 Fast | 16 | +3.74 | 219 | 67,009 |
| Nifty 200 Breadth | 13 | +2.16 | 209 | 59,963 |
| Nifty 200 Defensive | 13 | +1.24 | 216 | 29,307 |
| Nifty 500 Fast | 21 | +5.19 | 196 | 59,367 |
| Nifty 500 Breadth | 17 | +2.68 | 206 | 60,339 |
| Nifty 500 Defensive | 19 | +1.56 | 217 | 31,364 |

At the largest stress, Nifty 500 Fast moved from 11.50% to 16.69% CAGR when unresolved event-date price contributions were removed with fills fixed. The 5.19-point change is a sensitivity, not a corrected return. No gross dividend estimate was credited. Earlier corporate-action records still lack payment dates, point-in-time identity continuity and proof of all distribution and reorganization entitlements. The frozen constituent and industry snapshots and the unmodeled execution constraints also limit investable conclusions. Walk-forward and promotion remain out of scope.

All 18 corrected family references reproduced at the three costs. All 72 account curves reconciled to their fill ledgers. The six baseline issuer attributions reconciled to daily NAV and the stated drawdown losses within ₹0.01. Thirty-two focused tests passed. [Complete results and attribution](performance_gap.json) · [All trial results CSV](performance_gap_results.csv).

## What the attribution measures

Issuer and industry marked P&L sum to the change in portfolio equity, including modeled fees, share-unit changes, and the liquidation fee reserve. Industry weight uses the frozen snapshot classifications and marked exposure as a share of closing NAV. Reported losses at peak-to-trough dates are contributions to the worst historical drawdown. Gross losses from losing episodes describe concentration in losses and are different from net returns for the same issuers. Marked P&L, exposure and unresolved notice sensitivities can overlap.

Failed leadership means that an instrument opened from flat was below its fee-adjusted entry value by the close of its twentieth held market session, counting the entry date as session one. The research measures this fixed-price outcome even when the simulated portfolio sold earlier. It censors entries without all twenty sessions. This is a diagnostic after the entry. It conveys neither a forecast nor proof of why a trade lost. A corporate-action-adjusted signal series supports the comparison where known share multipliers exist. Missing entitlements can still distort the observed price outcome.

The unbooked-event scenario keeps simulated fills fixed and removes marked price contributions on held unresolved non-dividend event dates. Gross indicated dividends remain separate and receive no assumed cash credit. Neither the concentration nor the leadership analysis settles missing payments, demerger proceeds, fractional claims or as-published corporate-action history.

Reproduce via `PYTHONPATH=research/rotation_challenger:. .venv/bin/python research/rotation_challenger/portfolio_research.py <retained-data-root> --performance-gap`. The [action-aware baseline](action_matrix.json) and [frozen raw archive manifest](universe_sources.json) are pinned. The [consolidated audit](CURRENT_ACTION_BACKTEST.md) records the governing data and execution limits.
