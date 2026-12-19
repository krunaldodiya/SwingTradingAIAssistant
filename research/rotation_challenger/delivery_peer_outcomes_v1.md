# Did replacement names outperform on equal holding periods?

## Protocol · 19 December 2026 IST

Reproduce the [peer drawdown trial](delivery_peer_drawdown_v1.md) before attaching forward observations. Compare each original stock with the same-slot replacement from its own industry. Freeze the entire history of lists before reading any outcomes. Apply the existing isolated signal estimator to each stock separately. Use ₹25,000 nominal budget, 3% entry price buffer, whole shares, the following open and an exit 20 sessions after entry, verified exchange quotes, no conflicting events and the existing volume cap. Compute the same pair at standard costs and an extra 25 bps per round trip. Unavailable observations never count as losses or zeros.

Use only evenings on which all switches have paired observations for the primary comparison. Show all measurable pairs as sensitivity. Average within dates before averaging across evenings. Count wins, relative wins and ties separately. Report the 2016–2025 decade, 2 halves, excluding 2021, the partial boundary periods and 21 nonoverlapping starting offsets. Compare turnover using shortlist replacements per consecutive review and separately report actual simulated fills and rupee turnover. Portfolio ownership, repeated signals, variable order sizes, commissions and exits differ from these stand-alone returns. Neither study identifies a causal contribution from turnover. Historical industry and membership limitations remain.

## Results · 19 December 2026 IST

[Private replay builder](delivery_peer_panel.py) · [Analysis](delivery_peer_outcomes.py) · [Aggregates](delivery_peer_outcomes_v1.json)

The original and replacement portfolios reproduced. Of 2,617 changed dates and 6,201 swaps, 21 dates lacked a full horizon and 346 more had at least 1 unmeasurable pair. This leaves 2,250 complete dates and 5,160 pairs across the full sample. The decade includes 18 dates straddling the boundary between halves.

| Period | Complete dates | Pairs | Original mean | Replacement mean | Original win rate | Replacement win rate |
|---|---:|---:|---:|---:|---:|---:|
| 2016–2020 | 959 | 1,865 | 1.004% | −0.158% | 51.36% | 48.20% |
| 2021–2025 | 955 | 2,538 | 0.626% | 1.389% | 47.19% | 52.89% |
| 2016–2025 | 1,932 | 4,426 | 0.763% | 0.645% | 48.90% | 50.59% |
| Excluding 2021 | 1,769 | 4,197 | 0.643% | 0.210% | 49.57% | 49.36% |

The replacement won the direct comparison 51.10% of the time with equal evening weights. It lagged on average in 10 of 21 offsets. The decade gap was −0.118 points at both costs and −0.177 points including all available pairs at standard costs. The direction reversed across halves. The exploratory payoff breakdown shows why more wins did not imply higher average returns. With losses set to zero, the original contributed +4.959 points versus +4.577 for the replacement. With wins set to zero, losses contributed −4.196 and −3.932 points. The 0.264-point downside benefit did not offset 0.382 points less upside.

Across 2,960 consecutive reviews, the number of names entering the list rose from 3,617 to 4,545. Standard simulated fills rose from 13,216 to 14,625 and gross turnover from ₹40.59 crore to ₹40.91 crore. These totals depend on account size. Actual trades use different weights, entries, holding periods and sale rules. The 20-session diagnostic cannot attribute the portfolio CAGR gap to churn.

**Decision.** Keep the native ranking. To separate persistence from repeated observations, compare only the first appearance after 20 sessions without the same pair. Use the verified private panel and count prior appearances even when outcomes are unmeasurable.
