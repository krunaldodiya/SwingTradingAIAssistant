# Nifty 500 fixed-policy chronology · corrected EQ replay

16 December 2026 IST · ₹10 lakh · 25 and 50 bps round trip

## Frozen comparison

Replay the same industry-ranked Buffered Breadth Rank-first profile and Swing Growth V3/V4 controls on the corrected Nifty 500 inputs. The updated runner checks both full-window Rank-first accounts against the frozen 2,961-session reference before scoring the chronological slice. Parity checks cover ending NAV, net CAGR, closed-instrument win rate, maximum drawdown, instrument entries, closed rounds, turnover and fees. [Updated freeze](nifty500_fixed_chronology_freeze_eq_scale_3566596b3555f3e7.json) · [Full-window reference](nifty500_daily_fresh_entries_2026-12-16.json) · [Original chronology](NIFTY500_FIXED_CHRONOLOGY.md)

The corrected ledger uses admitted EQ bars for signals and execution. A verified same-identity BE close can value an existing position on a missing EQ day. It supplies no entry, exit, indicator or liquidity input. The VTL split and custody transfer remain separate bookings, and an action on a removed feature bar carries to the first affected EQ feature exactly once. Rank-first uses precommitted whole shares, matching the corrected long run. The earlier chronology used the fractional-quantity rotation path. V3 and V4 retain their whole-share sizing and original intraday stops and targets. Differences from the earlier chronology combine these input and sizing changes. This run does not estimate their individual effects. [Corrected timing and custody evidence](nifty500_calendar_timing_be_vtl_eq_scale_2026-12-16.json)

## Chronological admission

The original five complete development years, one validation year and 252 pre-development feature sessions remain the coverage requirements. The fixed policy is neither fitted nor selected again at a year boundary. Start flat on the first supported scored date, preserve the absolute 20-session phases 0/5/10/15, and carry the portfolio forward through subsequent years. Compare returns within the same cost and scoring interval. The original reporting cohort provides a prior-close regime comparison to the old run. A second table uses prior-close values from the corrected dated EQ cohort, with the same −2% and +2% boundaries. Both are descriptive of reconstructed historical data.

| Candidate scored year | Missing full matched prerequisite calendar years | Other admission limit |
|---|---|---|
| 2015 | 2009–2014 | 252 earlier feature sessions also required |
| 2016 | 2010–2014 | 252 earlier feature sessions also required |
| 2017 | 2011–2014 | 252 earlier feature sessions also required |
| 2018 | 2012–2014 | 252 earlier feature sessions also required |
| 2019 | 2013–2014 | 252 earlier feature sessions also required |
| 2020 | 2014 | 252 earlier feature sessions also required |
| 2021 | None | 244 of 252 admitted warm-up sessions |

The pre-2015 archive contains useful dated quotes, but the earlier rows lack enough matched feature history with verified historical identity and membership. The score also inherits roster fallback and approximate historical publication dates. Every scored year was previously inspected. These limitations leave the ten-full-year promotion gate unmet. [Archive coverage and missing evidence](NIFTY500_HISTORICAL_INPUT_READINESS.md#training-inputs)

## Results and differences from the original chronology

The full 2015–2026 Rank-first account reproduced 14.1549% and 13.1183% net CAGR at 25 and 50 bps. The chronological account starts flat on 3 January 2022 and runs for 1,227 sessions through 14 December 2026. It has four complete scored years, 235 sessions in partial 2026, and zero unseen years. The fold ledger and regime counts on the original reporting basis match the earlier run. The roster still used fallback on 886 scored sessions. [Versioned results, annual audits and validity flags](nifty500_fixed_chronology_eq_scale_3566596b3555f3e7.json)

| Cost | Account | Net CAGR, old → refreshed | 2022–25 refreshed CAGR | Closed-position win, old → refreshed | Max drawdown, old → refreshed | Peak-to-recovery sessions, old → refreshed |
|---|---|---:|---:|---:|---:|---:|
| 25 bps | Rank-first | 15.00% → 12.55% | 10.64% | 51.87% → 49.86% | 20.81% → 24.66% | 438 → 483 |
| 25 bps | V3, unranked | 9.40% → 8.82% | 8.25% | 39.29% → 38.90% | 25.52% → 23.86% | 489 → 474 |
| 25 bps | V4, unranked | 7.41% → 7.33% | 6.52% | 37.23% → 38.01% | 26.14% → 25.64% | Open → open |
| 50 bps | Rank-first | 13.90% → 11.51% | 9.59% | 51.07% → 49.58% | 21.02% → 25.05% | 446 → 492 |
| 50 bps | V3, unranked | 6.79% → 6.15% | 5.60% | 38.90% → 37.40% | 27.23% → 25.83% | 509 → 488 |
| 50 bps | V4, unranked | 4.82% → 5.07% | 4.33% | 36.76% → 37.15% | 27.99% → 27.46% | Open → open |

Rank-first net CAGR fell by 2.45/2.38 pp and its win rate by 2.01/1.49 pp at 25/50 bps. Drawdown increased by 3.85/4.03 pp. The 50 bps account reached 25.0547%, above the 25% cap. Neither cost reached the 15% fallback floor. Rank-first closed 353/355 instrument positions and added 366/367, with fees of ₹56,461/₹110,053.

### Accounting exceptions

All six accounts reconciled to their fill and NAV ledgers and had zero held-unpriced sessions. The refreshed V3 and V4 accounts both held Varun Beverages (`INE200M01013`) through the 6 June 2022 bonus event at both costs. Earlier V4 had no such exposure. The two retained, digest-verified NSE action files agree on the one-for-two bonus, 6 June ex-date and 7 June record date. They supply neither the initial listing date of the allotment nor evidence of proceeds and timing for fractional entitlements. The control metrics above are provisional diagnostics and the joint checks against V3 and V4 remain inconclusive. [Retained event and earlier V3 ledger](nifty500_vbl_2022_chronology_diagnostic.json) · [Documented issuer evidence](NIFTY500_FIXED_CHRONOLOGY.md#2022-varun-beverages-evidence)

### Annual net returns

| Calendar year | Rank-first at 25 bps | Rank-first at 50 bps |
|---|---:|---:|
| 2022 | −6.80% | −7.81% |
| 2023 | 37.88% | 36.44% |
| 2024 | 10.10% | 9.00% |
| 2025 | 5.84% | 5.15% |
| 2026 through 14 Dec | 19.88% | 18.94% |

### Regime checks

Rank-first mean net bps per session. The original cohort compares directly to the earlier chronology. The dated EQ cohort changes which sessions fall in each regime.

| Prior-close regime | Original cohort sessions | 25 bps old → refreshed | 50 bps old → refreshed | Dated EQ sessions | Dated EQ at 25 / 50 bps |
|---|---:|---:|---:|---:|---:|
| Rally | 510 | 10.08 → 8.30 | 9.68 → 7.85 | 493 | 10.20 / 9.74 |
| Sideways | 356 | 1.96 → 1.68 | 1.45 → 1.31 | 371 | −0.005 / −0.40 |
| Bear | 361 | 4.93 → 4.79 | 4.68 → 4.52 | 363 | 4.24 / 4.00 |

All 598 selected regression tests passed. Both original reproduction snapshots still match the source hashes in the original freeze.

## Reproduce

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-fixed-chronology-eq-scale "$HOME/SwingTradingAIAssistantData"
```

The new artifact names include the policy and source digest. Use the archived runner in an isolated copy of the derived research directory if the working source has changed. The freeze identifies the exact dependency and input digests. The runner's source base was `de4085fff132a33403487fb089fa510d743b1217` plus the EQ chronology changes. [Exact EQ chronology runner, gzip](portfolio_research.fixed_chronology_eq_scale_3566596b3555f3e7.py.gz) · [Original freeze and reproduction instructions](NIFTY500_FIXED_CHRONOLOGY.md#reproduce)
