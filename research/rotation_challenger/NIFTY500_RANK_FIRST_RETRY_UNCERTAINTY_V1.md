# Rank-first retry uncertainty

17 December 2026 IST · isolated retrospective Nifty 500 research. The three account policies are native Rank-first, unrestricted original-limit retry, and retry restricted to unheld issuers. Each policy uses ₹10 lakh and is replayed at 25 and 50 bps round trip. The full corrected grid spans 1 January 2015 to 14 December 2026. [Frozen six-account receipt](nifty500_rank_first_new_issuer_retry_2026-12-17.json)

## Method

Require exact alignment with the frozen study for daily NAV and fill digests and account metrics before sampling. Check any ancillary opportunity-log differences separately against the old ledger where detailed rows are retained. The daily equity export carries each exact close NAV and its prior-close regime. The starting cash is recorded separately in the JSON. The exact trading dates are checked against the retained official Nifty 500 price index and its special-session file. Rally denotes a prior-close cohort median 20-session return above +2%, bear below −2%, and sideways covers the interval between those thresholds. An episode is a contiguous run of the same label.

For each of 20 and 60 sessions, seed Python's random generator with 500 and draw 2,000 paths. Sample starts uniformly with replacement from all complete overlapping blocks, concatenate the blocks, and trim the final block to 2,961 returns. All six accounts use the same sequence of dates within each draw. Compound the close-to-close NAV ratios from original starting cash, using the same inclusive calendar span and CAGR formula as the frozen replay. Compute peak-to-trough drawdown starting at that cash value. Use linearly interpolated 2.5th and 97.5th percentiles. Pair each retry with native at the same cost within each draw before taking percentiles. Drawdown is reported as a positive loss magnitude, so a positive paired drawdown difference is worse.

These intervals describe how results vary when previously inspected return blocks are rearranged. The blocks overlap and short blocks can omit sustained trends and drawdowns. Resampling retains returns and costs from the original simulated trades. The sampled dates rearrange those daily account changes, so order sequencing, signal responses, and cash constraints remain properties of the original replay. Results inherit its historical membership, action and execution limitations. Independent performance and live drawdown risk require separate validation.

## Results

Every paired 2.5th–97.5th percentile interval spans zero at both costs and both block lengths, for annualized growth and for drawdown. The unrestricted retry has a higher upper bound for growth and a greater possible drawdown increase than the new-issuer-only retry within these resampled paths. The observed favorable growth differences are sensitive to the ordering and composition of historical return blocks.

All six daily NAV and fill hashes matched the original issuer study. The 50 bps unrestricted opportunity log differed on six of 1,752 rows, all in the diagnostic funding-room estimate and by at most ₹2.9103830456733704e-11. Opportunity identities and order, reserved quantities, fills, portfolio metrics and all six NAV curves agree. An independent calculation from the CSV matched every sampled interval and draw-start digest. All 214 focused tests passed for the uncertainty changes.

| Cost | Account | Observed CAGR | Observed drawdown | 2015–2025 annualized growth | 20-session CAGR interval | 20-session DD interval | 60-session CAGR interval | 60-session DD interval |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | Native | 14.15% | 24.54% | 13.52% | 3.74 to 24.71 | 18.66 to 50.26 | 3.06 to 24.45 | 19.02 to 48.26 |
| 25 bps | Unrestricted retry | 15.99% | 25.76% | 15.50% | 4.53 to 28.13 | 20.13 to 52.88 | 4.08 to 27.83 | 20.83 to 50.75 |
| 25 bps | New issuer only | 14.90% | 24.69% | 14.36% | 4.18 to 25.98 | 18.88 to 50.68 | 3.65 to 25.65 | 19.33 to 48.60 |
| 50 bps | Native | 13.12% | 25.22% | 12.49% | 2.79 to 23.58 | 18.86 to 52.06 | 2.12 to 23.32 | 19.52 to 49.58 |
| 50 bps | Unrestricted retry | 14.91% | 26.99% | 14.43% | 3.56 to 26.87 | 20.64 to 53.87 | 3.12 to 26.62 | 21.33 to 51.91 |
| 50 bps | New issuer only | 13.85% | 25.78% | 13.28% | 3.17 to 24.66 | 19.36 to 51.93 | 2.57 to 24.58 | 19.82 to 49.65 |

The account interval columns are percentages. The paired comparisons below are percentage points, with positive drawdown differences meaning a larger loss.

| Block | Cost | Retry | Paired CAGR difference | Paired drawdown difference |
|---:|---:|---|---:|---:|
| 20 sessions | 25 bps | Unrestricted retry | -0.22 to 4.26 | -1.51 to 6.06 |
| 20 sessions | 25 bps | New issuer only | -0.22 to 1.84 | -1.90 to 2.19 |
| 20 sessions | 50 bps | Unrestricted retry | -0.27 to 4.23 | -1.64 to 6.41 |
| 20 sessions | 50 bps | New issuer only | -0.20 to 1.83 | -1.83 to 2.55 |
| 60 sessions | 25 bps | Unrestricted retry | -0.14 to 4.06 | -1.67 to 5.03 |
| 60 sessions | 25 bps | New issuer only | -0.19 to 1.84 | -1.77 to 2.25 |
| 60 sessions | 50 bps | Unrestricted retry | -0.17 to 4.01 | -1.73 to 5.57 |
| 60 sessions | 50 bps | New issuer only | -0.20 to 1.78 | -1.43 to 2.30 |

## Coverage

The export contains 2,961 unique exchange dates with zero missing official sessions and no unknown regime labels. It covers 11 complete calendar years (2015–2025), then 235 sessions in partial 2026. The annualization denominator for full and sampled results is 4,366 calendar days. The JSON retains observed returns and session counts for each year. The starting value is ₹10 lakh per account. For hash checks, prepend it as a float to the daily close column.

| Prior-close regime | Exchange sessions | Contiguous episodes |
|---|---:|---:|
| Rally | 1,193 | 117 |
| Sideways | 945 | 218 |
| Bear | 823 | 102 |

[Daily equity CSV](nifty500_rank_first_retry_daily_nav_2026-12-17_v1.csv) · [Full precision intervals, annual returns and checksum evidence](nifty500_rank_first_retry_uncertainty_2026-12-17_v1.json)

CSV SHA-256 `ea10bf11f0f4bfbd6bc06d6dda68f4c1ded47ecca501ccc765707264cedd1298`. JSON SHA-256 `3ca3fcdb3607f1fa1b95b9b9e86015260b1ce284f9f9b55328daf7ced6c9f6f2`.

## Reproduction

```sh
PYTHONHASHSEED=0 PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-rank-first-retry-uncertainty "$HOME/SwingTradingAIAssistantData"
```

The retained calendar verification uses the [ordinary official price responses](official_nifty500_price.json) and [2024 special-session response](official_nifty500_special_session.json). The prior exact runner and engine remain available from Git revision `0d577c8b7b5fe0b0a1dda63db7baf07cabc0bb0e`.
