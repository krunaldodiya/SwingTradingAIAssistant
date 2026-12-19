# Selective sizing evening and morning comparison

19 December 2026 · [Captured plan inventory](delivery_selective_cases_v1.json) · [Aggregate checks](delivery_selective_order_audit_v1.json) · [2-notice accounts](delivery_notice_trial_v1.md)

The isolated preview matched the historical planner on 5,920 allocation reviews with **hypothetical corporate-action clearance**. The 2 cost scenarios cover the same 2,960 dates. These are planned orders before fills. They do not demonstrate profitability, prospective operation or actual clearance.

| Verification | Standard | Extra 25 bp |
|---|---:|---:|
| Reference sessions | 2,961 | 2,961 |
| Eligible closes including terminal | 326 | 326 |
| Eligible with following session | 325 | 325 |
| Plans resized | 105 | 105 |
| Reviews with holdings | 2,956 | 2,956 |
| Reviews including valuation-only shares | 521 | 521 |
| Planned purchases | 7,148 | 7,136 |
| Planned sales | 6,152 | 6,139 |
| Reviews with a simulated purchase veto | 2,589 | 2,578 |
| Reviews with a simulated sale veto | 2,334 | 2,333 |
| Reviews testing both vetoes together | 2,251 | 2,236 |

The last close, 14 December 2026, qualified at both cost levels but has no next opening in the replay. The simulator processes allocations separately. The [capture](delivery_selective_cases.py) sorts whole plans by decision date and checks each following session, preserving purchase order. It matches the original balance and fill digests, annual accounts and metrics. The reference series contains Daily NAV and regime only. Its unused cash and fee fields are placeholders. The starting ₹10 lakh is represented as a floating-point amount to match the sum of the 4 opening allocations. Every following NAV is compared without rounding.

The [audit](delivery_selective_order_audit.py) reconstructs the rolling Daily signal through each close. It verifies target order and weights, purchase quantities, price limits, reserved amounts, sales by stock and quantity, and the allocation action labels and share changes. Where available it withholds clearance for the first buy, the first sale and both together. These sample vetoes do not exhaust combinations. Sale sequencing and whole-company exits across allocations are outside this check. [Regression tests](test_delivery_selective_order_audit.py)

For reproduction, use the isolated capacity engine with the research checkout as the original repository for delivery_selective_cases, then run delivery_selective_order_audit from the research checkout against the resulting private histories. Preserve existing receipts. The committed receipts contain aggregate counts and digests only.

The [April 2021 eligibility gap](delivery_april_notice_v1.md) still affects these inputs. Both cost scenarios planned a Tata Steel BSL purchase on 2 June 2021. Validate the separate amendment before interpreting the affected trades. Scheduled use still requires a trustworthy independent Daily ledger, verified calendar and corporate-action evidence. The 25% drawdown ceiling and historical membership limitations remain open. No scheduled or broker changes.
