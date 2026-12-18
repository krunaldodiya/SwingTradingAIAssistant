# Why the four-allocation correlation experiment held cash

[Missing-only control](delivery_missing_control_v1.json) · [Coverage audit](delivery_missing_marks_v1.json) · [Original experiment](delivery_account_correlation_v1.md)

**Decision.** Reject the combined rule as tested. Requiring complete risk histories on every holding accounted for most of the growth difference. The incremental correlation screen changed annual growth by less than one point at both cost levels. Neither trial met the 25% portfolio drawdown ceiling.

| Carried portfolio, January 2015 to 14 December 2026 | Net CAGR | Win rate | Max decline |
|---|---:|---:|---:|
| Industry retention | 15.13% | 45.45% | 27.35% |
| Complete histories required | 12.46% | 46.33% | 27.21% |
| Plus correlation veto | 12.35% | 46.10% | 27.24% |
| Industry retention, stressed | 12.49% | 43.97% | 29.22% |
| Complete histories required, stressed | 10.45% | 43.90% | 28.52% |
| Plus correlation veto, stressed | 10.58% | 43.72% | 28.63% |

Stress adds 25 basis points per round trip. Each account carries its own later cash and positions. Differences include all subsequent decisions. They do not measure the profit of a particular missed purchase.

## What was missing

At standard costs the combined rule blocked all proposed buys on 535 of 2,609 evenings with funded requests because another issuer already held lacked usable risk data. Those 3,736 requests all had usable candidate data. The correlation threshold separately excluded 57 proposals. The missing-only control blocked 3,728 requests on 535 evenings. At stressed costs the combined and missing-only accounts lost 3,729 and 3,721 requests on 534 evenings respectively. These counts apply only to this experimental rule.

The standard combined account had 632 affected holding-days without a current EQ bar and 85 with an incomplete lookback despite a current bar. More than one holding can block the same evening. Across 515 evenings (3,639 requests), all missing dates in every affected 61-close window matched separately verified positive valuation marks and no recorded conversion intersected those windows. For 20 evenings (97 requests), at least one gap remained unverified. Under stress 514 evenings (3,630 requests) had coverage and 20 (99 requests) did not.

This is retrospective price availability. Valuation evidence is insufficient for tradability, decision-time receipt or a continuous return series. No marks entered the risk series or order logic. No missing prices were filled. Before considering a separate risk series, verify the decision-time evidence and authorization for that use. Keep the EQ-only ranking and execution paths isolated. Trace remaining gaps using the dated exchange archive, counting unique missing sessions rather than repeated overlapping windows.

## Checks

Run [the control](delivery_missing_control.py) then [the coverage audit](delivery_missing_marks.py) using the synchronized checkout and original repository argument described by the [overlap study](delivery_overlap_trim_v1.md). The original combined accounts reproduced at both cost levels, including all saved metrics, fills and balance hashes and blocked counts. The second replay reproduced the whole control receipt. Each proposed buy is counted once even with multiple missing peers. Grouped yearly counts use the decision date. No portfolio settings or scanner defaults changed.
