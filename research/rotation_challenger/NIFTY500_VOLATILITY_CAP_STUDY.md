# Nifty 500 volatility cap on rank-first Buffered Breadth

16 December 2026 IST · 1 January 2015–14 December 2026 · ₹10 lakh initial NAV · 25, 35, 50 and 100 bps round-trip

## Fixed policy

At each normal sleeve review, calculate the annualized sample volatility of the latest 20 close-to-close returns on the Nifty 500 price index. The window ends at the review close, requires 21 observed closes, and scales daily volatility by the square root of 252. Above 25%, reduce aggregate target weights to 50% of sleeve NAV when they would otherwise exceed 50%. The existing target weights keep their relative proportions and order. Any target already at or below 50% remains in force. Below the trigger and during warm-up, the original target passes through.

The rule runs at the normal review close, with existing buffers, share rounding and rank-first reservations, and ordinary next-open fills. It changes target size. A move above 25% between reviews does not liquidate existing positions, and sleeve weights can stay lower until their next reviews after a signal clears. Existing stock selection, entry and exit rules, accounting, and security eligibility stay fixed. The 50% target does not impose an instantaneous exposure limit on the whole portfolio.

Both membership histories have a separate paired control. The first keeps the frozen October-snapshot fallback. The second uses the exploratory lagged rosters and corrected Dixon position transfer. The lagged study still depends on hypothetical availability dates for PDFs, incomplete notices and a fixed historical quote panel. [Membership findings](NIFTY500_MEMBERSHIP_RETURN_SENSITIVITY.md) · [Dixon repair and controls](NIFTY500_DIXON_SUCCESSOR_REPLAY.md)

## Retained inputs and attribution

The existing runner verifies receipt digests for the official Nifty 500 price series and the supplemental 2 March 2024 session. Every scored portfolio session has a real official index close. The retained 13 July 2020 index observation has no paired stock-account session and is excluded from the volatility window. The study uses the 2,960 matched sessions with no interpolation or forward fill. The 20-return warm-up leaves 20 decision closes unclassified and 21 execution sessions without a prior scored risk state.

Regime labels use the same prior-close cohort median 20-session return in all arms. A value above +2% is rally, below −2% is bear, and the rest are sideways. Execution-day volatility labels use the preceding index close. For rebound participation, count the ten scored sessions beginning immediately after a close that takes volatility from above the trigger back to or below it, with any overlapping dates counted once. Positive index sessions still under elevated risk are also reported. Subset returns are compounded only over their marked sessions and should not be read as independent continuous portfolios. Log-return deltas are additive across disjoint annual, regime or execution-risk groups. Rebound subsets overlap the regime and year groups.

## Results

**Reject the cap.** Net CAGR fell at every cost and full-period maximum drawdown rose on both membership histories. The cap breached the absolute 25% maximum drawdown ceiling in all eight treatments. The fixed sizing rule made a small improvement to sideways participation at 25 bps, with a larger loss of rally and rebound participation. All 16 accounts reconciled, and the eight controls reproduced their archived metrics.

| Membership | Round-trip bps | Net CAGR before → after | Win rate before → after | Max drawdown before → after | 2020 drawdown before → after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen original | 25 | 17.78% → 17.27% | 52.98% → 52.11% | 24.86% → 25.28% | 24.86% → 25.28% |
| Frozen original | 35 | 17.50% → 16.88% | 52.59% → 51.84% | 24.80% → 25.36% | 24.80% → 25.36% |
| Frozen original | 50 | 16.93% → 16.27% | 51.86% → 51.38% | 24.86% → 25.36% | 24.86% → 25.36% |
| Frozen original | 100 | 14.81% → 14.28% | 49.01% → 49.02% | 25.02% → 25.42% | 25.02% → 25.33% |
| Corrected lagged | 25 | 14.53% → 14.10% | 51.77% → 51.39% | 24.27% → 25.85% | 24.08% → 23.92% |
| Corrected lagged | 35 | 14.18% → 13.76% | 51.83% → 51.44% | 24.41% → 26.19% | 23.98% → 24.01% |
| Corrected lagged | 50 | 13.80% → 13.16% | 50.85% → 50.43% | 24.78% → 26.79% | 23.93% → 24.09% |
| Corrected lagged | 100 | 11.57% → 11.14% | 49.76% → 49.15% | 26.99% → 28.47% | 24.13% → 24.04% |

### Participation and downside at 25 bps

The index flagged 153 elevated closes, including 30 of the 592 scheduled reviews. The cap reduced nine target baskets per membership history, on the same dates across all costs. The existing breadth budget was already at or below the cap on the remaining elevated reviews. The only capped review in 2020 occurred on 1 June, after the March trough. On the frozen history, the 2020 drawdown worsened from 24.86% to 25.28%. On corrected lagged membership, it improved from 24.08% to 23.92%, while the full-period drawdown increased from 24.27% to 25.85%.

| Subset or consistency measure | Frozen original before → after | Corrected lagged before → after |
| --- | ---: | ---: |
| Elevated sessions mean exposure, 153 sessions | 50.68% → 47.81% | 51.08% → 47.99% |
| Rebound mean exposure, 80 sessions | 61.41% → 53.79% | 61.82% → 53.54% |
| Rebound compounded return | 21.27% → 15.33% | 24.55% → 17.95% |
| Sideways compounded return, 944 sessions | 55.77% → 56.24% | 27.90% → 29.05% |
| Rally compounded return, 1,193 sessions | 237.99% → 218.84% | 194.66% → 177.94% |
| Bear compounded return, 823 sessions | 34.35% → 34.82% | 34.34% → 34.95% |
| Calendar 2020 return | 14.81% → 14.83% | 16.60% → 17.60% |
| Worst rolling 252-session return | −14.05% → −16.04% | −15.67% → −17.44% |

The loss of rebound participation is measured after the elevated reading clears. Past trims remain in the book until ordinary reviews refill positions. The JSON retains exact per-year returns, log-return attribution, regime and risk-state exposure, rolling metrics, and reconciled account totals.

## Reproduce

```bash
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py --nifty500-volatility-cap "$HOME/SwingTradingAIAssistantData"
PYTHONPATH=.:research/rotation_challenger .venv/bin/pytest -q --no-cov research/rotation_challenger tests/market_data/test_nse_bhavcopy.py
```

[Matched replay, daily volatility schedule and annual and regime attribution](nifty500_volatility_cap_study.json)
