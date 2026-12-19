# Did recent losing exits predict better reentries?

[Matched results](delivery_reentry_pairs_v1.json) · [Analysis](delivery_reentry_pairs.py) · [Realized position history](delivery_reentry_losses_v1.md)

Do not change ranking or impose a loss-based cooldown. The realized gains on reentries did not translate into a stable 20-session selection advantage. The comparison is limited to previously held companies whose identities were observed by the close.

| Selective sizing | Matched dates | Return gap | Win-rate gap | Disjoint dates | Disjoint return gap |
|---|---:|---:|---:|---:|---:|
| 2016–2020 | 79 | +3.23 pp | +13.92 pp | 27 | +0.47 pp |
| 2021–2025 | 76 | −2.42 pp | −12.06 pp | 24 | −3.25 pp |
| 2016–2025 | 155 | +0.46 pp | +1.18 pp | 51 | −1.28 pp |
| 2016–2025 +25 bp | 162 | +1.28 pp | +1.65 pp | 54 | +0.13 pp |
| 2022–2025 | 58 | −1.07 pp | −5.17 pp | 19 | −2.80 pp |

Standard costs over the decade yielded 171 recent-loss appearances versus 209 other reentries. Their date-weighted averages were 1.90% versus 1.44% and 50.97% versus 49.78% profitable. The recent-loss side led on 76 of 155 evenings. Comparing only equally recent exits left 58 matched dates and reversed the differences to −0.26 points in returns and −4.60 points in win rate. The standard daily control led by 2.00 points across 160 evenings but lagged by 1.00 point on its disjoint sample.

Reproduce all 4 continuous accounts and verify the archived forward panel. Track issuer cash flows after charges across allocations until the last share is sold. Only use symbol-to-issuer links seen in holdings or executions through that evening. Exclude active issuers, unknown symbols, and issuers with multiple observed candidate securities on the same list. A recent loss requires a completed negative outcome within 20 sessions of the proposed next opening. The comparison includes other known flat prior holdings from the same native shortlist, regardless of whether the portfolio eventually purchased them. The second comparison restricts both arms to recent exits.

Use the existing hypothetical ₹25,000 size with a 3% maximum opening-price buffer. Require measurable returns from the next open to the open 20 sessions later for every included candidate, respecting price, event, capacity and charge checks. Exclusions affect measurement only. Average within each arm, then give each evening equal weight. Both decision and outcome must lie within the period. The disjoint sample starts after the previous outcome date. Full-history records include partial 2026. Comparisons are exploratory, omit unseen companies and cannot estimate the effect of rerouting cash or establish point-in-time index membership.
