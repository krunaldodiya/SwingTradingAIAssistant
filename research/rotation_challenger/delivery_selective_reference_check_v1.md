# Independent Daily paper reference · 19 December 2026

[Read-only reference](delivery_selective_reference.py) · [Tests](test_delivery_selective_reference.py) · [Historical calculation](delivery_selective_reference_check.py) · [Aggregate counts](delivery_selective_reference_check_v1.json)

The historical check compares a rolling calculation using only the opening value and up to 252 closing values with the original batch classification on the same [2-notice histories](delivery_selective_order_audit_v1.md). All 5,922 classifications agreed. Standard costs gave 1,660 calm and 1,050 elevated dates. Under the extra 25 bp assumption there were 1,655 calm and 1,055 elevated dates. Each run had 251 warm-up dates. These counts cover the volatility condition alone. The selective increase also requires a sideways market and a target that can increase.

The separate prospective check read the existing simulated Daily account on 18 December. The first close supplied 1 return, so there was no volatility classification. An all-cash paper day can legitimately produce zero return. No historical balances were spliced into that account.

The reader uses the original settlement replay and exchange calendar, follows receipt links backwards, verifies sealed ranking and archive sources, and marks all 4 allocations using quotes matched by security identifier. Overlapping positions contribute the shares held in each allocation. It refuses a missing tradable close, an incomplete position identity or a cost mismatch. The rolling returns include at most 253 closing values because the preceding NAV supplies the denominator for the first of 252 returns. No new ranking or order is produced.

The prospective check covers only the initialized account. Nonempty holdings and history boundaries have synthetic tests. Long live collection, full corporate-action evidence, separate selective balances, and binding the signal to both scheduled reports are still open. This verifier is unscheduled. It does not establish walk-forward performance or authorize promotion.
