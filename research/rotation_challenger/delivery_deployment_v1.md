# Whole-account deployment and a higher exposure target

The relevant denominator is total marked equity, including cash in all four allocations. Daily cash starts at initial capital and changes by executed purchases, sales and costs. An unfilled or reserved purchase remains cash. Average each closing cash percentage equally, including the first cash-only close. Count sessions with at least 75% cash and distinguish a short native ranking from later eligibility, financing, or fill failures.

[Deployment runner](delivery_deployment.py) · [Reference accounts](delivery_bear_hold_capacity_v2.json) · [Independent holdings audit](delivery_portfolio_risk_v1.md) · [Reviewed allocation cash](delivery_cash_sources_v1.md)

## Fixed comparison before interpreting results

[Full-target research runner](delivery_full_target.py) keeps the daily shortlist, relative order, weak-market retention logic and four-account rotation. Replace reduced target weights with 10% of the reviewed allocation per selected name. Keep missing slots empty. This tests removing exposure reductions, without concentrating an entire allocation in one stock. A ten-name allocation targets 100%. It does not instantly rebalance all four accounts. Different earlier fills may affect the later holdings used by retention. Keep price limits, fees, cash, whole shares and participation constraints. No broker interaction.

For both delivery costs and an extra 25 round-trip basis points, record closing exposure and the number of closes at or above 95% invested. Compare against each matched control, including recovery, completed trades, win rate and net CAGR. Keep 25% as the primary drawdown limit. In a separate conditional screen require drawdown no worse than 30% and at least three percentage points of improvement in both win rate and CAGR at each cost level. Three points is a provisional interpretation of a substantial improvement. Passing a screen alone does not qualify a rule for deployment. Require separate review of issuer and industry exposure, complete years and forward validity.

## Reproduction

Use a clean output location in a research checkout. Put the frozen capacity checkout's research/rotation_challenger directory first on PYTHONPATH, followed by this checkout's research/rotation_challenger directory, src and repository root. Run each module with the repository root as its --original-repo argument. Both compare six complete reference records before emitting any aggregate output. Use the original dedicated data root and retained exchange evidence. The frozen execution hashes are recorded in the linked reference accounts. Keep input and output receipts intact.
