# Whole-account deployment and a higher exposure target

The relevant denominator is total marked equity, including cash in all four allocations. Daily cash starts at initial capital and changes by executed purchases, sales and costs. An unfilled or reserved purchase remains cash. Average each closing cash percentage equally, including the first cash-only close. Count sessions with at least 75% cash and distinguish a short native ranking from later eligibility, financing, or fill failures.

[Deployment runner](delivery_deployment.py) · [Reference accounts](delivery_bear_hold_capacity_v2.json) · [Independent holdings audit](delivery_portfolio_risk_v1.md) · [Reviewed allocation cash](delivery_cash_sources_v1.md)

## Fixed comparison before interpreting results

[Full-target research runner](delivery_full_target.py) keeps the daily shortlist, relative order, weak-market retention logic and four-account rotation. Replace reduced target weights with 10% of the reviewed allocation per selected name. Keep missing slots empty. This tests removing exposure reductions, without concentrating an entire allocation in one stock. A ten-name allocation targets 100%. It does not instantly rebalance all four accounts. Different earlier fills may affect the later holdings used by retention. Keep price limits, fees, cash, whole shares and participation constraints. No broker interaction.

For both delivery costs and an extra 25 round-trip basis points, record closing exposure and the number of closes at or above 95% invested. Compare against each matched control, including recovery, completed trades, win rate and net CAGR. Keep 25% as the primary drawdown limit. In a separate conditional screen require drawdown no worse than 30% and at least three percentage points of improvement in both win rate and CAGR at each cost level. Three points is a provisional interpretation of a substantial improvement. Passing a screen alone does not qualify a rule for deployment. Require separate review of issuer and industry exposure, complete years and forward validity.

## Reproduction

Use a clean output location in a research checkout. Put the frozen capacity checkout's research/rotation_challenger directory first on PYTHONPATH, followed by this checkout's research/rotation_challenger directory, src and repository root. Run each module with the repository root as its --original-repo argument. Both compare six complete reference records before emitting any aggregate output. Use the original dedicated data root and retained exchange evidence. The frozen execution hashes are recorded in the linked reference accounts. Keep input and output receipts intact.

## Verified baseline · 19 December 2026

[Recorded cash and native shortlist counts](delivery_deployment_v1.json). All six reference records matched. The current weak-market retention account averaged 69.07% invested over 2,961 closes with median investment of 76.48%. The holdings valuation audit independently implies 69.07% from a common shock. The gap to a 95% mean is 25.93 percentage points. These simulated exposures do not describe a broker account.

| Account | Mean cash | Median cash | Closes at least 75% cash |
|---|---:|---:|---:|
| Original daily | 31.45% | 23.95% | 7 |
| Weak-market retention | 30.93% | 23.52% | 6 |
| Original daily stressed | 31.57% | 24.05% | 7 |
| Weak-market retention stressed | 30.98% | 23.66% | 7 |

The standard retention account began entirely in cash on 1 January 2015. The next four closes were 19.86%, 44.49%, 67.72% and 77.97% invested. Each had purchases of ten symbols, potentially repeated across allocations. The native shortlist had ten names on 2,952 dates, nine on two, eight on three, seven on three and five on one. These are selected names before portfolio checks. A shortage of native names is rare. The first comparison therefore changes exposure scaling, leaving the ranking intact. No evidence yet that higher exposure improves the portfolio.

## Full-target result · 19 December 2026

**Reject uniform full targets.** The [recorded trial](delivery_full_target_v1.json) changed weights on 1,262 of 2,961 reviews at each cost level. Nine reviews had fewer than ten selected names. The trial lifts average exposure by about 18 points. It still misses 95% average utilization and shows large downside in 2018–20. Counts below use all closes from 1 January 2015 through 14 December 2026, including partial 2026.

| Account | Mean invested | Closes at 95–100% | Net CAGR | Closed trade wins | Max drawdown |
|---|---:|---:|---:|---:|---:|
| Daily | 69.07% | 166 (5.61%) | 13.66% | 46.75% | 26.95% |
| Full targets | 87.11% | 483 (16.31%) | 16.34% | 47.49% | 44.99% |
| Daily stressed | 69.02% | 158 (5.34%) | 11.22% | 45.15% | 29.66% |
| Full targets stressed | 87.12% | 506 (17.09%) | 14.20% | 45.50% | 46.39% |

Standard drawdown ran from 7 September 2018 to 23 March 2020. The trial regained its peak on 7 January 2021, 199 sessions after the low versus 119 in the control. Under stress, the trial took 220 sessions from the same low. Win-rate changes of +0.74 and +0.35 points are within tolerance. The gain in growth fails to offset either drawdown breach.

[Recompute matched years](delivery_exposure_windows.py) using the compounded change in total net assets, carrying holdings through 2015 year-end. [Fund comparison basis](NIFTY500_FUND_PERIODS.md). The first two columns are annualized five-year results. The last column shows a partial-year cumulative return.

| Account | 2016–20 | 2021–25 | 2016–25 | 2016–25 excluding 2021 | 2026 through 14 Dec |
|---|---:|---:|---:|---:|---:|
| Daily | 7.44% | 20.86% | 13.95% | 9.49% | 21.74% |
| Full targets | 4.15% | 25.62% | 14.38% | 8.99% | 36.49% |
| Daily stressed | 4.93% | 18.46% | 11.49% | 6.99% | 19.07% |
| Full targets stressed | 2.20% | 23.57% | 12.38% | 7.01% | 31.77% |

The decade improvements of 0.43 and 0.89 points are ties under the one-point rule. The trial trails the recorded 14.76% Nifty 500 TRI and 18.25% Parag Parikh Direct decade figures. Excluding 2021 compounds the nine remaining calendar returns without restarting the portfolio. It is a sensitivity check. Missing dividend and historical membership evidence still limit interpretation. No walk-forward claim.

Next isolate removal of the extra weak-market discount while keeping the existing breadth reduction. Hold the same eligibility rules and risk checks fixed. A higher target by itself does not ensure an affordable fill. Reassess issuer and industry concentration before considering any promotion.

## Follow-up protocol · 19 December 2026

[Selective sizing](delivery_breadth_target.py) retains the breadth control. It restores weak-market targets of 4% or 8% of the reviewed allocation to their native 5% or 10%, keeping normal targets, selected order, exits and cash checks. The full-target comparison above removed both layers. Compare capital deployment at both costs with the same account checks, full history, ten complete years and two halves. Treat 95% as a portfolio-level exposure target, never as an instruction to buy a specific security.

[Cash timing](delivery_cash_wait.py) uses actual open fills from the control and full-target accounts. Separate cash in allocations awaiting their first buying turn, proceeds net of fees received today, earlier proceeds still waiting for that allocation's next buying open, and all other cash. A buying turn means an opportunity under the rotation, even if no trade qualifies. The last bucket includes intentional reserves and unfilled orders. No proceeds fund purchases at the same open. Compare each ending balance to the simulation separately. The partition describes observed accounting, not returns from hypothetical faster purchases.

## Breadth-only sizing result · 19 December 2026

[Trial and matched periods](delivery_breadth_target_v1.json). Retain the existing weak-market reduction. Removing it changed 735 reviews and reproduced all six reference accounts. Both growth and win-rate changes were inside the one-point tolerance.

| Trial | Average invested | Closes at 95–100% | CAGR | Win rate | Max drawdown | Trough to recovery |
|---|---:|---:|---:|---:|---:|---:|
| Standard | 71.27% | 175 of 2,961 | 14.14% | 47.34% | 29.53% | 121 sessions |
| Stressed | 71.17% | 169 of 2,961 | 11.45% | 45.74% | 31.83% | 169 sessions |

The standard case added nine closes in the target band and gained 0.48 points of CAGR and 0.59 points of win rate. Drawdown worsened by 2.58 points and the stressed account exceeded 30%. In 2016–20, 2021–25 and 2016–25 the standard trial annualized at 7.29%, 21.46% and 14.15%. Stressed decade CAGR was 11.46%. Without 2021, standard annualized growth was 9.50% versus 9.49% in the control. This sensitivity excludes one year's factor without resetting the portfolio. No change to the scheduled workflow.

## Sale proceeds waiting for a buying turn · 19 December 2026

[Cash by source](delivery_cash_wait_v1.json). All six reference accounts and both full-target replays reproduced. Each allocation's cash reconciled to its ending ledger within ₹0.01. Each column of cash contributions is a mean percentage of total account value over 2,961 closing sessions. Each row sums to mean cash before rounding.

| Account | Initial allocation waiting | Sold today | Earlier sales waiting | Other cash | Total cash | Closes with over 5% awaiting reuse from sales |
|---|---:|---:|---:|---:|---:|---:|
| Daily | 0.08% | 3.21% | 9.55% | 18.09% | 30.93% | 2,174 |
| Full targets | 0.08% | 2.95% | 8.77% | 1.09% | 12.89% | 2,288 |
| Daily stressed | 0.08% | 3.21% | 9.55% | 18.13% | 30.98% | 2,179 |
| Full targets stressed | 0.08% | 2.94% | 8.76% | 1.09% | 12.88% | 2,270 |

Holding all trades and values fixed, subtracting the earlier-sale wait from mean cash would take the baseline to 78.62% invested and the rejected full-target run to 95.88%. These are accounting illustrations only. They assume every rupee in that bucket could be invested, including amounts that a weak market may require the strategy to hold back. These are not achievable-return estimates. Even removing that entire delay leaves the safer baseline far below 95%.

**Next comparison.** Keep native breadth and weak-market protection. Test an additional review of previously unfunded entries after sale proceeds become available, using the latest evening shortlist and existing holdings, with no same-open funding. Check pending sales, available data, price limits, overlapping issuers and industries, turnover, time to recovery and both cost scenarios. Do not promote the full-target profile to obtain higher utilization.
