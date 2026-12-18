# Reconstructing the next simulated opening

[Results](delivery_open_projection_v1.json) · [Projection](delivery_open_projection.py) · [Runner](delivery_open_projection_audit.py) · [Cash control](delivery_cash_carry_v1.md)

Use the same frozen synchronized checkout and invocation as the cash control, substituting the projection runner. The test begins with the first simulated evening's cash, book and pending instructions for each allocation and empty deferred and restricted ledgers. At each transition it takes the recorded closing plan, applies the historical event inputs, and reconstructs executions from the opening quotes and prior liquidity. No reference fill is passed to the projection. It reuses the engine's shared 0.5% participation budget, pricing and settlement functions. Cash and inventory are checked against each following close before taking the next recorded plan.

|Scenario|Transitions|Exact fill records|Days ending with deferred sales|Days ending with restricted shares|Terminal allocation-sale entries|
|---|---:|---:|---:|---:|---:|
|Standard|2960|13216|617|6|4|
|Extra 25 bps round trip|2960|13204|615|6|4|

Count pending sales separately by allocation. Multiple allocations can have a sale pending for one company. Never count an outstanding sale as cash. A missing opening, price over the purchase limit, or unavailable capacity can leave a buy unfilled. Unfilled buys expire.

The first comparison failed on serialization. The frozen reference groups trades by allocation after pricing. The corrected comparison applies that same stable grouping after the simulation and requires exact ordered equality including fees. A regression test changes one charge and requires rejection.

This establishes offline execution parity conditional on the historical plans and events. It does not authenticate broker holdings, prove that event information was available before each open, or authorize scheduled custody. Before integrating, bind the morning review to the sealed plan, opening evidence, deferred orders and restricted shares, reject gaps and ensure retries cannot settle a session twice.
