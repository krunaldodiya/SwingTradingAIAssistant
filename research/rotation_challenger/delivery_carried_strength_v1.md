# Did weaker holdings continue to fall after losing months?

[Monthly results](delivery_carried_strength_v1.json) · [Quote replay](delivery_carried_quotes.py) · [Comparison](delivery_carried_strength.py) · [Original loss attribution](delivery_loss_patterns_v1.md)

No consistent evidence supports selling the weaker half of holdings following a monthly loss. Selective sizing had 174 gains and 154 losses among 328 measured weaker holdings over 55 matched losing months in 2016–2025. Their advantage was under 1 percentage point and changed direction between periods.

| Selective sizing after losses | Months | Weaker | Stronger | Weak minus strong | Non-overlapping difference |
|---|---:|---:|---:|---:|---:|
| 2016–2020 | 30 | 1.19% | 1.21% | −0.03 pp | −0.34 pp |
| 2021–2025 | 25 | 0.57% | −1.22% | +1.79 pp | +0.91 pp |
| 2016–2025 | 55 | 0.91% | 0.11% | +0.80 pp | +0.21 pp |
| 2016–2025 +25 bp | 55 | 0.93% | 0.11% | +0.82 pp | +0.16 pp |
| 2015–partial 2026 | 66 | 1.55% | 1.09% | +0.46 pp | +0.14 pp |

The 10-year gap shrank to +0.12 pp when requiring complete histories and outcomes except median ties. Rank-First Daily at standard costs showed +0.51 pp overall and −0.23 pp without overlap. After nonnegative months selective sizing favored stronger stocks by 1.89 pp over the decade, but that reversed in 2022–2025. Check dependence on extreme winners before considering any ranking change.

## Definition and limitations

Use the 4 continuous accounts and their actual closing quantities across all allocations. For each complete month-end from January 2015 through November 2026, classify holdings below or above their median trailing 20-session price return. Require all 21 closes with positive volume and apply the existing action exclusions. Exclude ties. Determine the median before looking up any future outcome. Account signs use simulated NAV after costs.

Measure hypothetical sale proceeds after 20 sessions versus selling at the next opening, assuming no cash interest or reinvestment. Subtract modeled delivery sale charges in both cases, including the configured stress. Scale by opening market value. Test both openings for a valid price and volume and cap the combined shares at 0.5% of prior median traded value. Exclude flagged events and incomplete horizons. Capacity checks are per company in isolation. The result is a fixed-horizon opportunity comparison, without imposing the actual interim sale rules. It does not establish executable returns, portfolio CAGR or an improved risk profile.

Weight by starting market value inside each group then equally across months with both groups. Report equal-stock sensitivity and separate gains and losses. Both the decision date and terminal opening must lie inside the stated period. Non-overlapping observations use the earliest decision strictly after the previous outcome. The last incomplete horizon stays in the records. Overlap, selected holdings, exclusions, repeated tests and incomplete point-in-time membership restrict inference. No change to strategy or live execution.
