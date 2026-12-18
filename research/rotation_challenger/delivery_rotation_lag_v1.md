# Exposure between daily reviews

18 December 2026 · 2,960 Nifty 500 evening and next-session pairs · [Daily diagnostic](delivery_rotation_lag_v1.json) · [Source](delivery_rotation_lag.py)

**Decision.** Keep rotating reviews. This diagnostic offers weak evidence for forcing all allocations to trim on the same morning. It does not measure the return of an alternative strategy.

For the weak-market retention profile under standard delivery costs, lag appeared on 361 evenings, 12.2% of decisions. The average lag on those evenings was 12.96% of account value. The longest uninterrupted run was five sessions, which can span successive changes of target. Exposures peaked at 46.81% of NAV above the new target attributable to stale allocation targets.

| Next-session window | Lag days | Measurable | Sum of gross open-to-close contributions, basis points of portfolio NAV |
|---|---:|---:|---:|
| Entire replay | 361 | 296 | −262.47 |
| 2016–2020 | 138 | 124 | −346.61 |
| 2021–2025 | 147 | 104 | −19.27 |
| Worst decline after 7 September 2018 through 23 March 2020 | 50 | 45 | +65.51 |

Of 296 measured days, 157 contributions were negative. Median contribution was −0.26 basis points. On 7 October 2024 the proxy lost 177.33 bp and on 8 October gained 203.52 bp. The weighted mean open-to-close return on the measured excess exposure was −6.95 bp, before execution costs. At higher costs the retention portfolio recorded 362 lag days and −275.34 bp across 297 measured observations. Standard original profile had 357 lag days and −236.67 bp over 292 observations.

## Interpretation

At each close the ceiling is 50% when participation is below 50% and 100% otherwise, multiplied by 0.8 when the eligible median 20-session move is below −2%. For each nonreviewed allocation, cap actual holdings at its last reviewed market ceiling and count only the portion above today's ceiling. No credit for drift, thin shortlists or a sale in the active allocation. Sum excess across allocations without offsetting other cash. The resulting gross measure can exceed the account's net overexposure.

Apply the next open-to-close change of each affected allocation proportionally to that amount, normalized by the prior evening's total account value. Exclude the entire measurement if an affected position lacks a valid quote or has an action, lock, exit notice or unresolved transition. Keep those dates for duration. Selection bias may be material, especially for 2021–2025. No credit for overnight moves. No assumption of executable sales, re-entry, or portfolio effects after that close. Contributions are arithmetic sums on varying NAVs, neither compounded returns nor hypothetical CAGR. The worst decline was selected retrospectively.

All six underlying comparison accounts and four funding records reproduced. Reconstructed evening balances matched NAV within ₹0.01. Before any faster-sale experiment, isolate overnight versus intraday loss across the entire book and compare against the same-date market to locate avoidable risk.
