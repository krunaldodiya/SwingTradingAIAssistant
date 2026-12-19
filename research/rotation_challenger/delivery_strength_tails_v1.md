# Why did stronger holdings lead after flat or positive months?

[Prior comparison](delivery_carried_strength_v1.md) · [Attribution](delivery_strength_tails.py) · [All sensitivities](delivery_strength_tails_v1.json)

Larger positive contributions explained the lead. The stronger half provided no consistent protection on losing trades. Excluding observations touching 2021 reduced the 10-year advantage below 1 percentage point in all 4 accounts. Keep the current weights.

## Selective sizing at standard costs

Differences below are **stronger minus weaker**, reversing the sign in the source study. They measure hypothetical 20-session changes in sale proceeds per rupee of opening market value. They are neither portfolio CAGR nor the benefit of switching holdings.

| Period | Stronger ahead | Gain difference | Loss difference | Net gap | Non-overlapping gap |
|---|---:|---:|---:|---:|---:|
| 2016–2020 | 17/29 | +0.86 pp | +0.25 pp | +1.11 pp | +0.93 pp |
| 2021–2025 | 18/34 | +2.67 pp | −0.50 pp | +2.17 pp | +1.74 pp |
| 2016–2025 | 36/64 | +1.97 pp | −0.08 pp | +1.89 pp | +0.73 pp |
| 2022–2025 | 12/25 | +0.36 pp | −0.74 pp | −0.38 pp | −1.21 pp |

One horizon crosses the boundary between the 2 halves. Each period requires the decision and terminal opening to fall inside its own dates. Positive loss differences mean less downside.

## Concentration checks over 2016–2025

| Account | Original | Omit 2021 | Zero top 5 winners in stronger group | Zero top 5 winners in each group | Zero both extremes in each group |
|---|---:|---:|---:|---:|---:|
| Rank-First Daily | +2.10 | +0.40 | +0.82 | +1.51 | +1.60 |
| Daily +25 bp | +2.04 | +0.32 | +0.75 | +1.45 | +1.56 |
| Selective sizing | +1.89 | +0.42 | +0.65 | +1.33 | +1.44 |
| Selective +25 bp | +2.02 | +0.43 | +0.76 | +1.45 | +1.53 |

All values in percentage points. The asymmetric check measures sensitivity to missing winners. Equal treatment of both groups leaves a larger lead. For selective sizing, 2021 is the only omitted year that brings the decade gap below 1 point. The later reversal is a stronger reason for caution than any single outlier.

Reproduce the saved study and verify each group's monthly weighted return. Hold the median cutoff fixed before any future exclusions. Each matched month has equal weight. Sort individual company-month contributions within each group over the sample, keeping original capital weights and observations when setting selected contributions to zero. Both extremes means 5 largest gains and 5 largest losses per group. Omitted years exclude every horizon touching that year. Non-overlapping comparisons take the earliest available decision after the last terminal open. The checks are retrospective and cannot select trades in advance. Company appearances can recur. No trading, ranking or paper-account behavior changed.
