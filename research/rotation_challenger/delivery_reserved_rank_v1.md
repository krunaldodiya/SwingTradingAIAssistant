# Do funded additions to slipping holdings underperform?

## Protocol · 19 December 2026 IST

Use the fixed [common-peer rank definition](delivery_rank_movement_v1.md), unchanged 20-session labels and same significance screen. First reproduce the original four comparisons. Link the [corrected plan capture](delivery_amended_audit_v1.md) by date and security. Count a reservation only with positive integer shares, matching cost and a positive modeled price limit. Check total purchases and account NAV. Keep all private data in the existing data root.

1. Primary sample includes shortlisted reservations in already-held companies. Include holdings in any allocation using the same close-date issuer test. Separately show additions to shares held inside the reviewed allocation and purchases with holdings elsewhere only. Unmatched names outside the shortlist, unknown ownership and new companies are outside the addition comparison. Reconcile reservation counts and values.
2. Compare improving versus slipping within the same evening using equal weight across evenings. Repeat with each side weighted internally by the maximum cash reserved including modeled charges. Report 2016–25, both halves, dates below the Daily reference's prior year-end, remaining dates, exclusion of 2021, matched rank bands, 21 offsets and partial 2026 separately. Do not use fill status to select exposures. For the primary group require both cost cases to exceed or equal +1 point in mean return with directional consistency in halves, excluding 2021 and matching current rank bands before considering a portfolio test.
3. These are simulated reservations. Labels remain standardized hypothetical purchases. Weighting does not establish actual fill sizes, realized profits or portfolio effects. No optimization or rule change based solely on this sample.

## Main comparison · 19 December 2026 IST

**No allocation change.** The study reproduced all 4 original comparisons. At standard costs the improving group earned 1.37% versus 1.30% over 20 sessions. Its win rate was 53.35% versus 51.01%, but average losses were larger (−8.28% versus −7.63%). In the higher-cost sample the improving group trailed. The change in costs affects the historical account and which stocks receive reservations.

| All held additions | Evenings | Mean gap (pp) | Cash-weighted gap (pp) | Same-band evenings | Same-band gap (pp) |
|---|---:|---:|---:|---:|---:|
| 2016–25 | 338 | +0.06 | +0.11 | 240 | +0.23 |
| 2016–20 | 162 | +0.88 | +0.93 | 107 | +0.12 |
| 2021–25 | 176 | −0.69 | −0.65 | 133 | +0.31 |
| Excluding 2021 | 316 | −0.04 | −0.01 | 222 | +0.39 |
| Below previous year-end | 115 | +0.17 | +0.004 | 80 | +0.39 |
| Higher costs, 2016–25 | 334 | −0.33 | −0.33 | 230 | +0.55 |

The 2016–25 gap was positive in 12 of 21 offsets at standard cost and 9 at higher cost. Across the full capture the 7,153 standard reservations comprise 2,402 same-allocation additions, 2,972 additions to holdings elsewhere, 1,381 new companies, 66 with unclear ownership and 332 outside the shortlist. The corresponding stressed counts are 2,407, 2,965, 1,378, 62 and 322, totaling 7,134. Each reservation is counted on its own decision date. Sums of reserved amounts include reused capital.

Within the same allocation and current rank band, improving names led by 1.61 points on 124 evenings and 2.33 on 116 stressed evenings. The broader same-allocation comparison reversed between halves. Holdings elsewhere also behaved differently. The narrow result is an exploratory subgroup. Inspect matched dates across costs, outliers and repeat appearances before any new hypothesis. The two groups are matched separately, so their evening counts do not sum to the overall count.

[Method](delivery_reserved_rank.py) · [All comparisons](delivery_reserved_rank_v1.json) · [Tests](test_delivery_reserved_rank.py). Run delivery_reserved_rank with the prior private captures and a fresh destination. Results are aggregate research only.
