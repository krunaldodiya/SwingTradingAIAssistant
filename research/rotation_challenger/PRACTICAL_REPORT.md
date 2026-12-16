# Nifty 200 practical comparisons and signal and exit study

The 2015 through 14 December 2026 adjusted-panel replay tested six predeclared changes under the same prior-close sizing and next-open execution assumptions at 25, 50 and 100 bps. It used the earlier matched V3, V4 and family account controls. Exactly 1.00 percentage point is meaningful for net CAGR, fee-inclusive instrument win rate and maximum drawdown. Smaller differences are ties in both directions. The 15% and 25% CAGR floors and 25% drawdown ceiling apply to the exact absolute values.

## Results at 25 bps

| Family and rule | Net CAGR | Win rate | Maximum drawdown |
|---|---:|---:|---:|
| Fast | 16.79% | 47.07% | −31.63% |
| Fast downside rank | 14.17% | 45.43% | −26.67% |
| Fast close below SMA50 exit | 13.90% | 32.59% | −24.93% |
| Breadth | 15.89% | 53.33% | −21.15% |
| Breadth downside rank | 15.70% | 52.61% | −25.32% |
| Breadth close below SMA50 exit | 11.17% | 27.76% | −17.12% |
| Defensive | 9.66% | 53.75% | −13.73% |
| Defensive downside rank | 9.30% | 52.62% | −13.14% |
| Defensive close below SMA50 exit | 5.64% | 27.86% | −9.16% |

Lower drawdown from the SMA50 exit came with materially worse win rates and CAGR in every family. Breadth downside rank tied its baseline on return and accuracy at 25 bps and exceeded the hard drawdown ceiling. Defensive downside rank fell below the fallback CAGR target and recorded a meaningful win-rate reduction at 25 bps.

The earlier 2% Breadth turnover buffer now ties Breadth on all three family metrics at 25 bps (16.00% CAGR, 53.66% win rate and −21.32% drawdown). Buffer and original Breadth both clear the 15% fallback floor at 25 bps. At 50 bps the buffer returned 15.06% with −22.71% drawdown and original Breadth returned 14.91% with −22.69%. At 100 bps both fall below 15% and exceed 25% drawdown. The buffer has no meaningful improvement over its own family at any tested cost. The latest trials do not demonstrate the primary target.

The [reclassification matrix](practical_review.json) retains exact values, pairwise deltas, absolute gates and costs for current studies and earlier entry and setup trials. Older volatility-ranking and reverse-ranking runs measured sleeve-level wins. Their instrument accuracy is inconclusive. [New trial results](signal_exit_results.json) include recovery, exposure, downside and regimes. The [monthly CSV](signal_exit_monthly.csv) preserves per-month returns, holdings and entries. Earlier accounts have aligned [monthly results](selective_monthly_all.csv).

## Execution and accounting audit

Rotation reservations use only current cash and the maximum purchase price. Prior-close exits and entries execute at the next available modeled auction only for the designated next session. Simulated control stops use opening gaps and conservatively choose the stop when the bar could have hit both levels. Portfolio and instrument ledgers independently reconcile at the end, while the new trial fill ledger reconciles liquidation NAV daily to within ₹0.01. The replay now rejects out-of-window fills and unknown sides and phases instead of silently omitting them. The entry regime helper now returns unknown when no earlier session exists.

The [action and fill sensitivity](action_fill_sensitivity.json) checked modeled opening fills across 66 account and cost rows with zero price mismatches. Removing marked price contributions on the five previously notice-matched dates while holding fills fixed moved CAGR by as much as 1.28 points (original Breadth at 25 bps). The scenario measures dependence on a small observed subset of event dates. It leaves costs and trade decisions fixed and omits missing entitlements. Same-day price equality does not verify actual liquidity, contemporaneous data availability, or intraday fills.

The adjusted prices, freeze-date survivor cohort, incomplete historical memberships and action entitlements block an investable conclusion. Liquidity, partial executions and market impact are incompletely represented. The single extra session execution stress and future walk-forward promotion evidence remain open. These experiments authorize no promotion.

Reproduce from the repository with the project environment by running `signal_exit_study.py` against the retained data root, then `practical_review.py` and `action_fill_sensitivity.py` in the same research directory. [Predeclared rules](practical_hypotheses.md) and [candidate fills](signal_exit_fills.csv).
