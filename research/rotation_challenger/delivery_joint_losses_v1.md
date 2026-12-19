# Do simultaneous losses warn of deeper declines?

[Calculation](delivery_joint_losses.py) · [All 4 continuous accounts](delivery_joint_losses_v1.json) · [Monthly loss attribution](delivery_loss_patterns_v1.md)

**Reject a blanket exposure cut.** The signal rarely identified the first drop in time. In 2016–2025, selective sizing gave 86 warnings with a complete 20-session follow-up. After the 1-session delay, 16 of 86 (18.60%) preceded a further loss of at least 5% from the new reference close. The comparable frequency across all eligible dates was 461 of 2,457 (18.76%). The stricter test of early warning caught only 1 of 41 distinct first crossings.

## Following 20 sessions at standard costs

| Portfolio | Period | Matched pairs | Warning return | Earlier control | Difference | 5% losses in warning / control |
|---|---|---:|---:|---:|---:|---:|
| Selective | 2016–2020 | 34 | +1.23% | +0.31% | +0.92 pp | 2 / 4 |
| Selective | 2021–2025 | 33 | −1.63% | +0.46% | −2.08 pp | 11 / 2 |
| Daily | 2016–2020 | 32 | +0.92% | +0.05% | +0.87 pp | 3 / 5 |
| Daily | 2021–2025 | 37 | −0.44% | +0.69% | −1.13 pp | 11 / 3 |

Differences use unrounded figures. Both comparisons reversed at higher costs too. In the non-overlapping selective check there were only 9 pairs per half, with deficits of 1.29 and 2.68 points. The earlier deficit became a 1.44-point lead under stress. Over 5 sessions selective sizing flagged 2 of 41 distinct drops in the decade. A shorter horizon also failed to provide broad protection.

## Scope and definitions

Rebuild the prior loss study and verify all 4 accounts. Combine remaining modeled acquisition cost, including purchase charges, and marked value across allocations by issuer, with sales reducing basis proportionally. A close qualifies when at least 2/3 of issuers and 2/3 of invested value are below cost. Require at least 3 issuers. Treat missing breadth separately. Count each transition into the condition once. The initial cash session had insufficient holdings in each account. This measures concurrent weakness, not a pairwise return correlation.

Use the following close as the reference and observe the next 5 or 20 closes, counting a 5% loss at any of them. Exclude incomplete windows at each period boundary. Match to the most recent unused earlier non-warning close in the same market regime within 252 sessions, with exposure within 10 points, drawdown within 5 points, and the control outcome complete before the signal. For the disjoint comparison, retain pairs in warning order only when neither interval shares sessions with earlier retained pairs.

For early-warning coverage, count the first 5% decline from the highest prior close in the trailing horizon, starting at the first possible delayed reference. After a crossing, skip a full horizon and restart that reference window. Credit a warning only when its delayed reference falls within that same window strictly before the crossing and its own loss by that crossing reaches 5%. Several warnings can precede the same decline, and a later further loss can occur after the first crossing. These counts depend on the episode definition. The comparison includes retained marks and actual subsequent simulated trading. It cannot establish the effect of a new exit or any guaranteed protection. Historical membership limitations remain.

Next distinguish which part of the initial fall was already over by the warning and check an earlier measure based on concurrent daily declines rather than acquisition cost. Preserve the portfolio rules until validated.
