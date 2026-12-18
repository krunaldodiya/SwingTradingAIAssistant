# Four-allocation closing risk

**Classification caveat.** [Later identity audit](delivery_count_only_v1.md) found that the model included Unclassified as one industry bucket. Group exposure and limits here do not establish complete sector coverage.

[Aggregates](delivery_portfolio_risk_v1.json) · [Reconstruction](delivery_portfolio_risk.py) · [Portfolio comparison](delivery_sector_hold_v1.md)

Across all 2,961 sessions per account, aggregate actual shares after booked fills, share changes and custody transfers. Value with that day's EQ close or separately verified valuation evidence. Require cash plus position values to match saved equity within ₹0.01 every day. Group distinct instruments by dated issuer and use the strategy's industry mapping. Classification is historical research input, without a guarantee of point-in-time sector publication. Sector and industry in this table refer to the same available grouping.

| Daily account | Mean loss if all holdings fall 10% | Max issuer weight | Dates above 10% for one issuer | Dates above 25% for one group | Dates with >2 issuers in a group |
|---|---:|---:|---:|---:|---:|
| Weak-market control | 6.91% | 18.87% | 1,557 | 125 | 1,788 |
| Industry retention | 7.05% | 21.21% | 1,564 | 120 | 1,958 |
| Control stressed | 6.90% | 18.95% | 1,562 | 125 | 1,816 |
| Retention stressed | 7.05% | 20.80% | 1,574 | 124 | 2,074 |

A simultaneous 10% price drop leaves cash unchanged. This hypothetical shock excludes trading and charges. At maximum investment it would cost the industry trial 9.99% of equity. Closing weights include appreciation and unresolved sale obligations. Exceeding a proposed entry limit at the close does not establish a breach when a position was opened. The current four-allocation strategy differs from the constrained pooled challenger.

During the largest standard retention decline, from 8 February 2024 to 7 April 2025, one issuer exceeded 10% on 137 of 288 preceding closes. No group exceeded 25% then. Mean common shock was 6.85%. These are exposures before returns, not attribution of those losses to a specific stock.

For each complete 60-return window estimate volatility of the current closing weights using the sample covariance of aligned EQ returns. Sum instrument contributions by issuer and verify they reconcile to total variance. Cash has zero modeled return. The standard retention account had 2,347 scorable dates. Its mean annualized volatility estimate was 16.73%, and the largest issuer's mean share of variance was 18.43%. The estimates exclude cash-only and incomplete windows. They use no valuation-only substitutions. Reproduce with the frozen capacity checkout and the primary checkout argument used for the industry study.
