# Does the same-allocation rank result depend on a few evenings?

**19 December 2026 IST · exploratory sensitivity check.** Keep the existing sizing rule. In the [funded comparison](delivery_reserved_rank_v1.md), the broad result was only +0.06 percentage points. We selected this subgroup after seeing the results. It cannot independently validate an entry rule.

For additions to holdings in the reviewed allocation, compare improving minus slipping names within the same current rank band (1–5, 6–10, 11+). Reproduce the original 2016–25 complete evenings first. Average all cross-group pair differences within each band, then average bands within each evening and give each evening equal weight. Outcomes are hypothetical 20-session net returns from the next open. A reservation does not imply a fill.

Fresh pairs have no qualifying pairing in the prior 20 decision sessions, tracking unordered security identifiers across rank bands and direction reversals even on dates with missing outcomes. Individuals can recur. Shared pairs require identical dates, symbols, direction and band in both cost histories. Shared fresh requires freshness in both. Different pairs can have overlapping return windows.

| Sample | Cost | Evenings | Mean gap (pp) | Median (pp) | Without highest 5 gaps (pp) | Lowest mean omitting 1 decision year (pp) | Positive offsets / 21 |
|---|---|---:|---:|---:|---:|---:|---:|
| Full | Standard | 124 | 1.61 | 1.84 | 0.61 | 0.64 | 15 |
| Full | Higher | 116 | 2.33 | 1.54 | 1.18 | 1.25 | 15 |
| Fresh | Standard | 96 | 1.39 | 1.52 | −0.03 | 0.67 | 12 |
| Fresh | Higher | 92 | 1.93 | 1.27 | 0.50 | 0.88 | 11 |
| Shared | Standard | 111 | 1.86 | 1.50 | 0.76 | 0.89 | 15 |
| Shared | Higher | 111 | 1.85 | 1.50 | 0.76 | 0.89 | 15 |
| Shared fresh | Standard | 84 | 1.42 | 0.89 | −0.08 | 0.74 | 13 |
| Shared fresh | Higher | 84 | 1.42 | 0.89 | −0.08 | 0.73 | 13 |

The apparent higher-cost advantage largely disappears when comparing identical pairs. Among shared fresh pairs, 46 of 84 evening gaps were positive at each cost level. Removing the 5 largest gaps reverses the mean. This deliberately asymmetric stress test measures sensitivity and cannot predict which dates to skip. Offsets group decision indices modulo 21 and have small samples. Historical membership coverage remains incomplete.

[Runner](delivery_reserved_influence.py) · [Aggregate evidence](delivery_reserved_influence_v1.json) · [Tests](test_delivery_reserved_influence.py). With the same private captures, compare calculate() with the saved JSON in memory. The runner creates a new output only if absent.
