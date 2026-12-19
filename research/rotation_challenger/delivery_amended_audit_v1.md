# Corrected Selective Sizing paper comparison · 19 December 2026

The [3-notice replay](delivery_april_replay_v1.md) and isolated evening and morning previews agreed on 2,960 dated plans at each cost level. The final close qualified at both costs and had no subsequent session to plan. The higher cost changes the Daily account history used for volatility.

| Check | Standard | Extra 25 bp |
|---|---:|---:|
| Reference sessions | 2,961 | 2,961 |
| Eligible reviews with a following session | 325 | 324 |
| Resized plans | 105 | 104 |
| Reviews with valuation-only holdings | 521 | 521 |
| Planned buys | 7,153 | 7,134 |
| Planned sales | 6,153 | 6,141 |
| Reviews testing simultaneous buy and sale vetoes | 2,251 | 2,233 |

[Capture receipt](delivery_amended_cases_v1.json) · [Audit totals](delivery_amended_audit_v1.json) · [Boundary tests](test_delivery_amended_audit.py)

Run [delivery_amended_cases](delivery_amended_cases.py) in the isolated capacity engine with the original research repository, then [delivery_amended_audit](delivery_amended_audit.py) in that repository with the private histories available. Both outputs require fresh destinations. The audit checks each scheduled allocation and recomputes volatility using the [paper reference](delivery_selective_reference.py) through that close before applying the [original plan checks](delivery_selective_order_audit_v1.md). The April correction replaces the earlier sample for this comparison.

Clearance was hypothetical. Vetoes sample the first buy and sale where present. These are allocation plans before fills. Sale order, company-wide exits and exhaustive veto combinations remain outside scope. Scheduled use still requires a verified Daily reference history, calendar and corporate-action evidence. Membership coverage and the 25% drawdown limit remain open. No change to scheduled sizing or brokerage activity.
