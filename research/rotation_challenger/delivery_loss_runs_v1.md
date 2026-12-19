# Losing streaks and portfolio exposure

[Matched replay](delivery_streak_replay.py) · [Analysis](delivery_loss_runs.py) · [Policy comparison](delivery_deployment_v1.md)

## Protocol fixed before viewing results

Measure every negative run in 4 matched research accounts across 1 January 2015 to 14 December 2026. Include the daily weak-market control and the rejected full-target variant at standard costs and an added 25 basis points per round trip. Reconcile balances, annual periods, fees, closed trades, win rates and terminal equity. Keep detailed accounts in the private data root.

- A run ends at a flat or positive observation. Count single losses too. Keep runs reaching the final observation flagged. Daily and monthly runs compound whole-account changes including unclosed positions. Report December 2026 separately because it is incomplete.
- Trades start when a company position opens across the account and finish when it returns to zero. Sum realized net rupees per completed trade streak. Exclude open positions. Break ties by the simulator's security order. Multiple sales at the same open have no reliable intra-open ordering, so also net all closed trades by exit date and study those sequences. Dates without a closure are absent from the latter series.
- Compare next close-to-close changes following 0, 1, 2 or 3+ negative days with the full set. Use the last completed close's market classification. Compare 2016–20 and 2021–25 separately and keep 2015 and 2026 visible. Repeated observations within long runs are dependent. Overnight changes precede any new opening fill. These tests cannot establish a tradable exit benefit.
- Compare the shared decline from 7 September 2018 to 23 March 2020. For each account express the previous marked position value as a fraction of that account's peak. Multiply by the day's pre-charge profit divided by that previous position value. This yields the daily gross contribution in units of the peak. Split the difference symmetrically using average payoff times the weight difference and average weight times the payoff difference. Subtract the difference in fees relative to the peaks and reconcile to the drawdown gap. Weight includes account drift. Payoff includes changing holdings and turnover. The decomposition is accounting, not a causal estimate of stock selection.
