# Dated identity check for delayed exits

[Aggregate results](delivery_exit_identity_v1.json) · [Replay](delivery_exit_identity.py) · [Previous ticker audit](delivery_exit_quotes_v1.md)

Run delivery_exit_identity.py with the same frozen environment and main checkout argument as the ticker audit. The earlier receipt is reproduced in a private temporary directory and compared in full. The new classification uses the full security identifier in the execution context, a first admitted bar by the execution date and exactly one same-identifier exchange row for that day. A shared issuer prefix is insufficient. The aliases in the results map internal replay keys to historical exchange tickers. Three internal keys are identifiers, so these pairs do not imply four legal name changes.

Both cost settings produced the same diagnosis across 1,309 unfilled requests each.

|Request|Same key|Different key|Exchange evidence|
|---|---:|---:|---|
|Initial, missing replay bar|9|4|BE|
|Repeated, missing replay bar|787|377|BE|
|Repeated, volume constrained|89|43|EQ opening price matched|

All 1,177 missing-bar observations had a unique BE record with positive opening price and daily volume. The additional three standard and two stressed quantity differences matched EQ opens. The four key pairs span 351 distinct dates. There is no remaining unidentified observation in this sample.

[NSE's example of BE trading](https://nsearchives.nseindia.com/web/pressrelease/2026-09/PR_LIST_03092026_20260903190356.pdf) illustrates trade-for-trade treatment for a specific listing. It cannot establish eligibility or execution for the historical positions. Positive full-day volume cannot justify filling at the open. Do not use it as a same-day decision input.

Keep the original EQ-only benchmark. A separate exit-only replay must prove dated eligibility and ownership, prior available liquidity and settlement treatment, distinguish delayed cash from available cash, and retain the original entry universe and signal prices. No alternate fills, ranking changes or performance improvements are claimed.
