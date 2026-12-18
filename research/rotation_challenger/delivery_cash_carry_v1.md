# Next-review cash and holdings

[Reconciliation](delivery_cash_carry_v1.json) · [Settlement](delivery_cash_carry.py) · [Replay](delivery_cash_carry_audit.py) · [Inventory control](delivery_fill_bridge_v1.md)

Run the audit with the same frozen synchronized checkout, paths and arguments as the inventory control. The additional check freezes each allocation’s prior closing cash and reconstructs the next closing cash and inventory from supplied simulated fills, share adjustments and transfers. It uses the delivery executor and the shared 0.5% participation budget. The runner verifies the earlier plan and inventory tallies and the synchronized reference.

|Scenario|Allocation checks|Sessions with fills|Sessions without fills|Fills|
|---|---:|---:|---:|---:|
|Standard|11,840|2,640|320|13,216|
|Extra 25 bps round trip|11,840|2,636|324|13,204|

All four books matched at each of 2,960 transitions per scenario. Cash tolerance is one millionth of a rupee. The offline calculation rechecks the supplied execution price against the opening quote, the reservation for purchases, shared capacity, modeled charges and share movements. Purchases cannot rely on same-opening sales. Days with fills include sales and additions, so these counts cannot measure fresh stock selections.

This is conditional on the historical fill stream. It does not independently establish authority for a sale, prove that an omitted fill should have occurred, or reconstruct the outstanding order queue. The same simulator components are reused. Before paper integration require a verified preceding plan and veto record, explicit deferred-sale and restricted-unit evidence, and dated execution inputs. No real or paper account was created or advanced.
