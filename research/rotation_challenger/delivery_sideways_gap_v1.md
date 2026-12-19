# Shared decline from 19 August 2015 through 24 June 2016

[Portfolio replay](delivery_sideways_books.py) · [Matched attribution](delivery_sideways_gap.py) · [Aggregate amounts](delivery_sideways_gap_v1.json) · [Original ablation](delivery_sideways_only_v1.md)

Across 208 sessions the broader sideways sizing rule lost 30.19% against 26.04% for the daily control at standard costs. The selective rule had no eligible decision before this trough, so its policy matches the control through this interval. The first fill difference occurred on 8 January 2016. Under stress the broader rule lost 31.10% versus 27.28%. These matched gaps of 4.15 and 3.83 points differ from comparing each version's worst decline independently.

| Broader minus daily, ₹ | Standard | +25 bps |
|---|---:|---:|
| Shares retained when daily sold more | −43,771.80 | −42,372.20 |
| Larger additions to existing issuers | −9,417.85 | −6,151.10 |
| Larger new issuer purchases | −976.20 | −1,733.45 |
| Smaller purchases | +7,315.00 | +8,133.80 |
| Extra sales | +343.20 | +772.05 |
| Incremental fee effect | −2,289.01 | −3,113.26 |
| Net difference | −48,796.66 | −44,464.16 |

## Method and limits

Replay all 6 controls and the 2 broader trials, requiring exact agreement with saved evidence. Retain dated simulated holdings, issuer identifiers, opening fills, share adjustments and closing valuations privately. Reconcile cash plus marked holdings at each close to ₹0.01 in the 4 matched books. Start from an identical peak portfolio for each pair. Verify the broader peak and trough against the published run.

Within each allocation and security cancel common fills by side. Track the remaining quantity differences as signed lots. A negative difference represents fewer shares held in the broader account. Match subsequent opposite changes against the oldest difference first. Label only the residual opening difference by its source. Classify incremental buys using the broader portfolio's prior close across allocations. Keep unverified identities separate. Mark remaining differences through the trough and reconcile cumulative gross contributions plus fee differences against the daily NAV gap to ₹0.01 at every close. Reversing the lot order left the smaller-sale contribution unchanged at both costs. Opening difference notional accumulates over time and can reuse capital.

Smaller sales were the largest loss component here. This accounting includes later changes driven by divergent holdings and available cash. It cannot prove a specific intended reduction was skipped or that preserving reductions would improve all periods. Test a matched variant preserving the original share reductions while raising buy targets only for positions already scheduled to increase. Keep all portfolio limits, check whole-account results across both halves and cost levels, and do not infer a trading rule from this single decline.
