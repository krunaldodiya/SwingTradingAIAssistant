# Selective sizing in an isolated evening and morning review

[Offline preview](delivery_selective_preview.py) · [History audit](delivery_selective_signal_audit.py) · [Counts](delivery_selective_signal_audit_v1.json) · [Tests](test_delivery_selective_preview.py)

The isolated preview checks an externally verified Daily control window through the evening session. Its opening value is the prior close before that window, or initial capital during warm-up. The reference account has its own holdings and returns. Substituting the selective portfolio’s own returns would change the rule.

| Frozen reference | Decisions | Warm-up | Calm | Elevated | Elevated and sideways |
|---|---:|---:|---:|---:|---:|
| Standard costs | 2,961 | 251 | 1,666 | 1,044 | 325 |
| Extra 25 bp | 2,961 | 251 | 1,652 | 1,058 | 331 |

All 5,922 eligibility decisions reproduced the [original research signal](delivery_sideways_exposure_v1.md). For each session, the audit supplies only the available calendar prefix, up to 252 returns and the value preceding them. It checks the rolling calculation against the batch implementation using the same underlying statistical function. No purchase counts or investment returns follow from these counts. A qualifying decision can leave the target unchanged when it already has full exposure.

The evening review uses the original Daily selection, action states and cash reservation logic. When 20-session volatility exceeds 252-session volatility and the median return is within ±2%, it applies the existing selective sizing function. The next projection rebuilds the decision and compares the input history and plan before applying overnight vetoes. Synthetic tests cover a prior sale blocked overnight, changed quantities and reference history, cost mismatch, the warm-up boundary and missing sessions. They use hypothetical clearance.

**Open validation.** The [2-notice historical replay](delivery_notice_trial_v1.md) used revised histories with 326 eligible decisions at each cost level. Its aggregate balances cannot substitute for daily source records. Reconstruct and independently validate the corrected reference histories, compare both purchases and sales to the historical planner, and bind the prospective reference to a verified ledger and exchange calendar before considering scheduled use. The adapter accepts trusted inputs in isolation and has no persistence, scheduler or broker connection.
