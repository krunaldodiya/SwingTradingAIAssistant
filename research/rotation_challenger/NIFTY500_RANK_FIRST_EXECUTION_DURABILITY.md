# Nifty 500 Rank-first execution durability

17 December 2026, IST

## Frozen comparison

Replay the corrected EQ-only Nifty 500 historical account from 1 January 2015 through 14 December 2026. Use ₹10 lakh, four equal sleeves at phases 0, 5, 10 and 15, the original 20-session sleeve interval and existing industry-relative ranks, buffered whole-share sizing, historical eligibility and accounting. Reproduce the native 25 and 50 bps controls first. Compare one delayed arm at 25 bps and a separate native-timing 100 bps arm. Costs are round-trip fees, split evenly between the two sides. Do not combine treatments or select a different rank, sleeve phase or delay based on results. [Corrected EQ chronology and sources](NIFTY500_FIXED_CHRONOLOGY_EQ_SCALE.md)

For the delay test, freeze each scheduled review’s quantities, sell instructions and buy limits at its original close. Skip execution at the first following exchange open and attempt execution once at the second. This deliberately applies a double screen to buys. An order that fails the native eligibility, action, custody, tradability or opening limit checks on either session is canceled. The intervening day neither resizes the order nor changes its ranking. Reserve against available pre-trade cash, including fees. Forced announced exits and exits required by missing held marks continue on the native timeline and take precedence over a delayed review order. Separate original-open misses from incremental delayed-open misses within the delayed account. Its holdings and later cash balances can diverge from native, so the total effect includes that path dependence.

Verify every delayed fill against its unique frozen original review and the observed EQ open. Reconcile instrument round trips and daily NAV, check unresolved held actions and unpriced holdings, and report net CAGR, closed-instrument win rate, drawdown and recovery, exposure, fees, turnover, annual returns and regime results. The study uses previously inspected history and runs in the isolated research path.

## Results

The native 25 and 50 bps replays matched every frozen account metric and ending NAV. All four accounts reconciled under the retained action evidence, with zero held-unpriced sessions and zero unresolved held-action flags. [Full result, annual metrics, regime results and ledger digests](nifty500_rank_first_execution_durability_2026-12-17.json)

| Timing and cost | Net CAGR | Closed-instrument win | Max drawdown | Worst drawdown recovery, peak to recovery | Mean invested | Fees | Traded value | Entries / closed trips |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Native, 25 bps | 14.15% | 52.62% | 24.54% | 478 sessions | 62.18% | ₹2.38L | ₹19.03Cr | 815 / 802 |
| Native, 50 bps | 13.12% | 51.98% | 25.22% | 491 sessions | 62.21% | ₹4.45L | ₹17.82Cr | 821 / 808 |
| One extra session, 25 bps | 12.59% | 53.25% | 22.42% | 148 sessions | 57.74% | ₹2.03L | ₹16.27Cr | 798 / 785 |
| Native, 100 bps | 11.31% | 49.81% | 27.02% | 545 sessions | 62.30% | ₹7.90L | ₹15.80Cr | 813 / 801 |

The delay cost **1.57 percentage points of CAGR** at 25 bps and lowered max drawdown by **2.12 points**. Win rate moved **+0.63 points**, a practical tie under the one-point rule. Average invested capital fell by 4.44 points. The portfolio’s worst drawdown moved from July 2024–March 2025 to February–March 2020, so the recovery periods above refer to different drawdowns. Longest time underwater fell from 495 to 443 sessions. The separate native 100 bps stress cost **2.85 points of CAGR** and **2.81 points of win rate** versus native 25 bps, and increased drawdown by **2.48 points**, breaching the 25% cap. Every arm finished below 15% net CAGR.

The delayed arm recorded **5,741** scheduled-review reservations. It filled 5,202, rejected 50 on the original open and another 482 on the delayed open, and reached the end of the sample with seven still outside the executable window. Of the 50 first-open rejections, 31 were buys above the limit, 15 were buys blocked by the dated eligibility and quote check, and four were other safeguards. Of the 482 additional rejections, **469 were buys above the original limit**, seven were buys blocked by the dated eligibility and quote check, and six were other safeguards. These are sequential rejections in the delayed account. It also made 28 forced sales outside scheduled-review reservations on their original timeline. Every delayed fill matched a unique reservation, unchanged quantity and exact second-session EQ open.

### Net calendar-year returns

| Year | Native 25 bps | Native 50 bps | Delayed 25 bps | Native 100 bps |
|---|---:|---:|---:|---:|
| 2015 | 18.28% | 17.26% | 17.17% | 15.32% |
| 2016 | −7.86% | −8.71% | −8.30% | −10.20% |
| 2017 | 19.15% | 18.55% | 18.69% | 16.18% |
| 2018 | 1.03% | 0.33% | 0.69% | −1.08% |
| 2019 | 6.74% | 5.81% | 6.25% | 4.01% |
| 2020 | 21.70% | 20.06% | 22.03% | 18.62% |
| 2021 | 47.33% | 46.00% | 43.95% | 44.68% |
| 2022 | −0.16% | −0.92% | −2.01% | −3.16% |
| 2023 | 36.64% | 35.34% | 27.84% | 32.86% |
| 2024 | 10.65% | 9.39% | 8.78% | 7.39% |
| 2025 | 6.48% | 5.31% | 8.31% | 4.08% |
| 2026 through 14 Dec | 20.60% | 19.64% | 16.61% | 17.76% |

### Mean net daily return by prior-close regime

| Regime | Sessions | Native 25 bps | Native 50 bps | Delayed 25 bps | Native 100 bps |
|---|---:|---:|---:|---:|---:|
| Rally | 1,144 | 9.03 bps | 8.62 bps | 7.71 bps | 7.69 bps |
| Sideways | 953 | 5.39 bps | 5.05 bps | 5.22 bps | 4.60 bps |
| Bear | 864 | 2.24 bps | 1.89 bps | 2.04 bps | 1.39 bps |

The labels use the corrected dated cohort’s prior-close median 20-session return. Rally is above +2%, bear is below −2%, and sideways includes the boundaries. The delay reduced mean daily returns in all three regimes, with the largest difference in rallies. A modeled 100 bps fee captures cost sensitivity. It does not estimate spread, impact, execution capacity or fill probability.

## Reproduction and archived runner compatibility

```sh
PYTHONPATH=.:research/rotation_challenger:src .venv/bin/python \
  research/rotation_challenger/portfolio_research.py \
  --nifty500-rank-first-execution-durability "$HOME/SwingTradingAIAssistantData"
```

The two earlier EQ chronology freezes expect `precommitted.py` SHA-256 `313658cc028a3e488f623a4890ae75db0bdcc9462855f0509e91620d85af902b`. In an isolated checkout, pair the relevant archived `portfolio_research.py` with the exact execution module from `git show 41e3972f:research/rotation_challenger/precommitted.py`. The initial pre-EQ freeze uses SHA-256 `7d03bc74e65210f133d69f0c7850154c4e979b6e87d30e44d986668293f25112`, which matches `git show d10f441e:research/rotation_challenger/precommitted.py` and the existing `precommitted.fixed_chronology_2026-12-16.py.gz` source archive. All three hashes were verified against their original freezes. [EQ freeze](nifty500_fixed_chronology_freeze_eq_scale_3566596b3555f3e7.json) · [2021 EQ extension freeze](nifty500_fixed_chronology_freeze_eq_scale_2021_ee6a72de272ba8b2.json) · [Original freeze](nifty500_fixed_chronology_freeze.json)

The existing read-only paper entry command also returned the exact 16 December watchlist digest and absolute index 2962, with phase 2 classified as off-review and all four inception cash balances verified. The delay is enabled through an explicit research replay argument. **207 focused tests passed**, including dual price limits, identity and action vetoes, duplicate fill detection, no use of anticipated sale proceeds, and forced exits on the native timeline. The test selection used `~/.cache/swing-trading-ai-assistant/tmp/rank-first-execution-2026-12-17`, which was removed after verification.
