# Rank-first issuer cap for weakening names

## Predeclared 17 December 2026 IST

Test one change to native Nifty 500 Industry-ranked Buffered Breadth Rank-first. Apply the existing 5% account-wide issuer ceiling on new buy reservations when the stock's own action-adjusted close is at or below its close 20 exchange sessions earlier. A positive return leaves the reservation at its native size. Require all 21 contiguous admitted EQ closes through the review close on the same trading identity. Missing or unresolved history keeps the cap in force. A verified custody transfer continues the aggregation of actual holdings once effective. It supplies no earlier feature bars for the successor.

The trial uses 2,961 sessions from 1 January 2015 through 14 December 2026, ₹10 lakh and 25/50 bps round trip. Use the four native sleeves and the existing prior-close cash, whole-share sizing, next-open limit, ranks, exits and action safeguards. Leave cash released by clipping idle. The only new input is whether to apply the fixed cap to each native buy reservation. Compare separately with the frozen native and always-capped accounts, and reproduce their accounting and reservation evidence before scoring the change.

Report the return versus each control, instrument win rate, drawdown and recovery, exposure, turnover, fees, annual and prior-close regime performance, and reservations with positive, nonpositive and missing decision-time momentum. Apply the existing one-point materiality rule, 25% drawdown ceiling and absolute return targets. Treat this as retrospective research.

## Result

**Keep the native research reference.** The conditional cap increased net CAGR by 0.48/0.53 percentage points versus native at 25/50 bps. Win rate fell by 0.73/0.70 points and drawdown rose by 0.44/0.76 points. All three metric differences were practical ties at either cost. At 25 bps the drawdown cleared the hard limit with only 0.0236 pp of headroom. At 50 bps it exceeded the limit. Both CAGRs fell short of the 15% fallback floor. [Matched accounts, annual audits and reservation ledger](nifty500_rank_first_issuer_cap_trend_2026-12-17.json)

| Cost | Account | Net CAGR | Closed-instrument win | Max drawdown | Peak to recovery, sessions | Mean invested | New / closed positions | Gross turnover | Fees |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | Native | 14.15% | 52.62% | 24.54% | 478 | 62.18% | 815 / 802 | ₹19.03Cr | ₹2.38L |
| 25 bps | Always cap | 11.97% | 53.64% | 19.67% | 135 | 50.20% | 849 / 837 | ₹13.66Cr | ₹1.71L |
| 25 bps | Conditional cap | 14.64% | 51.89% | 24.9764% | 497 | 60.22% | 833 / 821 | ₹18.29Cr | ₹2.29L |
| 50 bps | Native | 13.12% | 51.98% | 25.22% | 491 | 62.21% | 821 / 808 | ₹17.82Cr | ₹4.45L |
| 50 bps | Always cap | 11.32% | 52.86% | 19.91% | 489 | 50.17% | 852 / 840 | ₹13.11Cr | ₹3.28L |
| 50 bps | Conditional cap | 13.65% | 51.28% | 25.9761% | 510 | 60.23% | 831 / 819 | ₹17.14Cr | ₹4.29L |

Relative to the always-cap control, net CAGR rose by 2.67/2.33 pp, win rate fell by 1.76/1.58 pp and drawdown rose by 5.31/6.06 pp. Mean invested exposure stayed about two points below native and ten above always-cap. Peak-to-recovery compares each account's own deepest decline. The conditional account peaked on 7 September 2018 and bottomed on 23 March 2020 at both costs. Its worst rolling 252-session return improved from −15.65% to −14.27% and from −16.69% to −15.14% versus native.

## Activation and consistency

| Native buy reservations in the conditional arm | 25 bps | 50 bps |
|---|---:|---:|
| Positive trailing return, cap bypassed | 1,891 | 1,889 |
| Nonpositive trailing return, cap applied | 1,204 | 1,204 |
| Missing or unresolved return, cap applied | 0 | 0 |
| Review closes with at least one cap application | 488 | 487 |
| Orders the cap actually reduced | 365 | 367 |
| Full cancellations among reduced orders | 180 | 179 |
| Positive-trend reservations above the 5% issuer ceiling | 832 | 836 |
| Filled orders linked to unique prior-close reservations | 2,872 | 2,873 |

The cap applied to about 39% of proposed orders and reduced about 12% of all proposals. The 832/836 ceiling exceedances count marked issuer exposure plus original reserved notional at the order limit. They measure where the positive-trend exemption mattered at the decision close.

| Prior-close market regime | Sessions | 25 bps native / always / conditional, mean net bps/session | 50 bps native / always / conditional |
|---|---:|---:|---:|
| Bear | 864 | 2.24 / 2.62 / 2.25 | 1.89 / 2.33 / 1.89 |
| Sideways | 953 | 5.39 / 4.23 / 5.84 | 5.05 / 4.09 / 5.59 |
| Rally | 1,144 | 9.03 / 7.16 / 9.01 | 8.62 / 6.90 / 8.58 |

The largest calendar-year gains versus native were in 2024, when the conditional arm earned 16.11%/14.50% versus 10.65%/9.39%. It lagged native in 2019 and 2023 at both costs. The individual annual results, including partial 2026 through 14 December, are in the replay evidence. The bear-regime daily averages stayed near native and below always-cap.

Both frozen controls reproduced at both costs, including the always-cap reservation audit. All six accounts reconciled with zero unpriced holding sessions and zero flagged unresolved held events under retained evidence. All 671 selected tests passed. The tests cover same-close split adjustment, no successor-history stitching, later prices and actions, missing history and cross-sleeve capacity. The corrected archive still has gaps in historical point-in-time membership, industry and corporate-action coverage. These results concern one inspected historical sample.

## Reproduce

```sh
PYTHONHASHSEED=0 PYTHONPATH=.:research/rotation_challenger .venv/bin/python \
  research/rotation_challenger/portfolio_research.py --nifty500-rank-first-issuer-cap-trend \
  "$HOME/SwingTradingAIAssistantData"
```

The command verifies the retained input and control digests and reads the existing archive. To reproduce after a source change, restore the archived runner as `portfolio_research.py` in an isolated copy of the derived research directory. [Exact runner, gzip](portfolio_research.rank_first_issuer_cap_trend_2026-12-17.py.gz)
