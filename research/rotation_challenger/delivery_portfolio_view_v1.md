# From allocation orders to company-level exposure

[Counts](delivery_portfolio_view_v1.json) · [Classifier](delivery_portfolio_view.py) · [Replay](delivery_portfolio_audit.py)

For the weak-market retention control, examine all four allocations together after each of 2,960 nonterminal closes. Include queued sale requests. Aggregate only within the dated issuer mapping. Do not combine conflicting directions or units under multiple symbols. Compare quantities before and after **assuming all requests fill**. A delayed request may recur. Counts are neither executions nor distinct issuers.

| Allocation request and portfolio interpretation | Standard | Additional 25 bps |
|---|---:|---:|
| Opening in allocation, new company |1,379|1,392|
| Opening in allocation, existing company |3,008|3,007|
| Opening in allocation, unresolved |18|18|
| Closing allocation position, complete company exit |6,247|6,257|
| Closing allocation position, partial company exit |2,918|2,915|
| Closing allocation position, unresolved |19|19|

The standard case reclassifies 68.3% of 4,405 allocation openings as additions. An addition alone does not indicate averaging down. That requires a verified acquisition basis and execution price. Several allocation sales can describe one company exit. Across the full book 109 company-evening observations at each cost level required reconciliation. Unchanged means no planned quantity change, not an explicit positive holding recommendation.

Use the synchronized checkout and path ordering in [the frozen replay procedure](delivery_peak_budget_v1.md) with delivery_portfolio_audit.py and the absolute original repository path as its only argument. The complete reference output matched before the aggregate was saved. The observer counts only the synchronized controls. Existing trading rules, natural schedules and brokerage state are unchanged. Next reconcile actual next-open fills with the planned state, separately accounting for delayed sales, transfers and corporate actions.
