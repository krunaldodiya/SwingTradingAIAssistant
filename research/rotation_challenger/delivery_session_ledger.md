# Isolated simulation settlement

[Transition](delivery_session_ledger.py) · [Friday to Monday fixture](test_delivery_session_ledger.py) · [Execution replay](delivery_open_projection_v1.md)

The transition requires a private simulation directory outside scheduled paper custody. It takes an immutable previous account and a separately sealed plan containing all four books’ orders, event constraints, prior liquidity and instrument identities. It checks session adjacency from the calendar available by plan time, requires same-day evidence, rejects retention at or after the open, and compares the calendar again after close. The archived opening quotes are observations used for retrospective settlement only.

Each output binds the preceding receipt, plan receipt and market evidence. It records modeled trades, cash, remaining shares, deferred sales and restrictions. The existing immutable publisher creates at most one result at that session path. An identical retry returns the first record unchanged. A changed archive conflicts even if it would produce the same trades.

The test supplies a synthetic plan and quote archive. It exercises an actual persisted simulation receipt in an isolated temporary directory, including a repeated call, conflicting digest, missed cutoff and skipped session. The routine requires trusted upstream records. A checksum alone cannot establish the planner’s authority, completeness of event coverage or the validity of the initial book. No scheduled job calls it. Connect a verified simulated plan producer before enabling any prospective settlement. Broker records remain separate.
