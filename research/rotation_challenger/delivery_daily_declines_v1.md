# Were widespread daily declines an early warning?

[Analysis](delivery_daily_declines.py) · [Results](delivery_daily_declines_v1.json) · [Purchase-cost control](delivery_joint_losses_v1.md)

**Do not sell automatically on this signal.** Compared with positions below acquisition cost, daily declines flagged more distinct events, but also issued almost 5 times as many warnings. Frequency alone could explain the apparent improvement. After these warnings selective sizing still gained 1.20% on average over 20 sessions after the delay in 2016–2025.

## First 5% declines in a 20-session window, 2016–2025

| Account | Warning starts | Further drops of 5% | Distinct drops flagged | Expected by frequency | Matched return gap |
|---|---:|---:|---:|---:|---:|
| Rank-First Daily | 423 | 72 | 10/41 | 16.05 | −0.10 pp |
| Daily +25 bp | 420 | 76 | 9/41 | 16.12 | −0.14 pp |
| Selective sizing | 422 | 79 | 11/41 | 15.68 | −0.07 pp |
| Selective +25 bp | 418 | 80 | 9/41 | 15.53 | −0.32 pp |

In selective sizing, 179 of 422 observations finished negative. Of 340 matched pairs, 141 warnings and 143 earlier controls finished negative. Matched mean return differences were +0.91 points in 2016–2020 and −1.24 in 2021–2025. Only 9 of 41 distinct 5-session drops were flagged versus 12.74 expected. These observations overlap and do not represent independent trades.

## Method

Reproduce the 4 continuous control histories and prior study, using all closes from January 2015 through 14 December 2026. Reconcile every quantity after splits, sales, buys and identifier changes. Measure the shares remaining from yesterday at today's closing marks relative to the prior closing value of those same shares. Merge allocations by issuer. New shares are excluded from the decline count. At least 3 issuers must remain. The first 2 sessions lack sufficient common holdings. A warning starts when at least 2/3 of both issuer count and current value of the continuing positions have fallen. This measure includes valuation marks, which may not imply tradability.

Use the original delayed reference close, 5- and 20-session windows, matching and distinct first-crossing definitions. The delay excludes the entire next session, including the overnight gap. Further drops count warning windows that subsequently fell 5% below the reference. They can cover the same decline or a drop already in progress. Distinct drops count only the first qualifying crossing after each waiting period.

For the frequency comparison, retain the observed number of warning starts per calendar year and draw that many eligible decision dates uniformly without replacement in each year. For each distinct crossing, count dates that would give timely credit. Compute the probability of at least 1 such draw via the complement of the exact hypergeometric miss probability across years. Sum across crossings. This is a descriptive benchmark, not a significance test. It does not preserve spacing or regime. No cash, portfolio, risk or order rule changed.

Next isolate the 2015 decline shared by both profiles. The selective rule depends on 252 daily returns, so distinguish dates before its first eligible opportunity from later decisions.
