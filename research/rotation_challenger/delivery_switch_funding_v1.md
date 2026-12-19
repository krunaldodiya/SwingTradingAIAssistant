# Funding when a holding leaves the basket

[Diagnostic](delivery_switch_funding.py) · [Tests](test_delivery_switch_funding.py) · [Earlier post-sale recheck](delivery_sale_retry_v1.md)

For each executed sale at the next open, match the simulator's reason, security, quantity, price and allocation. Count executed lots. One company can appear in multiple allocations. Group only basket removals planned in the preceding review of that allocation, still ranked in the top 20 at that close, with no recorded action veto or decrease in the sum of selected weights versus that allocation's last review. Separate other removals, off-cycle attempts, mandatory exits and trims. The filter identifies cases to investigate. It cannot establish that a sale was avoidable or that keeping the holding was profitable.

Classify the preceding evening's requested purchases of names absent from that allocation into none requested, none funded, partly funded or fully funded. An addition within the same allocation is never a replacement. Count next-open purchase fills separately. A funded order may fail to execute. Several holdings can leave together, so the association is by allocation and evening without a fabricated 1-to-1 pairing.

Only reference accounts are measured. Reproduce with the synchronized checkout's research modules first on the import path and the primary checkout as the original repository. Require the entire synchronized comparison to match its frozen receipt including both cost settings. The published output is aggregate only. This does not change sales or buy eligibility.

## Matched results · 19 December 2026

[Counts](delivery_switch_funding_v1.json). At standard cost, 1,700 of 6,194 executed sale records met the study filter. On 26 of 977 dates (2.66%), the reviewed allocation sold at least 1 qualifying holding without funding any incoming name. Only 7 of those 26 dates had no purchase at all. On other dates additions to existing holdings could consume the cash.

| Funding for new names | Standard dates | Standard sales | Stressed dates | Stressed sales |
|---|---:|---:|---:|---:|
| No request | 0 | 0 | 1 | 1 |
| No funding | 26 | 45 | 25 | 38 |
| Partial | 836 | 1,459 | 839 | 1,469 |
| Full | 115 | 196 | 117 | 197 |

On 37 standard and 36 stressed dates no new name filled. Funding constraints and failed fills are different causes. Partial funding means at least 1 incoming share was reserved and at least 1 requested share was not. It can represent a small shortfall. These counts do not establish that blocking replacements would increase returns. Do not delay mandatory exits. Measure the value of the shortfall against the size of the discretionary removal before testing any retention rule.
