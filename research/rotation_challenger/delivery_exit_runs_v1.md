# Full exits across consecutive reviews

[Aggregate evidence](delivery_exit_runs_v1.json) · [Runner](delivery_exit_audit.py) · [Grouping](delivery_exit_runs.py) · [Plan and fill reconciliation](delivery_fill_bridge_v1.md)

Using the same frozen synchronized checkout and import order as the fill audit, run delivery_exit_audit.py with the main checkout as its only argument. It verifies the original accounts, portfolio plans and fill counts before accepting the results. Use an isolated destination without a preexisting output. Both cost levels use the same 2,960 nonterminal evening reviews of the weak-market retention control.

A run begins with a company-level full exit and continues only across consecutive full-exit plans for that issuer. A complete fill ends the run. A gap interrupts it. Neither a sleeve reduction nor an ambiguous multi-symbol plan counts as a full exit.

|Result|Standard|Extra 25 bps|
|---|---:|---:|
|Runs|1,334|1,346|
|Exact on first attempt|1,321|1,333|
|First attempt without fill|13|13|
|Exact after retry|12|12|
|Interrupted|0|0|
|Still open at end|1|1|
|Longest run in requests|192|192|

At each cost level, 1,296 of 1,309 unfilled requests were retries. All 13 initial misses and 1,164 retries lacked an opening quote in the replay input. The remaining 132 unfilled retries coincided with a volume constraint. Three standard and two stressed retries filled a different quantity under that constraint. Volume evidence takes precedence in these counts. Missing replay prices do not establish suspension or lack of exchange trading.

The standard first-attempt exact rate was 99.03%. The earlier 50.4% counted every retry in its denominator. A rare delayed sale can still tie up capital for months. Report first request, remaining shares and age separately from new decisions. Retain exposure until reconciled and never release expected proceeds early. Investigate dated exchange history and identity continuity before changing eligibility. No signals, account holdings or estimated performance changed.
