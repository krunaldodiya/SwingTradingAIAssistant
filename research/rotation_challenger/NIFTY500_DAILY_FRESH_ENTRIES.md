# Daily signal assessment and four-sleeve entry trial

Daily assessment and scheduled rebalancing answer different questions. On 16 December the paper close was absolute session 2962, phase 2, so no sleeve rebalance was due. The sealed ranking still contained ten verified signal candidates. All ten next-open decisions remained insufficient because the retained official calendar did not yet verify the next session. The separate cash inception had four ₹2.5 lakh sleeves and no holdings. No simulated reservations, fills or orders were created for the 16 December watchlist. The actual morning read for 17 December failed closed on missing calendar evidence. [Read-only December 16 evidence](nifty500_paper_daily_entries_2026-12-16.json) · [Paper handoff and verification](NIFTY500_RANK_FIRST_PAPER_HANDOFF.md)

## Portfolio result · 1 January 2015 through 14 December 2026

The off-review entry policy increased gross exposure, fills and turnover. It lowered CAGR slightly and reduced the closed-position win rate by more than one percentage point at each cost. At 25 bps it pushed drawdown from 24.54% past the 25% ceiling. At 50 bps both the corrected baseline and candidate exceeded the ceiling. Keep daily assessment for paper research. The added entry rule failed the existing joint selection criteria. [Matched account, fills and reservation audit](nifty500_daily_fresh_entries_2026-12-16.json)

| Cost | Account | Net CAGR | Instrument win | Max drawdown | Mean invested | Peak recovery | New positions | Gross turnover | Fees |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | Corrected four sleeves | 14.15% | 52.62% | 24.54% | 62.18% | 478 sessions | 815 | ₹19.03Cr | ₹2.38L |
| 25 bps | With daily fresh entries | 14.01% | 51.33% | 25.87% | 66.18% | 501 sessions | 1,068 | ₹21.70Cr | ₹2.71L |
| 50 bps | Corrected four sleeves | 13.12% | 51.98% | 25.22% | 62.21% | 491 sessions | 821 | ₹17.82Cr | ₹4.45L |
| 50 bps | With daily fresh entries | 12.86% | 50.62% | 25.76% | 65.87% | 501 sessions | 1,055 | ₹19.58Cr | ₹4.90L |

The CAGR changes were −0.14/−0.25 pp and the win-rate changes were −1.29/−1.36 pp at 25/50 bps. Drawdown worsened by 1.33/0.54 pp. The daily variant improved the prior-known bear regime’s mean net daily result at both costs. Rally and sideways mean results deteriorated.

| Prior-known regime | Sessions | 25 bps control → daily, mean net bps/session | 50 bps control → daily |
|---|---:|---:|---:|
| Sideways | 945 | 3.78 → 3.61 | 3.44 → 3.10 |
| Bear | 823 | 4.81 → 5.39 | 4.45 → 5.38 |
| Rally | 1,193 | 8.28 → 7.98 | 7.88 → 7.37 |

## Entry frequency and accounting

| Off-review census | 25 bps | 50 bps |
|---|---:|---:|
| Off-review closes | 2,368 | 2,368 |
| Qualifying shortlist observations | 23,658 | 23,658 |
| Already held or reserved in the account | 21,200 | 21,186 |
| No sleeve slot, cash or exposure room | 1,835 | 1,861 |
| Known action or lock | 15 | 15 |
| Incremental reservations | 608 | 596 |
| Reservations that filled | 597 | 587 |
| Distinct opening days with an incremental fill | 479 | 464 |

The original 593 review closes already had the native entry path. The trial adds only fresh names on intervening closes using a single ranking and the existing next-open limit. To avoid duplicate supplemental reservations, it excludes names already held or queued anywhere in the account. For a new name it tries the sleeve with the largest unreserved cash/exposure room first, breaking a tie by the fixed phase. It preserves the ten-position sleeve limit, two-per-industry cap, existing exposure ceiling and whole-share rules. It never spends expected sale proceeds. Held exits retain the original schedule and mandatory EQ gap treatment. This is one four-sleeve account throughout, with no alternative phase choice or artificial entry quota.

Both controls reproduced the finalized EQ-only timing account. Both challenger accounts reconciled with no held unpriced sessions or unresolved held events under available evidence. Modeled opportunity and fill counts are not live liquidity or order-capacity estimates. This test is retrospective and does not select an operating rule.

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-daily-fresh-entries "$HOME/SwingTradingAIAssistantData"
```

## How often a daily review added a purchase

17 December 2026 · independent count from the [retained reservation ledger](nifty500_daily_fresh_entries_2026-12-16.json)

| Measure | 25 bps | 50 bps |
|---|---:|---:|
| Additional review closes with a reservation out of 2,368 | 487 | 471 |
| Additional review closes followed by a fill | 479 (20.23%) | 464 (19.59%) |
| Median distinct additional fill days per complete month | 3 | 3 |
| Complete months with no additional fill days | 22 of 143 | 20 of 143 |
| Complete months with at least ten additional fill days | 2 of 143 | 1 of 143 |

Count unique review dates for reservations and unique opening dates with positive filled shares for executions. Count each opening once across all four sleeves. Monthly counts use the execution month, include months with no such purchase, and exclude partial December 2026. One additional fill day in that partial month is included in each full-window total. Scheduled purchases are outside these counts.

At base costs 21,200 of 23,658 qualifying stock observations represented an existing holding or reservation. Another 1,835 lacked available room under the slot, cash or exposure limits. Only 608 reservations remained after 15 action or lock exclusions. The same stock can appear on many evenings. A daily shortlist therefore substantially overstates the number of distinct new opportunities.
