# Exchange records behind delayed full exits

[Counts and digests](delivery_exit_quotes_v1.json) · [Replay](delivery_exit_quote_audit.py) · [Evidence labels](delivery_exit_quotes.py) · [Exit runs](delivery_exit_runs_v1.md)

Run delivery_exit_quote_audit.py with the same frozen checkout, arguments and import order as the exit run audit. The runner uses the dedicated data root and refuses to overwrite the result. It requires agreement with the plan, fill, consecutive request and synchronized account controls. The receipt digest binds failed dates, symbols, archive hashes and classification in order.

At both cost levels, nine of thirteen initial unfilled requests matched a unique BE row with positive volume and opening price and a close matching the verified valuation mark. Four had no corresponding symbol in the parsed archive. The remaining 1,296 unfilled retries split as follows.

|Replay observation|Exchange observation|Retries|
|---|---|---:|
|Missing opening quote|BE with matching valuation|787|
|Missing opening quote|No symbol match|377|
|Volume constraint|No symbol match|43|
|Volume constraint|EQ with no confirmed mark match|89|

The additional three standard and two stressed quantity discrepancies coincided with constrained EQ sales. A clip takes precedence over the missing-open label. The 43 clipped requests with no ticker match warrant a dated identifier and alias check. The classifier uses symbol matching, so absence cannot establish a trading suspension. A matching BE price does not prove eligibility, available opening depth, or an executable sale. No alternate price entered a signal or fill.

Before testing any exit-only change, verify dated identity, series, deliverable share balance, settlement restrictions and a conservative liquidity bound. Keep the EQ-only control unchanged. No account recommendation or performance change follows from these counts.
