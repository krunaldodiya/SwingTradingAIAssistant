# Nifty 500 Rank-first execution stress from the January 2021 flat start

17 December 2026, IST

Keep the corrected January 2021 flat start, the 2015 portfolio phase anchor, and the five-development-year, one-validation-year, 252-feature-session admission rule. Reuse the exact eight archived December 2013 Bhavcopies. Score five complete years through 2025 and disclose the partial 2026 continuation separately. Reproduce native Rank-first at 25 and 50 bps before testing one extra session of execution delay at 25 bps and ordinary next-open execution at 100 bps. Keep the same original-close reservations, first- and second-open screens, forced exits, shares, starting cash, and dated membership, action and custody handling as the long-sample execution test. [Frozen 2021 chronology](NIFTY500_FIXED_CHRONOLOGY_EQ_SCALE_2021.md) · [Long-sample execution design](NIFTY500_RANK_FIRST_EXECUTION_DURABILITY.md)

The complete-year result stops at the last 2025 close and reconciles against its own realized and marked ledger. Partial 2026 starts from the actual carried closing account. Its win rate assigns closed instruments to their exit year, so it includes holdings opened in prior years. Regime summaries count sessions, contiguous runs and closed-instrument episodes by the prior-close regime at the exit date. The fitted or inspected status of the original folds is unchanged. The comparison remains retrospective and has zero genuinely unseen scored years.

The initial rerun reproduced the long-window controls and stopped at the new complete-year reconciliation. Terminal fill normalization had applied later corporate actions to units valued at the 2025 mark. The corrected closeout admits actions and successor transfers only through its own mark date. A focused regression reproduces the failure and verifies that a future split and successor transfer do not change the earlier NAV. Complete-year episode totals now come from the independently truncated ledger.

## Results

The native 25 and 50 bps arms exactly reproduced the frozen flat-start metrics, annual ledgers, regime returns and worst-drawdown recovery. Both full-window controls also matched. The 2021 book started in cash on 1 January, with its first scheduled review in sleeve 10 on 7 January. All eight warm-up archives matched their frozen digests and each supplied the same 212 aligned EQ constituents. The 1,475 scored sessions comprise 1,240 complete-year sessions and 235 in partial 2026. All four full and complete-year ledgers reconciled, with zero held-unpriced sessions and zero unresolved held-action flags. [Versioned result and source digests](nifty500_rank_first_execution_stress_2021_2026-12-17.json)

### Five complete years, 2021–2025

| Timing and cost | Net CAGR | Closed-position win rate | Max drawdown | Mean invested | Fees | Closed episodes |
|---|---:|---:|---:|---:|---:|---:|
| Native, 25 bps | 17.42% | 51.43% | 25.0041% | 62.70% | ₹76,700 | 350 |
| Native, 50 bps | 16.46% | 50.00% | 25.4759% | 62.68% | ₹1,49,943 | 348 |
| One extra session, 25 bps | 14.59% | 54.19% | 21.8625% | 57.33% | ₹64,382 | 334 |
| Native, 100 bps | 14.22% | 48.30% | 26.2228% | 62.72% | ₹2,84,297 | 352 |

The delay cost **2.83 percentage points of net CAGR**, improved win rate by **2.76 points** and reduced maximum drawdown by **3.14 points** against native 25 bps. That fell short of the owner’s stated tolerance of roughly one CAGR point for four to five points of drawdown reduction. Native 100 bps cost **3.20 CAGR points**, reduced win rate by **3.13 points** and lifted drawdown by **1.22 points**. Native 25 bps narrowly breached the 25% drawdown cap at unrounded precision. The delay stayed under the cap and below 15% net CAGR.

### Partial 2026 and full continuation

| Timing and cost | Jan–14 Dec 2026 net return | 2026 exit win rate | 2026 closed episodes | Full 2021–Dec 2026 net CAGR | Full win rate | Drawdown peak to recovery |
|---|---:|---:|---:|---:|---:|---:|
| Native, 25 bps | 20.73% | 50.00% | 64 | 18.12% | 51.21% | 484 sessions |
| Native, 50 bps | 19.78% | 47.62% | 63 | 17.15% | 49.64% | 495 sessions |
| One extra session, 25 bps | 15.31% | 40.00% | 60 | 14.84% | 52.03% | 462 sessions |
| Native, 100 bps | 17.40% | 42.86% | 63 | 14.87% | 47.47% | 578 sessions |

All four accounts reached their deepest drawdown from the 15 July 2024 peak to the 3 March 2025 trough. The peak was unrecovered at the end of 2025 in every arm. With the 2026 continuation, the delay recovered 22 sessions sooner than native 25 bps. The combined win-rate improvement was 0.82 percentage points, within the one-point practical tie. The delayed account recorded 39 original-open rejections, 269 incremental delayed-open rejections and eight reservations outside the scored window. Of the incremental rejections, 259 were buys above the unchanged limit. It filled 2,577 scheduled-review reservations. [Exact annual, delay and reconciliation counts](nifty500_rank_first_execution_stress_2021_2026-12-17.json)

### Regime and closed-position counts

| Period and regime | Sessions | Contiguous runs | Closed episodes, native 25 / native 50 / delayed 25 / native 100 |
|---|---:|---:|---:|
| 2021–25 rally | 541 | 54 | 154 / 155 / 149 / 155 |
| 2021–25 sideways | 366 | 95 | 102 / 98 / 99 / 101 |
| 2021–25 bear | 333 | 44 | 94 / 95 / 86 / 96 |
| Partial 2026 rally | 68 | 10 | 20 / 19 / 22 / 19 |
| Partial 2026 sideways | 85 | 18 | 26 / 26 / 20 / 26 |
| Partial 2026 bear | 82 | 7 | 18 / 18 / 18 / 18 |

Regimes use prior-close dated-cohort median 20-session return, with rally above +2%, bear below −2% and sideways including both boundaries. In 2021–25 the delay reduced rally mean daily return from 8.25 to 6.26 bps and sideways from 4.60 to 3.46 bps. Bear mean daily return rose from 8.02 to 8.49 bps. The historical membership and inspection limits remain those of the 2021 reference, including zero genuinely unseen years and fewer than ten complete scored years. [Fold admission and original controls](NIFTY500_FIXED_CHRONOLOGY_EQ_SCALE_2021.md)

## Reproduce

```sh
PYTHONPATH=.:research/rotation_challenger:src .venv/bin/python \
  research/rotation_challenger/portfolio_research.py \
  --nifty500-rank-first-execution-stress-2021 "$HOME/SwingTradingAIAssistantData"
```

To reproduce these exact sources from a later revision, restore the two archived modules under their original names in an isolated copy of the research checkout. Keep the original 2021 reference, freeze and market inputs alongside them. The earlier 2021 results still use their own original runner pair. [Exact stress runner](portfolio_research.rank_first_execution_stress_2021_2026-12-17.py.gz) · [Exact execution module](precommitted.rank_first_execution_stress_2021_2026-12-17.py.gz) · [Original freeze](nifty500_fixed_chronology_freeze_eq_scale_2021_ee6a72de272ba8b2.json)

The focused research and outcome-adapter suite passed **210 tests**. Readback reconciled regime sessions, closed episodes, wins, fees and the link between the 2025 closing NAV, the partial 2026 return and the final NAV for all four arms. The two decompressed source archives match the executed module hashes in the result. The dedicated scratch directory under `~/.cache/swing-trading-ai-assistant/tmp/rank-first-stress-2021-2026-12-17` was removed after validation.
