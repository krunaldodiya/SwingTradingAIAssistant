# Rank-first retry uncertainty

17 December 2026 IST · isolated retrospective Nifty 500 research. The three account policies are native Rank-first, unrestricted original-limit retry, and retry restricted to unheld issuers. Each policy uses ₹10 lakh and is replayed at 25 and 50 bps round trip. The full corrected grid spans 1 January 2015 to 14 December 2026. [Frozen six-account receipt](nifty500_rank_first_new_issuer_retry_2026-12-17.json)

## Method

Require exact alignment with the frozen study for daily NAV and fill digests and account metrics before sampling. Check any ancillary opportunity-log differences separately against the old ledger where detailed rows are retained. The daily equity export carries each exact close NAV and its prior-close regime. The starting cash is recorded separately in the JSON. The exact trading dates are checked against the retained official Nifty 500 price index and its special-session file. Rally denotes a prior-close cohort median 20-session return above +2%, bear below −2%, and sideways covers the interval between those thresholds. An episode is a contiguous run of the same label.

For each of 20 and 60 sessions, seed Python's random generator with 500 and draw 2,000 paths. Sample starts uniformly with replacement from all complete overlapping blocks, concatenate the blocks, and trim the final block to 2,961 returns. All six accounts use the same sequence of dates within each draw. Compound the close-to-close NAV ratios from original starting cash, using the same inclusive calendar span and CAGR formula as the frozen replay. Compute peak-to-trough drawdown starting at that cash value. Use linearly interpolated 2.5th and 97.5th percentiles. Pair each retry with native at the same cost within each draw before taking percentiles. Drawdown is reported as a positive loss magnitude, so a positive paired drawdown difference is worse.

These intervals describe how results vary when previously inspected return blocks are rearranged. The blocks overlap and short blocks can omit sustained trends and drawdowns. Resampling retains returns and costs from the original simulated trades. The sampled dates rearrange those daily account changes, so order sequencing, signal responses, and cash constraints remain properties of the original replay. Results inherit its historical membership, action and execution limitations. Independent performance and live drawdown risk require separate validation.

## Reproduction

```sh
PYTHONHASHSEED=0 PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-rank-first-retry-uncertainty "$HOME/SwingTradingAIAssistantData"
```

The retained calendar verification uses the [ordinary official price responses](official_nifty500_price.json) and [2024 special-session response](official_nifty500_special_session.json). The prior exact runner and engine remain available from Git revision `0d577c8b7b5fe0b0a1dda63db7baf07cabc0bb0e`.
