# Daily plans compared with next-session fills

[Aggregate results](delivery_fill_bridge_v1.json) · [Replay](delivery_fill_audit.py) · [Inventory checks](delivery_fill_bridge.py)

Run the replay with the main checkout as its argument from the frozen synchronized engine at 72e8b088. Put that checkout, its src and its research/rotation_challenger before the current research directory on the module path. The output is exclusive. The runner requires exact agreement with the previous portfolio view and frozen control.

Across 2,960 nonterminal closes per scenario, all 11,840 allocation inventories reconcile after fills, 51 unit adjustments and 12 transfers. Counts compare requested company-level share changes with next-session simulated execution.

|Action|Standard exact / planned|Extra 25 bps exact / planned|
|---|---:|---:|
|New company|1348 / 1379|1360 / 1392|
|Addition|5631 / 5712|5618 / 5699|
|Partial sale|4783 / 4820|4760 / 4796|
|Full exit|1333 / 2645|1345 / 2656|

Each scenario contains 109 additional unresolved company-days, including 108 with multiple symbols and one with opposing trades. Do not net these or assume interchangeable shares. Repeated exit requests can count on consecutive evenings. The 1,309 unfilled exit requests per scenario do not establish that many distinct failed exits. The denominator excludes days without a plan. These are historical simulations and provide no assurance of account readiness or actual execution.
