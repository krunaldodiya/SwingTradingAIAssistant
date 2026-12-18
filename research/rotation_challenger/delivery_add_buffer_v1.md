# Keep the existing top-up threshold

18 December 2026 · Rank-First Daily with weak-market retention · ₹10 lakh · 2,961 sessions, January 2015 through 14 December 2026

[Original accounts](delivery_bear_hold_capacity_v2.json) · [Trial accounts](delivery_add_buffer_v1.json) · [Runner](delivery_add_buffer.py) · [Prior decision](delivery_funding_outcomes_v1.md)

| Delivery costs | Threshold | Net CAGR | Win rate | Max drawdown | Peak to recovery, sessions | Fills | Fees and modeled friction | Gross turnover |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Standard | 2% | 13.66% | 46.75% | 26.95% | 496 | 13,216 | ₹849,996 | ₹40.59 cr |
| Standard | 3% | 13.72% | 47.38% | 27.35% | 502 | 13,015 | ₹851,206 | ₹40.81 cr |
| Extra 25 bp | 2% | 11.22% | 45.15% | 29.66% | 546 | 13,204 | ₹1,205,589 | ₹34.47 cr |
| Extra 25 bp | 3% | 11.16% | 45.25% | 29.19% | 545 | 13,032 | ₹1,197,708 | ₹34.16 cr |

For a stock already in the reviewed allocation, skip a positive top-up below 3% of that allocation's value. Retain the existing 2% trim buffer, rank priority, entries, exits and 3% opening limit. Other allocations owning the same issuer do not by themselves qualify it for suppression. The 0.5% shared liquidity cap and queued exits still apply.

The trial filtered 484 requests at standard costs and 502 under stress. These are pre-reservation requests. Changing them also changes later cash and holdings. Standard turnover increased despite fewer fills. The result is within one percentage point on growth, win rate and drawdown in both comparisons. Both breach the 25% risk ceiling. The original strategy stays a research control.

All six reference records reproduced exactly. Annual balances and returns reconcile through partial 2026. Excluding 2026, 2015–2025 annual growth moved from 12.89% to 12.97% at standard costs. Over the matched 2016–2025 decade, the gain was only 0.03 percentage points. End values still include queued, unsold holdings worth ₹158,491 in the standard trial and ₹120,916 under stress. No live deployment or forward validation is implied.
