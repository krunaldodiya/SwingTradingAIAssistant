# Daily industry limits across four allocations

**Classification caveat.** [Later identity audit](delivery_count_only_v1.md) found that the model included Unclassified as one industry bucket. Group exposure and limits here do not establish complete sector coverage.

[Accounts](delivery_group_cap_v1.json) · [Matched declines](delivery_group_declines_v1.json) · [Entry checks](delivery_group_cap.py) · [Window reconciliation](delivery_group_declines.py)

**Decision.** The two-company rule reduced maximum drawdown in both halves of the decade. Keep this as a lower-risk comparator only. At standard costs it lost 1.01 points of annual growth and 2.18 points of win rate versus the issuer-only limit. At higher costs both five-year windows still breached 25%. The industry weight ceiling alone had little impact.

| Daily entry constraints | Net CAGR | Wins | Max decline | 2016–25 CAGR | Mean cash |
|---|---:|---:|---:|---:|---:|
| 10% issuer | 15.04% | 46.66% | 26.71% | 14.97% | 29.66% |
| Plus 25% industry | 14.92% | 46.75% | 26.73% | 14.93% | 29.70% |
| Both plus two issuers per industry | 14.03% | 44.48% | 24.35% | 13.84% | 32.53% |
| Issuer, stressed | 12.94% | 44.89% | 28.25% | 13.01% | 29.68% |
| Plus industry, stressed | 12.74% | 44.22% | 28.86% | 12.70% | 29.70% |
| Both plus two, stressed | 11.86% | 42.46% | 26.89% | 11.54% | 32.52% |

### Timing and exposure

The standard issuer-only account closed above 10% in one issuer on 1,511 of 2,961 sessions and reached 14.21%. The weight rule reduced 11 proposals and removed 22. It cut industry closes above 25% from 104 to 72. Highest industry weight fell from 30.58% to 27.87%. These are closing observations after prices, fills and fees. They do not identify the cause of each excess or imply an order breached its purchase limit.

The two-company rule blocked 1,443 proposals at standard costs and 1,436 under stress. With it, no industry exceeded 25% or two issuers at any close. The maximum issuer closing weight still reached 13.51% at standard costs. Non-tradable holdings and pending exits count until actually removed. Weight and count blocks can overlap for a partially reduced proposal. No cash is redirected.

| Matched period | Max decline, issuer | With both industry rules | Issuer stressed | Both rules stressed |
|---|---:|---:|---:|---:|
| 2016–20 | 26.48% | 23.94% | 27.87% | 26.89% |
| 2021–25 | 26.71% | 24.35% | 28.25% | 26.89% |

The standard recovery from the April 2025 low took 409 sessions versus 407 with the issuer ceiling alone. Peak-to-recovery time rose from 594 to 697 sessions because the peak moved earlier. Under stress the deepest loss with both rules occurred in 2018–20. A later decline was still unrecovered after 705 sessions at the cutoff. The matched replay compared all six accounts over seven overlapping peak-to-trough intervals and reconciled each annual return with actual NAV. These are retrospective scenarios, not independent forward samples.

### Reproduction and next decision

Use the synchronized checkout and primary repository argument described by the [issuer test](delivery_entry_cap_v1.md). Run the entry checks first, then the window reconciliation. The rule was fixed in c47c7631 before reading results. Both scripts reproduce prior receipts. Use January 2015 through 14 December 2026, Angel One delivery fees and another 25 basis points round trip under stress. Use the same industry labels as the daily ranking. No additional pooling, mandatory sales or automatic broker action.

Next isolate the two-company rule by itself from the issuer ceiling and measure whether displaced purchases were new companies or additions. Avoid selecting a replacement from outside the decision-time ranking. No promotion.
