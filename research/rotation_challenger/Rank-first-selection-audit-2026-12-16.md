# Rank-first stock selection audit · 16 December 2026

[Original results](nifty500_market_residual_diagnostic_2026-12-16.json) · [Research plan](Quant-Equity-Research-Guide.md)

Across 593 reviews from January 2015 through partial December 2026, 62,318 of 68,932 ranked observations had the required history (90.41%). Only 5,200 of 5,930 original top-ten slots had that coverage (87.69%). Missing histories can change comparisons.

The market-adjusted ranking failed the return screen. The apparent strength of volatility scaling depends on how names without a full regression history are treated. Neither result establishes a portfolio improvement.

## Changes relative to the original ranking

Each comparison averages the differences between changed picks within each review, then gives each scored review equal weight. A win means the forward 20-session return after modeled costs was positive. All differences below are percentage points. This is a selection diagnostic. It does not measure executed position wins, annual growth or portfolio drawdown.

| Pool | Ranking | Cost | Scored pairs / total | Return difference | Win-rate difference | Return through 2025 | Return on fully observed changed baskets |
|---|---|---:|---:|---:|---:|---:|---:|
| Raw fallback | Market-adjusted | 0.25% | 2600 / 3272 | -0.418 | +0.96 | -0.421 | +0.229 |
| Raw fallback | Market-adjusted | 0.50% | 2600 / 3272 | -0.417 | +1.54 | -0.420 | +0.228 |
| Raw fallback | Volatility-scaled | 0.25% | 1447 / 1832 | +0.985 | +4.99 | +0.875 | +0.437 |
| Raw fallback | Volatility-scaled | 0.50% | 1447 / 1832 | +0.982 | +5.35 | +0.873 | +0.436 |
| Common history | Market-adjusted | 0.25% | 2766 / 3506 | -0.687 | -0.11 | -0.709 | -0.496 |
| Common history | Market-adjusted | 0.50% | 2766 / 3506 | -0.685 | +0.38 | -0.707 | -0.494 |
| Common history | Volatility-scaled | 0.25% | 1539 / 1960 | +0.007 | +2.15 | -0.038 | -0.512 |
| Common history | Volatility-scaled | 0.50% | 1539 / 1960 | +0.007 | +2.07 | -0.038 | -0.511 |

Common history restricts the comparison to stocks with enough observations for market adjustment. Raw fallback lets stocks with incomplete histories retain their original percentile. The last column excludes entire reviews if any changed pair lacks an outcome. It still excludes unchanged names. Both sides use the same hypothetical buy and sale costs, so doubling proportional fees changes relative return only slightly. Real turnover may differ.

All eight quarter-block intervals for the overall mean include zero. Treat the observed differences as exploratory. No trading rules changed.
