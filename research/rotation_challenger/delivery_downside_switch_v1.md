# Should a lower downside history protect an incumbent in a rally?

18 December 2026 · [Accounts](delivery_downside_switch_v1.json) · [Replay](delivery_downside_switch.py) · [Split-adjusted controls](delivery_split_controls_v1.md)

**Reject.** Compared with the daily weak-market control, selective retention increased maximum decline by 2.15 percentage points, took 49 more sessions to regain the previous peak and improved net growth by only 0.30 points. Keeping every eligible peer had a 0.72-point growth advantage over control, within the one-point tolerance. Every account exceeded the 25% ceiling.

## Daily Nifty 500 accounts

1 January 2015 through 14 December 2026, ₹10 lakh initial cash, modeled Angel One delivery fees and 0.5% participation. Stress adds 25 basis points round trip. Recovery counts sessions from peak until that peak was regained. Fees are cumulative and vary with portfolio value.

| Rally choice | CAGR | Win rate | Max decline | Recovery | Fills | Fees ₹ |
|---|---:|---:|---:|---:|---:|---:|
| Native | 13.66% | 46.75% | 26.95% | 496 | 13,216 | 849,996 |
| Keep eligible peer | 14.38% | 47.18% | 27.23% | 501 | 12,464 | 820,488 |
| Require lower downside | 13.95% | 47.45% | 29.10% | 545 | 12,865 | 838,968 |
| Native stressed | 11.22% | 45.15% | 29.66% | 546 | 13,204 | 1,205,589 |
| Keep eligible peer stressed | 11.92% | 44.95% | 29.46% | 550 | 12,436 | 1,168,428 |
| Require lower downside stressed | 11.51% | 45.07% | 31.15% | 550 | 12,819 | 1,185,208 |

The selective rule changed 411 standard-cost reviews and kept 493 of 772 possible replacements. The unconditional variant changed 704 reviews and retained 939. Each trading history generates its own future opportunities. The selective account still carried ₹161,519 of pending sales at the end, or ₹125,012 under stress. The unconditional variant carried ₹169,354 or ₹131,245. All 48 new annual balances reconciled to cash and holdings and to compounded returns within ₹0.01.

## Method and limits

Only on rally closes, pair an outgoing top-20 incumbent with a proposed new position in the same labeled industry and allocation, preserving target weights. Exclude vetoed names and unclassified pairs. In the selective trial require a strictly smaller mean squared negative return over 60 aligned EQ sessions through the decision close, with positive returns contributing zero. Ties, uncertainty and incomplete histories preserve the native replacement. Other risk, sizing and exit rules stay fixed.

The replay verifies the original and split-adjusted controls before evaluating either variant. The 2,961 native ordered targets must match. Industry labels still lack historical timing evidence, so treat both trials as retrospective. Unclassified stocks can still affect the underlying native ranking.

With holdings carried forward, standard selective CAGR was 7.10% in 2016–20 and 21.08% in 2021–25 versus 7.44% and 20.86% for native. The ten complete years yielded 13.88% selective, 14.41% unconditional and 13.95% native. No independent forward performance claim. Further tuning of this threshold is unwarranted.

## Risk carried across years

The six saved accounts all bottomed on 23 March 2020 after peaks in August or September 2018. All 60 calendar returns for 2016–25 reconcile to the previous December NAV and year-end cash plus marked holdings within ₹0.01. For the native account at ordinary costs, 2020 returned +28.60% and its within-year drawdown was 19.39%. The continuous decline reached 26.95%.

A lower bound on the loss already present at the end of 2019 is 1 − (1 − continuous drawdown) / (1 − 2020 drawdown). The annual calculation includes the previous December close, so the fall from that close to the March trough cannot exceed the within-year maximum. Using unrounded account values, the minimum prior loss was 9.38% for native, 10.58% for peer retention and 12.20% for selective retention at ordinary costs. At stressed costs those bounds were 12.94%, 12.77% and 14.78%.

For each of the ten complete years, drop its return factor and take the ninth root of the product of the remaining nine. The peer retention advantage over native ranged from +0.04 to +1.02 percentage points at ordinary costs and −0.01 to +0.85 at stressed costs. This sensitivity check leaves subsequent holdings unchanged. It cannot establish a forward edge. Evaluate risk against the running portfolio peak across year boundaries.
