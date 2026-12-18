# Retrospective portfolio and benchmark composition

17 December 2026 IST · Nifty 500 · January 2015 to March 2022 · 87 month-ends

The four volume-limited accounts reproduce their frozen daily balances and fills. This analysis reads positions after the close and never changes a decision. Monthly values average over dates, with cash and unmatched positions retained in the denominator.

| Account | Extra friction | Top ten index constituents in portfolio | Cash | Portfolio in index’s largest industry | Month-ends with no top ten holding |
|---|---:|---:|---:|---:|---:|
| Original daily | 0 bp | 2.13% | 31.16% | 6.76% | 59 |
| Retain strong stocks during declines | 0 bp | 2.21% | 30.74% | 7.07% | 60 |
| Original daily | 25 bp | 2.10% | 31.31% | 6.73% | 59 |
| Retain strong stocks during declines | 25 bp | 2.20% | 30.76% | 7.01% | 61 |

The index held 39.00% in its own ten largest constituents on average and 27.44% in the largest reported industry. For the standard retention account, those same ten names represented 3.24% of invested equity on average, excluding cash. The gap cannot be explained by cash alone. Across 85 month-ends every holding matched the dated constituents. For the other two, unmatched value remains separate, reaching 3.42% of retention NAV. Missing earlier publication times prevent using this information as a historical ranking signal. No month beyond March 2022 is inferred.

Use the [historical weight audit](https://github.com/krunaldodiya/SwingTradingAIAssistant/blob/5965e4bf/research/rotation_challenger/NIFTY500_HISTORICAL_WEIGHTS.md) at the linked version as the original checkout. Run [the exposure script](delivery_industry_exposure.py) from the capacity checkout with its source tree first and the original rotation research directory last on the Python import path. Supply the original repository via the original-repo argument. The runner checks the binding and original account receipts, restores holdings from fills with split and custody handling, marks them to verified prices and reconciles each daily account. [Aggregate observations](delivery_industry_exposure_v1.json) contain benchmark and portfolio percentages by contemporaneous industry. The number of reported industries changed abruptly in July 2017. Their labels are not equivalent across years. The snapshots establish exposure differences only. Measuring performance requires forward returns and trading within each month.
