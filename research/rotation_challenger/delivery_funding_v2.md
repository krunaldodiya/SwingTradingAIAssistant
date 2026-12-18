# Can cash in other allocations cover daily shortfalls?

18 December 2026 · Rank-First Daily · Nifty 500 · January 2015 through 14 December 2026

[Cash controls](delivery_cash_sources_v1.md) · [Aggregate receipts](delivery_funding_v2.json) · [Diagnostic](delivery_funding.py)

The four allocations have separate cash budgets. A shortfall means the evening planner reserved fewer shares than requested, including partial reservations. It does not prove a profitable opportunity was missed. Exclude the final evening without a following open. All six reference runs and the four cash audits reproduced exactly.

| Profile | Extra round-trip cost | Reviews with a shortfall | Including new issuer | Entire gap covered in isolation | Share of gross rupee deficit covered |
|---|---:|---:|---:|---:|---:|
| Original | Standard | 1,577 | 956 | 1,232 | 81.11% |
| Weak-market retention | Standard | 1,548 | 934 | 1,220 | 82.19% |
| Original | +25 bp | 1,585 | 947 | 1,244 | 81.51% |
| Weak-market retention | +25 bp | 1,546 | 934 | 1,210 | 81.66% |

For retention at standard fees, 1,343 of 2,196 new-company requests were short, including 815 with zero reserved and 528 partially funded. A hypothetical reservation at closing prices instead of the 3% higher limit reduced the short count to 1,301. Orders for companies held in other allocations accounted for 1,629 short requests and same-allocation additions for 732. Requests can repeat on successive evenings. Issuer matching uses dated ISIN prefixes and the closing holdings after corporate actions.

Count spare cash only beyond the larger reserve implied by the donor’s last review and the current reviewed allocation’s target fraction, applied to the donor’s current marked value. Unreviewed allocations contribute nothing. Compare against full ranked requests at their original limits including broker fees, after subtracting the reviewed allocation’s closing cash. No next-open proceeds enter this diagnostic. The 1,340-day gross comparison in the receipt ignores protected cash, fees and limit uplift. Use 1,220 for the stricter test.

**Interpretation.** Spare cash resets to the observed portfolio each evening. The same money may appear repeatedly. This test does not enforce post-transfer portfolio risk, prove actual fills, or estimate incremental returns. Changing a donor’s cash would change future targets. No transfer is enabled.

**Next experiment.** Compare attainable 20-session after-cost outcomes for underfunded new issuers against funded new issuers on matched dates. Separate issuer repeats, price gaps, unavailable trading volume and next-day sale proceeds. Only consider a synchronized funding replay if selection evidence warrants it. Keep the original 3% limit and 25% drawdown ceiling.
