# Losing streaks and portfolio exposure

[Matched replay](delivery_streak_replay.py) · [Analysis](delivery_loss_runs.py) · [Policy comparison](delivery_deployment_v1.md)

## Protocol fixed before viewing results

Measure every negative run in 4 matched research accounts across 1 January 2015 to 14 December 2026. Include the daily weak-market control and the rejected full-target variant at standard costs and an added 25 basis points per round trip. Reconcile balances, annual periods, fees, closed trades, win rates and terminal equity. Keep detailed accounts in the private data root.

- A run ends at a flat or positive observation. Count single losses too. Keep runs reaching the final observation flagged. Daily and monthly runs compound whole-account changes including unclosed positions. Report December 2026 separately because it is incomplete.
- Trades start when a company position opens across the account and finish when it returns to zero. Sum realized net rupees per completed trade streak. Exclude open positions. Break ties by the simulator's security order. Multiple sales at the same open have no reliable intra-open ordering, so also net all closed trades by exit date and study those sequences. Dates without a closure are absent from the latter series.
- Compare next close-to-close changes following 0, 1, 2 or 3+ negative days with the full set. Use the last completed close's market classification. Compare 2016–20 and 2021–25 separately and keep 2015 and 2026 visible. Repeated observations within long runs are dependent. Overnight changes precede any new opening fill. These tests cannot establish a tradable exit benefit.
- Compare the shared decline from 7 September 2018 to 23 March 2020. For each account express the previous marked position value as a fraction of that account's peak. Multiply by the day's pre-charge profit divided by that previous position value. This yields the daily gross contribution in units of the peak. Split the difference symmetrically using average payoff times the weight difference and average weight times the payoff difference. Subtract the difference in fees relative to the peaks and reconcile to the drawdown gap. Weight includes account drift. Payoff includes changing holdings and turnover. The decomposition is accounting, not a causal estimate of stock selection.

As a secondary check, flag only the 3rd loss of a streak. Skip the following session, then measure the next 5 complete close-to-close returns compounded. Accept the earliest non-overlapping event in each segment. Exclude incomplete or cross-segment outcomes. This avoids using an immediate rebound or gap that might have occurred before a new decision could be implemented. It still measures the original portfolio, without counterfactual trades.

## Results · 19 December 2026

[All run intervals, counts, losses and follow-up statistics](delivery_loss_runs_v1.json). Run lengths count consecutive observations of the stated type. Daily NAV includes the initial flat session. Each cell lists the number of runs followed by the longest length. The daily and monthly series include marked open positions. Net trade losses include all modeled charges on closed positions.

| Matched account | Daily | Complete months | Closed trades | Exit dates |
|---|---:|---:|---:|---:|
| Daily | 702 / 10 | 34 / 5 | 316 / 15 | 257 / 13 |
| Higher exposure | 695 / 10 | 34 / 5 | 295 / 16 | 239 / 13 |
| Daily stressed | 700 / 10 | 34 / 5 | 321 / 15 | 263 / 13 |
| Higher exposure stressed | 697 / 10 | 33 / 5 | 296 / 16 | 239 / 16 |

The base account lost on 1,311 of 2,961 closes. Its 10-session decline from 28 April to 12 May 2022 cost 11.79%. Higher exposure lost 15.43% during the same streak. Its worst uninterrupted daily run was shorter, losing 16.18% over 16–19 March 2020. For both accounts the worst monthly streak lasted from September 2018 to January 2019, losing 17.99% and 28.02% respectively. That 5-month loss is distinct from maximum drawdown, which can include intervening gains.

Of 1,339 closed positions, the baseline lost on 713. The longest trade streak lost ₹2,00,656 on 15 trades ending between 3 June and 4 July 2022. The largest cumulative loss in a trade streak was ₹2,55,575 between 15 October and 4 December 2024. Exit dates do not indicate when the exposures originated. Rupee losses depend on account size.

### Observations available at the close

| Baseline after 3+ losing days | Following sessions | Mean next return | Mean after any close | Delayed 5-session sample | Mean delayed return |
|---|---:|---:|---:|---:|---:|
| 2016–20 | 143 | −0.083% | +0.033% | 62 | +0.104% |
| 2021–25 | 114 | +0.163% | +0.085% | 49 | +0.186% |
| All | 289 | +0.049% | +0.058% | 132 | +0.185% |

The next return also reverses sign at higher costs and in the higher-exposure account across the 2 halves. In weak markets alone the baseline goes from −0.191% to +0.227%. The delayed returns are raw portfolio outcomes and do not establish excess returns. No automatic exit, extra purchase or pause after 3 losses is supported. Test closed-position losses by exit date separately, with comparisons against other dates in the same market state.

### Shared maximum drawdown

Over 377 sessions after the shared peak, higher exposure lost an additional 18.04 percentage points at standard costs. Differences in prior invested value relative to peak account size contributed −15.98 points, payoff per invested rupee contributed −3.54 and lower cumulative fee impact offset +1.48. At stressed costs the respective contributions were −17.31, −1.29 and +1.87 for a net −16.73 points. This explains why holding more equity through the decline was costly in these simulations. Average exposure over the full history alone cannot explain that result.

Reproduce with the frozen capacity checkout and the primary repository argument as in the [deployment audit](delivery_deployment_v1.md). The replay verifies all 6 reference accounts and both full-target trials and retains 4 matched private histories in the dedicated data root. Run the analysis in the primary checkout with the output absent. The archived report binds the private history digest. The source validates NAV hashes, modeled fees and completed trade counts. The 2016–25 results are retrospective and have no independent walk-forward status.
