# Match industry slots by recent drawdown

## Protocol · 19 December 2026 IST

Use the split-corrected historical daily replay and the same weak-market retention policy. Among the first 20 eligible names, group equal known industry labels. When the group has more candidates than native shortlist slots, assign the same number of slots to names with the smallest maximum peak-to-close loss over the 60 returns ending on the decision evening. Require all 61 action-normalized closes on the exchange calendar for every peer in that contest and no unresolved events in the window. Leave incomplete groups unchanged. Resolve ties by original rank. Preserve winning incumbents in their original slots and replace only displaced names, in native rank order. Do not change lower ranks, slot weights, industry sequence, breadth exposure, native retention ranking, costs or exit rules. Industry labels have historical limitations.

Verify the corrected controls. At both costs compare 2015 through partial 2026 whole-account net CAGR, win rate, maximum drawdown, recovery, exposure, the 2016–2025 decade, each 5-year half and the sensitivity excluding 2021. Measure each change independently at 1 point. Require 25% maximum drawdown at each cost. Report a separate conditional 30% screen only with ≥3 points of improvement in both CAGR and win rate. A historical replay is insufficient for promotion.

## Results · 19 December 2026 IST

[Replay](delivery_peer_drawdown.py) · [Tests](test_delivery_peer_drawdown.py) · [Aggregate evidence](delivery_peer_drawdown_v1.json) · [Corrected controls](delivery_split_controls_v1.json)

The rule changed 2,617 of 2,961 daily shortlists with 6,201 slot replacements. These counts include repeated appearances. No top-20 price window was unscored. The industry sequence and weights held at shortlist construction, but actual holdings can differ through retention and fills.

| Metric | Daily | Peer trial | Daily +25 bps | Peer trial +25 bps |
|---|---:|---:|---:|---:|
| Net CAGR | 13.66% | 11.44% | 11.22% | 8.49% |
| Closed trade wins | 46.75% | 45.56% | 45.15% | 43.47% |
| Drawdown magnitude | 26.95% | 31.24% | 29.66% | 34.64% |
| Trough to recovery, sessions | 119 | 174 | 169 | 199 |
| Peak to recovery, sessions | 496 | 706 | 546 | 731 |
| Average invested | 69.07% | 67.20% | 69.02% | 67.13% |
| 2016–2020 CAGR | 7.44% | 6.42% | 4.93% | 3.61% |
| 2021–2025 CAGR | 20.86% | 18.58% | 18.46% | 15.38% |
| 2016–2025 CAGR | 13.95% | 12.34% | 11.49% | 9.34% |
| Excluding 2021 | 9.49% | 7.30% | 6.99% | 4.28% |

**Reject.** The trial materially regressed on all 3 primary measures at both cost levels and trailed in every overlapping 5-year window. Replacing the native industry choice with recent drawdown alone changed most lists without protecting account equity. No scanner changes. For the next selection study, compare how often the native choice outperforms the replacement over a common horizon separately from the effect of higher turnover. Do not assume the opposite screen works.
