# Nifty 500 breadth-recovery exposure test

16 December 2026 IST · repaired expanded historical roster · 1 January 2015 through 14 December 2026 · ₹10 lakh · 25 and 50 bps round-trip

## Rule and comparison

Each sleeve maintains its usual 20-session review interval. At its review close, read the existing percentage of stocks above their 50-bar average and compare it to the exact twentieth preceding session in the pinned feature calendar. The multiplier applies to the existing per-stock targets in rank order. When fewer than ten stocks are selected, empty slots remain cash.

| Current breadth | Compared with 20 sessions earlier | Reference target | Test target |
|---|---|---:|---:|
| At or above 50% | Any | 100% | 100% |
| Below 50% | Rising | 50% | 75% |
| Below 50% | Falling | 50% | 25% |
| Below 50% | Flat or lagged reading missing | 50% | 50% |

Both arms use the same slow industry rank, stock shortlist, portfolio buffer, share rounding, concentration limits, exit and custody rules. The close-time buy reservations deduct the worst permitted buy price and fees from current cash. Pending sales do not fund the same review's buys. The original next-open gates and portfolio ledger are shared.

The breadth denominator is the reconstructed membership available on each session, restricted to covered instruments with a same-session close and a 50-bar average. It is broader than the strategy's final tradable shortlist and can change from one observation to the next. The repaired expansion admits stocks on date-local price and reconstructed membership evidence. Some source roster dates use lagged tables and others fall back to a later anchor. The study keeps those exposures exactly aligned between arms. It does not establish a fully verified historical Nifty 500 breadth series. The 50-bar average can span individual sessions with missing quotes.

For each trigger, the return comparison is from the review close to the twentieth subsequent close in both full accounts. This includes the following session's opening activity. Other sleeves can trigger inside the window, so event windows overlap and their differences do not sum to portfolio CAGR. Terminal windows with fewer than 20 subsequent closes remain unscored.

The earlier blanket narrow-market test raised the target to 75% regardless of breadth direction. The volatility-cap study cut risk according to trailing index volatility. This test uses only the direction of weak breadth at ordinary reviews. [Blanket exposure test](PORTFOLIO_REPORT.md), [volatility cap](NIFTY500_VOLATILITY_CAP_STUDY.md).

## Matched results

The rule lowered maximum drawdown by 4.84 percentage points at 25 bps and 4.30 points at 50 bps. Net CAGR fell by 1.05 and 1.03 points, respectively, and the candidate missed the 15% fallback floor at both costs. At 25 bps the closed-instrument win rate also fell materially, by 1.11 points. At 50 bps its 0.56-point increase was a practical tie. The rule fails the separate return and accuracy gates and remains an offline risk trade-off.

| Cost | Account | Net CAGR | Closed-instrument win rate | Max drawdown | Avg. cash | Avg. invested | New instrument positions | Gross turnover | Fees |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | Reference | 15.22% | 53.66% | 24.3078% | 39.52% | 60.56% | 834 | ₹19.46 cr | ₹2.43 L |
| 25 bps | Breadth recovery | 14.17% | 52.54% | 19.4691% | 43.64% | 56.43% | 858 | ₹19.12 cr | ₹2.39 L |
| 50 bps | Reference | 14.18% | 51.82% | 25.0058% | 39.59% | 60.56% | 840 | ₹18.11 cr | ₹4.53 L |
| 50 bps | Breadth recovery | 13.14% | 52.38% | 20.7014% | 43.74% | 56.40% | 854 | ₹17.94 cr | ₹4.48 L |

Cash and invested market value are measured against NAV after the modeled liquidation reserve, so their share percentages need not sum to exactly 100%. The controls matched the archived repaired baseline at both costs. Each ledger reconciled over 2,960 sessions with zero unpriced held sessions, unresolved held events or modeled borrowing.

### Weak-breadth triggers

There were 68 rising and 182 falling reviews, plus 342 with breadth at or above 50%. No scheduled review had flat or unavailable weak breadth. All 250 changed reviews had a complete 20-session horizon. Four unchanged reviews at the end of the account lacked a full horizon. Falling reviews were concentrated in bear regimes (141 of 182), while half the rising reviews occurred in sideways regimes (34 of 68).

| Trigger | Reviews | 25 bps mean 20-session net return | 25 bps mean invested | 50 bps mean 20-session net return | 50 bps mean invested |
|---|---:|---:|---:|---:|---:|
| Rising below 50%, 50% → 75% target | 68 | +0.83% → +0.79% | 52.35% → 57.77% | +0.76% → +0.68% | 52.27% → 57.78% |
| Falling below 50%, 50% → 25% target | 182 | +0.88% → +0.57% | 50.43% → 36.99% | +0.81% → +0.49% | 50.32% → 36.87% |

Rising reviews increased actual investment but showed no net return lift in these overlapping windows. Falling reviews cut average exposure much more and captured less of the positive mean that followed. Full-period daily return also declined in each regime.

| Prior regime | Sessions | Reference → candidate at 25 bps | Reference → candidate at 50 bps |
|---|---:|---:|---:|
| Rally | 1,193 | +9.29 → +8.99 bps/day | +8.76 → +8.41 bps/day |
| Sideways | 944 | +4.06 → +3.70 bps/day | +3.86 → +3.47 bps/day |
| Bear | 823 | +4.29 → +3.56 bps/day | +3.97 → +3.35 bps/day |

### Drawdown and recovery

| Cost | Account | Peak | Trough | Recovery | Peak to recovery | Trough to recovery | Worst rolling 252 sessions |
|---|---|---|---|---|---:|---:|---:|
| 25 bps | Reference | 7 Feb 2020 | 23 Mar 2020 | 16 Sep 2020 | 149 | 120 | −15.12% |
| 25 bps | Breadth recovery | 8 Jun 2021 | 20 Jun 2022 | 16 Aug 2023 | 544 | 287 | −16.33% |
| 50 bps | Reference | 7 Sep 2018 | 23 Mar 2020 | 12 Nov 2020 | 537 | 160 | −15.96% |
| 50 bps | Breadth recovery | 8 Jun 2021 | 16 Mar 2023 | 21 Aug 2023 | 547 | 105 | −17.43% |

Durations are trading sessions. The shallower worst drawdown took longer to recover from its peak at both costs. Time underwater rose from 92.36% to 93.07% at 25 bps and from 93.07% to 93.89% at 50 bps. Annualized downside deviation fell from 11.69% to 10.84% and from 11.70% to 10.86%, respectively. The raw evidence retains exact values and annual, regime and per-review results.

## Restored-calendar decision

The 2,961-session recheck used the same fixed exposure rule after restoring 13 July 2020 and applying the normal session-count review phase. Both references reproduced their saved corrected accounts. All four ledgers had zero unpriced held sessions and zero unresolved held events.

| Cost | Net CAGR, base → overlay | Win rate, base → overlay | Max drawdown, base → overlay | Peak to recovery, base → overlay |
|---|---:|---:|---:|---:|
| 25 bps | 14.32% → 13.08% (−1.24 pp) | 52.83% → 51.56% (−1.27 pp) | 24.3078% → 25.0115% | 150 → 556 sessions |
| 50 bps | 13.18% → 12.19% (−0.99 pp) | 51.28% → 51.97% (+0.69 pp) | 25.0058% → 25.8949% | 538 → 557 sessions |

The drawdown benefit reversed on the corrected schedule. It worsened by 0.70 and 0.89 points, and both overlay accounts breached 25%. The test therefore fails the owner's bounded paper exception requiring at least four points less drawdown at both costs. The plain rank-first profile stays selected for isolated paper work and the fixed chronological replay. The long-run return targets remain in force.

On the corrected calendar, 63 weak-breadth reviews raised the target and 184 cut it. At 25 bps, the paired next-20-session mean fell from +0.80% to +0.78% on rising triggers and from +1.03% to +0.67% on falling triggers. At 50 bps it fell from +0.71% to +0.69% and from +0.94% to +0.61%, respectively. Cash averaged about 4.5 points more than the matched control at either cost. Worst rolling 252-session return deteriorated from −15.41% to −18.67% at 25 bps and from −16.51% to −19.33% at 50 bps. The overlay therefore provided weaker downside evidence on the corrected calendar as well as lower net returns. [Restored matched accounts and trigger windows](nifty500_expanded_breadth_recovery_restored.json)

## Reproduce

```bash
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py --nifty500-expanded-breadth-recovery "$HOME/SwingTradingAIAssistantData"
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py --nifty500-expanded-breadth-recovery-restored "$HOME/SwingTradingAIAssistantData"
PYTHONPATH=.:research/rotation_challenger .venv/bin/pytest -q --no-cov research/rotation_challenger tests/market_data/test_nse_bhavcopy.py
```

[Matched metrics and review windows](nifty500_expanded_breadth_recovery.json) · [Repaired expanded reference](NIFTY500_EXPANDED_CUSTODY_REPLAY.md)
