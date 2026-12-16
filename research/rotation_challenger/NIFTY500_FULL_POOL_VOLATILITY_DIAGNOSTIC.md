# Volatility scaling improved hit rate and failed the full-shortlist return test

The 60-session volatility score was available for **all 68,932 ranked observations** across the 593 reviews on the restored Nifty 500 calendar. It selected different names at 587 reviews. Among changed names with observable outcomes, the net hit rate improved by 3.71 points at 25 bps and 3.77 points at 50 bps. The **162 fully observable top-ten comparisons** earned about **0.03 percentage points less** at both costs. The predeclared full-shortlist return condition failed. No portfolio replay or paper change followed. [Complete 11,860-slot artifact](nifty500_full_pool_volatility_diagnostic_2026-12-16.json)

| 20-session comparison | 25 bps | 50 bps |
|---|---:|---:|
| Changed-pick mean lift, equal weight per review | +0.284 pp | +0.283 pp |
| Quarter-block interval for changed-pick lift | −0.920 to +1.554 pp | −0.918 to +1.550 pp |
| Changed-pick mean lift, equal weight per individual pair | −0.114 pp | −0.114 pp |
| Changed-pick mean lift, excluding partial 2026 | +0.250 pp | +0.249 pp |
| Changed-pick mean lift after clamping each pair to ±20 pp | +0.382 pp | +0.381 pp |
| Net hit rate on changed pairs, scaled / raw | 56.25% / 52.55% | 55.31% / 51.54% |
| Net hit rate on observed pairs including shared names, scaled / raw | 54.04% / 52.86% | 53.00% / 51.80% |
| Complete top-ten mean lift | −0.030 pp | −0.030 pp |
| Complete top-ten mean lift, excluding partial 2026 | −0.044 pp | −0.044 pp |
| Net hit rate on complete top-ten baskets, scaled / raw | 56.54% / 54.38% | 55.68% / 53.58% |

Equal weight per review lets each review contribute one average regardless of how many picks changed. Weighting every measured pick pair equally reverses the sign. Of 1,997 changed pairs, 406 (20.3%) had an unavailable outcome on at least one side. The missing pairs would have to **favor the scaled ranks by an average of +0.448 pp** at 25 bps or +0.446 pp at 50 bps merely to bring the individual-pair mean to zero. The study does not impute those outcomes. The complete top-ten analysis covers 27.3% of reviews and shares these outcome-availability limitations.

| Prior-known regime | 25 bps changed-pick lift | 50 bps changed-pick lift | Observed changed pairs |
|---|---:|---:|---:|
| Rally | −0.565 pp | −0.564 pp | 594 |
| Sideways | +1.205 pp | +1.202 pp | 580 |
| Bear | +0.334 pp | +0.333 pp | 417 |

The quarter-block intervals cross zero for every regime. The artifact has corresponding annual counts, full-basket outcomes, clamped effects and both costs. No regime filter was added.

## Matched design and evidence

Both arms use all original eligible candidates on the corrected 2,961-session, 1 January 2015–14 December 2026 grid. Both use the original industry ranking and concentration cap. The challenger divides the original slow score by population standard deviation of the 60 adjusted-close returns ending 20 sessions before the review. This shorter denominator stands independently of residual availability. It differs from the older Breadth volatility trial, which used volatility through the decision close in an earlier account and different ranking context. It also differs from the prior residual study’s mixed-coverage fallback. These prior inspected trials increase the multiple-testing burden. [Earlier Breadth buffer study](breadth_buffer_study.json) · [Residual screening result](NIFTY500_MARKET_RESIDUAL_DIAGNOSTIC.md)

Outcomes use the same 3% next-open limit, common 20th-session close and one round-trip cost per arm. Each retained shortlist slot has review date, regime, rank, percentile, expected entry date, observed outcome date when available, gross exit-to-entry ratio and explicit status. Both arms each contain 5,930 slots. The raw arm has 5,208 usable outcomes and the volatility arm has 5,159. The remaining statuses include 602/658 action or exit exclusions, 58/55 above-limit opens, 40/40 censored, 22/17 ineligible opens and 0/1 incomplete price paths. The native membership reconstruction and historical industry limitations still apply. These are retrospective signal outcomes, with no fitted probabilities and no simulated portfolio performance.

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-full-pool-volatility-diagnostic "$HOME/SwingTradingAIAssistantData"
```

The selected regression suite passed 563 tests. Focused checks confirmed the 20-session volatility cutoff, paired outcome accounting, missingness and clamping. The 16 December Rank-first evening watchlist and its cash inception remain sealed.

## Separate forecast calibration

The existing calibration estimator was run on each shortlist’s strictly matured 20-session outcomes. Its rank-slot-and-regime stratification had higher Brier loss than the earlier pooled frequency on both shortlists and at both costs, including the subset whose labels matured through 2025. The grouped Rank-first estimate at 25 bps lost 0.251015 versus 0.250584 for the pooled estimate and 0.25 for a constant 50%. No individual confidence estimates are published. [Reproducible calibration evidence](nifty500_shortlist_calibration_2026-12-16.json) · [Independent protocol and results](../../../Rank-first-calibration-2026-12-16.md)

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-shortlist-calibration
```
