# What caused the 20 unresolved risk windows?

[Gap trace](delivery_window_gaps_v1.json) · [Archive checks](delivery_predecessor_check_v1.json) · [Risk replay](delivery_predecessor_risk_v1.json) · [Original coverage](delivery_missing_control_v1.md)

The historical correlation screen expected 61 consecutive closes under the current security identifier. Dixon and Laurus Labs each changed identifiers one trading session after a five-for-one split. Across the four archived runs, each account had the same count of 120 distinct predecessor security-dates repeated 1,110 times across 20 affected evenings. These were identity gaps in the feature series. The original EQ closes existed.

| Name | First predecessor date | Split under old identifier | First successor | Split-day change after adjustment | Successor-day change |
|---|---|---|---|---:|---:|
| Laurus Labs | 8 July 2020 | 29 September 2020 | 30 September 2020 | −1.02% | −0.71% |
| Dixon | 22 December 2020 | 18 March 2021 | 19 March 2021 | +5.61% | +0.64% |

All 120 predecessor and two transition records passed the dedicated archive provider's identity, positive volume, unique row and digest checks. The calendar includes the separately restored 13 July 2020 session. The risk experiment requires the recorded share transfer and exact factor and checks the three transition prices. It reads raw EQ prices from the old series before transfer and the new series from transfer onward. To express prices in consistent units it multiplies prices from the split date onward by five exactly once within each crossing window. No successor history is supplied before transfer. This is a retrospective check. Historical receipt times and prospective readiness remain separate gates.

## Full daily comparison

| Screen | Annual growth | Maximum decline | Win rate | Proposals blocked for insufficient evidence |
|---|---:|---:|---:|---:|
| Original correlation | 12.35% | 27.24% | 46.10% | 3,736 |
| Linked histories | 12.63% | 27.02% | 46.25% | 3,617 |
| Original stressed | 10.58% | 28.63% | 43.72% | 3,729 |
| Linked stressed | 10.70% | 28.60% | 43.86% | 3,654 |

Both linked accounts used 19 linked holding histories across 2,961 decision dates. New purchases affect later positions, so the difference in blocked proposals cannot be read as extra trades or the difference between 19 and 20 as a missed date. All other unknowns still block incremental exposure. The test uses no valuation-only bars. Original account controls, combined gate and both cost levels reproduced. No change to ranking, execution, cash or live scanner rules. The improvement remains below one point and neither account meets the drawdown ceiling.

Run [gap tracing](delivery_window_gaps.py) and [risk comparison](delivery_predecessor_risk.py) with the synchronized checkout first on the module path as in the original correlation study. Between those runs, execute [archive verification](delivery_predecessor_check.py) from the primary research checkout using its dedicated data root. Preserve the receipts before reproducing in a clean output location. Tracing prints per-security diagnostics locally. Only aggregate counts and public exchange checks are retained.

Keep the combined rule rejected. The next priority is portfolio risk outside this experimental screen. Evaluate synchronized portfolio exposure and common gap losses against the PRD before another sizing change.
