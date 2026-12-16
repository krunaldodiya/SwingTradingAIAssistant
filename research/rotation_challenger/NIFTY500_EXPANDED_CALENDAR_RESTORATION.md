# Nifty 500 replay with 13 July 2020 restored

16 December 2026 IST · custody-repaired expanded historical roster · 1 January 2015 through 14 December 2026 · ₹10 lakh · 25 and 50 bps round-trip

## Comparison design

The original control used 2,960 scored sessions. The existing NSE Bhavcopy adapter now parses the official 13 July 2020 archive after verifying that its short-year timestamps match the full-year archive member and the requested session. The replay admits only the digest already recorded by the parser audit. The original manifest and archived account remain the reference. All earlier evidence keeps its original calendar. [Parser audit](nifty500_legacy_timestamp_calendar_audit.json) · [pinned account](nifty500_recovered_successor_baseline.json).

Both enlarged runs use 2,961 scored sessions. They rebuild identity, corporate actions, reconstructed membership and sequential indicators from the enlarged input. They retain the same price history on original dates, long-only rank-first rules, sleeve budgets, concentration limits, whole-share orders and prior-close cash restrictions. The benchmark audit requires both the official price and gross total-return index to cover the same scored sessions. For regime reporting, the original cohort admission uses the pinned calendar so a quote gap on the added date cannot retroactively remove a stock from that reporting panel.

| Arm | Sleeve review behavior | Execution |
|---|---|---|
| Pinned reference | 592 review dates on the old calendar | First open on the old calendar |
| Frozen review dates | Same old review dates and sleeve assignments | First verified open on the enlarged calendar |
| Session-count reviews | Apply the original 20-session cycle and offsets of 0, 5, 10 and 15 to the enlarged calendar | First verified open on the enlarged calendar |

In the frozen-date replay, the phase-5 sleeve still reviews on 14 July. With normal session counting, it reviews at the restored 13 July close and can first act at the 14 July open. Later reviews advance by one position on the pre-existing session list. The normal schedule has 593 review closes, including one at the end of the window whose orders can only fill after the cutoff.

Comparing frozen review dates to the pinned account measures the effect of the restored observation at fixed review dates. This includes reassessed membership and indicators, real execution timing and valuation. Comparing the two enlarged accounts measures the schedule change conditional on those same restored inputs. Neither comparison is a strategy optimization. Historical fallback membership and incomplete event evidence continue to limit interpretation.

## Verified results

| Round-trip cost | Arm | Net CAGR | Closed-instrument win rate | Max drawdown | Avg. invested | New instrument positions | Fees |
|---|---|---:|---:|---:|---:|---:|---:|
| 25 bps | Pinned | 15.22% | 53.66% | 24.3078% | 60.56% | 834 | ₹2.43 L |
| 25 bps | Frozen review dates | 15.10% | 52.93% | 24.3078% | 60.55% | 834 | ₹2.41 L |
| 25 bps | Normal session count | 14.32% | 52.83% | 24.3078% | 60.95% | 842 | ₹2.38 L |
| 50 bps | Pinned | 14.18% | 51.82% | 25.0058% | 60.56% | 840 | ₹4.53 L |
| 50 bps | Frozen review dates | 14.11% | 51.52% | 25.0058% | 60.56% | 839 | ₹4.50 L |
| 50 bps | Normal session count | 13.18% | 51.28% | 25.0058% | 60.96% | 834 | ₹4.42 L |

Restoring the session with the dates fixed reduced CAGR by 0.123 and 0.065 percentage points. Moving the review dates according to the normal cadence reduced it a further 0.778 and 0.932 points. Those differences fell below the one-point materiality cutoff. The unrounded cumulative CAGR change at 50 bps was −0.9970 points. The normal schedule still moved below the absolute 15% fallback floor at 25 bps. All 50 bps accounts exceeded the absolute 25% drawdown cap.

The two enlarged schedules shared 273 reviews. At 25 bps, five sells and two buys executed on 14 July under normal session counting and on 15 July under fixed review dates. At 50 bps there were six sells and two buys at the respective next opens. Both accounts priced 14 holdings on the restored day at either cost, with identical NAV within each paired cost through that close. The 13 July price index closed at 8,834.20 and the gross TRI at 13,341.27. Membership came from a lagged 29 May 2020 roster plus published transitions, with 469 eligible quotes in the base panel and 31 added by the expanded roster. The engine had no booked action, custody transfer or action lock on the restored date. Each ledger reconciled with no unpriced holdings or unresolved held events.

The two schedules therefore provide separate estimates on the same enlarged inputs. The smaller difference from restoring the observation alone suggests that the subsequent timing shift drove most of the difference in this replay. This conclusion is conditional on the retained historical roster and execution assumptions.

## Reproduce

```bash
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py --nifty500-expanded-calendar-restoration "$HOME/SwingTradingAIAssistantData"
PYTHONPATH=.:research/rotation_challenger .venv/bin/pytest -q --no-cov tests/historical_evaluation research/rotation_challenger tests/market_data/test_nse_bhavcopy.py
```

[Both enlarged replays, pinned results and restoration-window evidence](nifty500_expanded_calendar_restoration.json)
