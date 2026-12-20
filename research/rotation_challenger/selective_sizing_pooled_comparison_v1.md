# Pooled Selective Sizing across Nifty 200 and Nifty 500 · 20 December 2026 IST

Exploratory reconstructed continuous history · 1 January 2015 through 14 December 2026 · ₹10,00,000 starting cash · no starting holdings · standard modeled Angel One NSE delivery tariff and +25 bps round-trip stress.

**Scope correction.** The earlier pooled comparison (`14.99%` Nifty 500 / `7.09%` Nifty 200) used Daily retention without the original Selective Sizing trigger and is superseded as evidence for the combined strategy. This run is the distinct `selective-sizing-pooled` profile: original ranking, weak-market protection, exit rules and sideways + elevated-volatility trigger (252-session warm-up, matched lagged Daily reference per universe and cost), with only the four rotating cash budgets replaced by one shared whole-account ledger reviewed every session. The old rotating Selective Sizing is retained only as a comparison control.

Research only: no scheduled paper, broker or live change.

**Review-fix disclosures.** Issuer exposure is aggregated by the checksum-valid four-character NSE issuer code `ISIN[3:7]` (checksum-valid `INE`/`IN9` ISINs; missing or unverified identity fails closed), retaining separate quantities per security. The retained data contains only a static October 2026 `Industry` column and no independent dated sector map; the same label is therefore used as the 25% sector-cap proxy and the two-per-industry count for every session in the affected 1 January 2015–14 December 2026 window (2,961 sessions), and these runs remain exploratory. The historical `profile_backtest` adapter now rejects unsupported capital/cost settings and reports effective settings instead of silently bucketing them.

## Corrected Nifty 500 panel comparison (known corrections included)

Status: **EXPLORATORY_RECONSTRUCTED_CORRECTED_HISTORY**. recovered-quote + split/abbreviated-action + custody/calendar corrected Nifty 500 panel with the 3-notice amendment; same corrected inputs as delivery_april_replay_v1.json. The corrected Daily and rotating Selective controls were re-run on the same panel and match the retained 3-notice parity accounts (`delivery_april_replay_v1.json`): rank-first-daily@0, rank-first-daily@25, selective-sizing-rotating@0, selective-sizing-rotating@25. This corrected comparison is reported in addition to the matched two-universe symmetric exploratory comparison below.

### Corrected Nifty 500 full period

Cost | Profile | Ending equity ₹ | Net CAGR | Win rate | Max DD | Recovery (peak→trough→recovery) | Mean invested | Fees ₹ | Turnover ₹ | Fills | 25% DD ceiling
|---:|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---|
| 0 | rank-first-daily | ₹4,646,370.06 | 13.7128% | 47.1074% | 26.9625% | 2018-09-07 / 2020-03-23 / 2020-09-14 (496 sessions peak->recovery; 119 trough->recovery) | 69.07% | ₹850,070.10 | ₹406,000,474.82 | 13221 | FAIL |
| 0 | selective-sizing-rotating | ₹5,223,817.06 | 14.8326% | 46.6914% | 26.1853% | 2018-01-23 / 2020-03-23 / 2020-09-14 (651 sessions peak->recovery; 119 trough->recovery) | 70.32% | ₹881,095.37 | ₹437,725,111.99 | 13083 | FAIL |
| 0 | selective-sizing-pooled | ₹4,373,106.39 | 13.1376% | 44.8376% | 34.9687% | 2018-01-23 / 2020-03-23 / 2020-12-28 (723 sessions peak->recovery; 191 trough->recovery) | 74.13% | ₹1,028,351.97 | ₹732,159,686.32 | 6498 | FAIL |
| 25 | rank-first-daily | ₹3,603,602.14 | 11.3206% | 45.1156% | 29.3027% | 2018-09-07 / 2020-03-23 / 2020-11-24 (546 sessions peak->recovery; 169 trough->recovery) | 69.01% | ₹1,206,146.80 | ₹344,899,550.64 | 13195 | FAIL |
| 25 | selective-sizing-rotating | ₹4,056,376.85 | 12.4283% | 44.7094% | 28.7967% | 2018-01-23 / 2020-03-23 / 2020-11-23 (700 sessions peak->recovery; 168 trough->recovery) | 70.25% | ₹1,264,040.23 | ₹371,086,676.82 | 13051 | FAIL |
| 25 | selective-sizing-pooled | ₹2,709,698.67 | 8.6969% | 41.5459% | 42.0854% | 2015-03-05 / 2020-03-23 / 2021-02-16 (1473 sessions peak->recovery; 226 trough->recovery) | 74.06% | ₹1,462,196.75 | ₹529,182,294.84 | 6479 | FAIL |

### Corrected Nifty 500 utilization and positive complete years

Cost | Profile | First executable open | First close after open | First close 95–100% | Mean invested | Closes 95–100% | Longest shortfall | Positive complete years 2015–25
|---:|---|---:|---|---:|---:|---:|---|---:|
| 0 | rank-first-daily | 2015-01-02 · 19.75% | 2015-01-02 · 19.86% | 2015-01-15 · 11 sessions | 69.07% | 165/2961 (5.57%) | 2022-02-09→2023-07-05 · 347 sessions | 7/11 |
| 0 | selective-sizing-rotating | 2015-01-02 · 19.75% | 2015-01-02 · 19.86% | 2015-01-15 · 11 sessions | 70.32% | 176/2961 (5.94%) | 2021-11-09→2023-07-04 · 410 sessions | 7/11 |
| 0 | selective-sizing-pooled | 2015-01-02 · 80.03% | 2015-01-02 · 80.15% | 2015-01-12 · 8 sessions | 74.13% | 832/2961 (28.10%) | 2020-02-24→2020-05-28 · 62 sessions | 6/11 |
| 25 | rank-first-daily | 2015-01-02 · 19.75% | 2015-01-02 · 19.87% | 2015-01-15 · 11 sessions | 69.01% | 155/2961 (5.23%) | 2021-11-09→2023-07-04 · 410 sessions | 7/11 |
| 25 | selective-sizing-rotating | 2015-01-02 · 19.75% | 2015-01-02 · 19.87% | 2015-01-15 · 11 sessions | 70.25% | 175/2961 (5.91%) | 2021-11-09→2023-07-04 · 410 sessions | 7/11 |
| 25 | selective-sizing-pooled | 2015-01-02 · 80.11% | 2015-01-02 · 80.23% | 2015-01-12 · 8 sessions | 74.06% | 845/2961 (28.54%) | 2020-02-24→2020-05-28 · 62 sessions | 5/11 |

### Corrected pooled versus rotating Selective

Cost | Comparison | CAGR delta | Win-rate delta | Drawdown improvement | 25% DD ceiling | Return band
|---:|---|---:|---:|---:|---|---|
| 0 | pooled vs rotating | -1.6950 pp (regresses) | -1.85 pp (regresses) | -8.7834 pp (regresses) | FAIL | below_target |
| 25 | pooled vs rotating | -3.7314 pp (regresses) | -3.16 pp (regresses) | -13.2887 pp (regresses) | FAIL | below_target |

### Corrected pooled first-open capital attribution (~80% invested)

**Extra 0 bps · first-open capital attribution.** Review 2015-01-01 → first executable open 2015-01-02; regime ['bear', 73, 73, -2.5770957000144876]; target weight sum 80.0000% across 10 names; reservation budget ₹1,000,000.00; actual first-open buys 10; invested at open ₹799,387.45 (80.0336%); post-fill idle cash ₹199,427.35; fees ₹1,185.20; strategy shortfall classification `weak_market_bear_target_reduction`. Every rupee of idle cash below is assigned once in an additive reserve-to-fill waterfall; components sum exactly to post-fill cash.

Component | INR | % starting equity
|---|---:|---:|
| Cash and fee reservation clipping | ₹0.00 | +0.0000% |
| Paid delivery fees | ₹-1,185.20 | -0.1185% |
| Pooled issuer / sector / industry cap clipping | ₹0.00 | +0.0000% |
| Review close to executable open price move | ₹-2,241.25 | -0.2241% |
| Review equity vs starting equity | ₹0.00 | +0.0000% |
| Strategy target weight shortfall (weak-market / breadth protection) | ₹200,000.00 | +20.0000% |
| Reserved but unfilled or unexecuted at first open | ₹0.00 | +0.0000% |
| Whole-share rounding after target weights | ₹2,853.80 | +0.2854% |

Actual target weights are 8.0000% per name (sum 80.0000%); summing the per-symbol rows: 2,979 requested shares → 2,979 after pooled caps → 2,979 reserved under cash/fees → 2,979 filled at the first open. Pooled cap clipping is ₹0.00, cash/fee reservation clipping ₹0.00, unfilled/unexecuted reservations ₹0.00; the remaining idle cash is the additive sum of strategy target shortfall, whole-share rounding, close-to-open price move and fees, not a single first matching reason.

Symbol | Issuer code | Target weight % | Review close ₹ | Limit ₹ | Requested shares | Capped quantity | Reserved shares | Filled shares | Filled value ₹ | Reason
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| ADANIENT | 423A | 8.0000% | 490.00 | 504.70 | 163 | 163 | 163 | 163 | ₹80,081.90 | RESERVED |
| ASHOKLEY | 208A | 8.0000% | 52.00 | 53.60 | 1538 | 1538 | 1538 | 1538 | ₹80,745.00 | RESERVED |
| AUROPHARMA | 406A | 8.0000% | 1127.10 | 1160.95 | 70 | 70 | 70 | 70 | ₹78,750.00 | RESERVED |
| BHARATFORG | 465A | 8.0000% | 937.95 | 966.10 | 85 | 85 | 85 | 85 | ₹80,133.75 | RESERVED |
| HINDPETRO | 094A | 8.0000% | 550.55 | 567.10 | 145 | 145 | 145 | 145 | ₹79,315.00 | RESERVED |
| INDUSINDBK | 095A | 8.0000% | 812.00 | 836.40 | 98 | 98 | 98 | 98 | ₹79,968.00 | RESERVED |
| LICHSGFIN | 115A | 8.0000% | 438.10 | 451.25 | 182 | 182 | 182 | 182 | ₹80,389.40 | RESERVED |
| TVSMOTOR | 494B | 8.0000% | 277.55 | 285.90 | 288 | 288 | 288 | 288 | ₹80,640.00 | RESERVED |
| VOLTAS | 226A | 8.0000% | 240.80 | 248.05 | 332 | 332 | 332 | 332 | ₹79,414.40 | RESERVED |
| WOCKPHARMA | 049B | 8.0000% | 1021.25 | 1051.90 | 78 | 78 | 78 | 78 | ₹79,950.00 | RESERVED |

This attributes the first-open shortfall without assuming the first matching reason explains all missing exposure: weak-market target shortfall is separated from whole-share rounding, close-to-open gap, pooled caps, cash reservation clipping, unfilled reservations and fees.

**Extra 25 bps · first-open capital attribution.** Review 2015-01-01 → first executable open 2015-01-02; regime ['bear', 73, 73, -2.5770957000144876]; target weight sum 80.0000% across 10 names; reservation budget ₹1,000,000.00; actual first-open buys 10; invested at open ₹799,387.45 (80.1137%); post-fill idle cash ₹198,428.12; fees ₹2,184.43; strategy shortfall classification `weak_market_bear_target_reduction`. Every rupee of idle cash below is assigned once in an additive reserve-to-fill waterfall; components sum exactly to post-fill cash.

Component | INR | % starting equity
|---|---:|---:|
| Cash and fee reservation clipping | ₹0.00 | +0.0000% |
| Paid delivery fees | ₹-2,184.43 | -0.2184% |
| Pooled issuer / sector / industry cap clipping | ₹0.00 | +0.0000% |
| Review close to executable open price move | ₹-2,241.25 | -0.2241% |
| Review equity vs starting equity | ₹0.00 | +0.0000% |
| Strategy target weight shortfall (weak-market / breadth protection) | ₹200,000.00 | +20.0000% |
| Reserved but unfilled or unexecuted at first open | ₹0.00 | +0.0000% |
| Whole-share rounding after target weights | ₹2,853.80 | +0.2854% |

Actual target weights are 8.0000% per name (sum 80.0000%); summing the per-symbol rows: 2,979 requested shares → 2,979 after pooled caps → 2,979 reserved under cash/fees → 2,979 filled at the first open. Pooled cap clipping is ₹0.00, cash/fee reservation clipping ₹0.00, unfilled/unexecuted reservations ₹0.00; the remaining idle cash is the additive sum of strategy target shortfall, whole-share rounding, close-to-open price move and fees, not a single first matching reason.

Symbol | Issuer code | Target weight % | Review close ₹ | Limit ₹ | Requested shares | Capped quantity | Reserved shares | Filled shares | Filled value ₹ | Reason
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| ADANIENT | 423A | 8.0000% | 490.00 | 504.70 | 163 | 163 | 163 | 163 | ₹80,081.90 | RESERVED |
| ASHOKLEY | 208A | 8.0000% | 52.00 | 53.60 | 1538 | 1538 | 1538 | 1538 | ₹80,745.00 | RESERVED |
| AUROPHARMA | 406A | 8.0000% | 1127.10 | 1160.95 | 70 | 70 | 70 | 70 | ₹78,750.00 | RESERVED |
| BHARATFORG | 465A | 8.0000% | 937.95 | 966.10 | 85 | 85 | 85 | 85 | ₹80,133.75 | RESERVED |
| HINDPETRO | 094A | 8.0000% | 550.55 | 567.10 | 145 | 145 | 145 | 145 | ₹79,315.00 | RESERVED |
| INDUSINDBK | 095A | 8.0000% | 812.00 | 836.40 | 98 | 98 | 98 | 98 | ₹79,968.00 | RESERVED |
| LICHSGFIN | 115A | 8.0000% | 438.10 | 451.25 | 182 | 182 | 182 | 182 | ₹80,389.40 | RESERVED |
| TVSMOTOR | 494B | 8.0000% | 277.55 | 285.90 | 288 | 288 | 288 | 288 | ₹80,640.00 | RESERVED |
| VOLTAS | 226A | 8.0000% | 240.80 | 248.05 | 332 | 332 | 332 | 332 | ₹79,414.40 | RESERVED |
| WOCKPHARMA | 049B | 8.0000% | 1021.25 | 1051.90 | 78 | 78 | 78 | 78 | ₹79,950.00 | RESERVED |

This attributes the first-open shortfall without assuming the first matching reason explains all missing exposure: weak-market target shortfall is separated from whole-share rounding, close-to-open gap, pooled caps, cash reservation clipping, unfilled reservations and fees.

### Corrected turnover and fee-drag audit

Fills are classified per instrument and sleeve into selection entry/exit versus rebalancing additions/trims from the actual executed ledger.

Cost | Arm | Fills | Days with fills | Gross turnover ₹ | Turnover × avg NAV / yr | Fees ₹ | Fee bps of turnover | Fee bps of avg NAV / yr | Selection entry/exit fills · turnover ₹ · fees ₹ · share | Rebalancing add/trim fills · turnover ₹ · fees ₹ · share
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 0 | rank-first-daily | 13221 | 2641 | ₹406,000,474.82 | 15.85× | ₹850,070.10 | 20.94 | 331.88 | 8596 · ₹280,426,640.44 · ₹575,176.78 · 69.07% | 4625 · ₹125,573,834.38 · ₹274,893.32 · 30.93% |
| 0 | selective-sizing-rotating | 13083 | 2662 | ₹437,725,111.99 | 15.81× | ₹881,095.37 | 20.13 | 318.29 | 8568 · ₹303,507,682.99 · ₹600,009.40 · 69.34% | 4515 · ₹134,217,429.00 · ₹281,085.97 · 30.66% |
| 0 | selective-sizing-pooled | 6498 | 2052 | ₹732,159,686.32 | 31.91× | ₹1,028,351.97 | 14.05 | 448.26 | 4137 · ₹498,774,871.51 · ₹690,491.82 · 68.12% | 2361 · ₹233,384,814.81 · ₹337,860.15 · 31.88% |
| 25 | rank-first-daily | 13195 | 2638 | ₹344,899,550.64 | 15.84× | ₹1,206,146.80 | 34.97 | 553.77 | 8594 · ₹239,004,125.65 · ₹824,460.11 · 69.30% | 4601 · ₹105,895,424.99 · ₹381,686.69 · 30.70% |
| 25 | selective-sizing-rotating | 13051 | 2661 | ₹371,086,676.82 | 15.78× | ₹1,264,040.23 | 34.06 | 537.35 | 8546 · ₹258,282,243.80 · ₹869,160.85 · 69.60% | 4505 · ₹112,804,433.02 · ₹394,879.38 · 30.40% |
| 25 | selective-sizing-pooled | 6479 | 2033 | ₹529,182,294.84 | 31.66× | ₹1,462,196.75 | 27.63 | 874.85 | 4151 · ₹365,975,084.89 · ₹1,001,346.03 · 69.16% | 2328 · ₹163,207,209.95 · ₹460,850.72 · 30.84% |

### Equivalent execution constraints

- `same_actions_locks_transfers_and_bonus_restrictions`: True
- `same_capital_inr`: 1000000.0
- `same_dated_ranks_and_regimes`: True
- `same_delivery_tariff`: angel-one-nse-delivery-2026-12-17
- `same_no_same_open_sale_reuse`: True
- `same_participation_cap`: 0.005
- `same_sessions`: 2961
- `same_stress_arms_extra_bps`: [0, 25]
- `same_trigger_flags_from_corrected_daily_reference`: True
- `same_verified_marks_fail_closed`: True
- `same_window`: ['2015-01-01', '2026-12-14']
- Intended differences:
  - pooled uses one shared cash/holdings ledger reviewed every session; rotating keeps four independent sleeve ledgers each reviewed once every four sessions
  - pooled applies the PRD whole-book 10% issuer, 25% sector and two-per-industry caps and tick-rounded 3% buy limits; rotating preserves the original per-sleeve selection (two-per-industry per sleeve shortlist) and native limit arithmetic

### Issuer-aggregation historical decision audit

The current planner aggregates exposure by checksum-valid NSE issuer code `ISIN[3:7]` across securities; the superseded full-ISIN key is re-run on the same corrected panel solely to measure affected decisions.

Cost | Reviews | Sessions any plan change | Buy-quantity changed sessions | Sell changed sessions | Target rows changed | Reserved shares changed rows | First changed sessions | New CAGR / win / DD | Superseded-ISIN CAGR / win / DD
|---:|---:|---:|---:|---:|---:|---:|---|---|---|
| 0 | 2961 | 750 | 495 | 302 | 1379 | 780 | 2021-02-11, 2021-02-12, 2021-02-15, 2021-02-16, 2021-02-17, 2021-02-18, 2021-02-19, 2021-02-22, 2021-02-23, 2021-02-24 | 13.1376% / 44.8376% / 34.9687% | 13.1372% / 44.5573% / 34.9687% |
| 25 | 2961 | 996 | 749 | 605 | 2161 | 1369 | 2021-02-11, 2021-02-17, 2021-02-18, 2021-02-19, 2021-02-22, 2021-02-23, 2021-02-24, 2021-02-25, 2021-02-26, 2021-03-01 | 8.6969% / 41.5459% / 42.0854% | 8.5686% / 41.4210% / 42.0854% |

### Corrected trigger and reconciliation checks

Cost | Profile | Eligible sessions | Trigger invoked | Changed sessions | Warm-up sessions | Eligible during warm-up | Reviews | Monthly reconciles | Annual reconciles | Annual metrics match
|---:|---|---:|---:|---:|---:|---:|---:|---|---|---|
| 0 | rank-first-daily | n/a | n/a | n/a | n/a | n/a | n/a | True | True | True |
| 0 | selective-sizing-rotating | 326 | 326 | 105 | 251 | 0 | 2961 | True | True | True |
| 0 | selective-sizing-pooled | 326 | 326 | 105 | 251 | 0 | 2961 | True | True | True |
| 25 | rank-first-daily | n/a | n/a | n/a | n/a | n/a | n/a | True | True | True |
| 25 | selective-sizing-rotating | 325 | 325 | 104 | 251 | 0 | 2961 | True | True | True |
| 25 | selective-sizing-pooled | 325 | 325 | 104 | 251 | 0 | 2961 | True | True | True |

The corrected panel still uses the static retained Industry label as the sector-cap proxy for all affected sessions (see limitations). All corrected arms fail the strict 25% drawdown ceiling; no promotion.

## Corrected Nifty 500 control parity

Parity method: fresh replay from retained data root with frozen ffaeec2d delivery capacity checkout first, worktree research bytecode next, main checkout as original evidence repo, and 3-notice amendment. Status: **VERIFIED_FRESH_REPLAY**.

| Extra bps | Profile | CAGR | Win rate | Max DD | Metrics match | NAV hash match | Fills hash match | Annual balances match |
|---:|---|---:|---:|---:|---|---|---|---|
| 0 | rank-first-daily | 13.712781% | 47.107438% | 26.962479% | True | True | True | True |
| 0 | legacy-selective-sizing | 14.832627% | 46.691450% | 26.185273% | True | True | True | True |
| 25 | rank-first-daily | 11.320561% | 45.115585% | 29.302664% | True | True | True | True |
| 25 | legacy-selective-sizing | 12.428267% | 44.709389% | 28.796714% | True | True | True | True |

### Fresh symmetric-panel control reconciliation

The fresh symmetric Nifty 500 Daily control is 14.5550% CAGR / 46.8852% win / 27.5747% DD, while the separately verified corrected 3-notice control is 13.7128% / 47.1074% / 26.9625% (delta +0.8422 pp CAGR).
The fresh symmetric Nifty 500 rotating Selective control is 14.9749% / 46.7159% / 27.0216% versus 14.8326% / 46.6914% / 26.1853% (delta +0.1423 pp CAGR).

The symmetric two-universe panel omits Nifty 500-only 3-notice, recovered-quote, custody-gap and related reconstructed corrections used in the corrected parity reference. The parity table above is the verification of the original corrected control; the fresh side-by-side comparison below uses one common reconstructed evidence path for both universes and is therefore exploratory. Differences are disclosed rather than hidden.

## Side-by-side results

CAGR is computed from the continuous curve over the actual window; 2026 is partial and shown separately in the annual table. Max DD is magnitude of the worst close-to-close peak decline. Recovery dates are peak / trough / recovery. Fees include modeled delivery charges and the +25 bps stress charge.

### NIFTY_500 · full period

Cost | Profile | Ending equity ₹ | Net CAGR | Win rate | Closed trips | Max DD | Recovery (peak→trough→recovery) | Mean invested | Fees ₹ | Turnover ₹ | Fills | 25% DD ceiling | Return band
|---:|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---|---|
| 0 | rank-first-daily | ₹5,074,812.95 | 14.55% | 46.89% | 1220 | 27.57% | 2018-01-23 / 2020-03-23 / 2020-11-23 (700 sessions peak->recovery; 168 trough->recovery) | 68.48% | ₹893,810.19 | ₹449,691,182.37 | 12707 | FAIL | below_target |
| 0 | selective-sizing-rotating | ₹5,301,710.26 | 14.97% | 46.72% | 1218 | 27.02% | 2018-01-23 / 2020-03-23 / 2020-11-23 (700 sessions peak->recovery; 168 trough->recovery) | 69.43% | ₹897,293.35 | ₹458,162,533.05 | 12587 | FAIL | below_target |
| 0 | selective-sizing-pooled | ₹5,555,719.15 | 15.43% | 46.13% | 1936 | 28.16% | 2024-07-31 / 2025-04-09 / not recovered by cutoff (peak->recovery n/a; trough->recovery n/a) | 73.56% | ₹1,312,506.10 | ₹994,305,359.27 | 6125 | FAIL | fallback |
| 25 | rank-first-daily | ₹3,887,461.76 | 12.03% | 45.59% | 1213 | 30.58% | 2018-01-23 / 2020-03-23 / 2021-01-01 (727 sessions peak->recovery; 195 trough->recovery) | 68.44% | ₹1,288,209.70 | ₹380,957,483.81 | 12714 | FAIL | below_target |
| 25 | selective-sizing-rotating | ₹4,160,326.04 | 12.67% | 45.90% | 1220 | 30.50% | 2018-01-23 / 2020-03-23 / 2021-01-01 (727 sessions peak->recovery; 195 trough->recovery) | 69.38% | ₹1,301,842.44 | ₹389,137,273.97 | 12564 | FAIL | below_target |
| 25 | selective-sizing-pooled | ₹3,321,693.84 | 10.56% | 43.51% | 1935 | 30.94% | 2018-01-23 / 2020-03-23 / 2020-12-01 (705 sessions peak->recovery; 173 trough->recovery) | 73.50% | ₹1,896,822.68 | ₹715,590,571.21 | 6126 | FAIL | below_target |

### NIFTY_500 · utilization (filled assets only)

Cost | Profile | First session close | First executable open | First close after open | Time to 95% | Mean invested | Closes 95–100% | Longest shortfall | Mean exposure of longest run | Longest-run causes
|---:|---|---:|---|---:|---|---:|---|---:|---:|---|
| 0 | rank-first-daily | 0.00% | 2015-01-02 · 19.75% | 2015-01-02 · 19.86% | 2015-01-19 · 13 sessions from start | 68.48% | 161/2961 (5.44%) | 2022-01-21 → 2023-05-05 · 317 sessions · min 36.37% · max shortfall 58.63 pp | 59.38% | n/a |
| 0 | selective-sizing-rotating | 0.00% | 2015-01-02 · 19.75% | 2015-01-02 · 19.86% | 2015-01-19 · 13 sessions from start | 69.43% | 174/2961 (5.88%) | 2018-02-02 → 2019-01-03 · 226 sessions · min 33.98% · max shortfall 61.02 pp | 55.50% | n/a |
| 0 | selective-sizing-pooled | 0.00% | 2015-01-02 · 80.03% | 2015-01-02 · 80.15% | 2015-01-12 · 8 sessions from start | 73.56% | 829/2961 (28.00%) | 2024-12-19 → 2025-03-25 · 67 sessions · min 33.57% · max shortfall 61.43 pp | 45.04% | weak_market_or_breadth_risk_reduction=63; cash_fee_buffer_or_whole_share_limit=2; issuer_sector_industry_cap=2 |
| 25 | rank-first-daily | 0.00% | 2015-01-02 · 19.75% | 2015-01-02 · 19.87% | 2015-01-19 · 13 sessions from start | 68.44% | 166/2961 (5.61%) | 2022-01-21 → 2023-05-05 · 317 sessions · min 36.62% · max shortfall 58.38 pp | 59.49% | n/a |
| 25 | selective-sizing-rotating | 0.00% | 2015-01-02 · 19.75% | 2015-01-02 · 19.87% | 2015-01-19 · 13 sessions from start | 69.38% | 177/2961 (5.98%) | 2018-02-02 → 2019-01-03 · 226 sessions · min 34.33% · max shortfall 60.67 pp | 55.33% | n/a |
| 25 | selective-sizing-pooled | 0.00% | 2015-01-02 · 80.11% | 2015-01-02 · 80.23% | 2015-01-12 · 8 sessions from start | 73.50% | 827/2961 (27.93%) | 2024-12-19 → 2025-03-25 · 67 sessions · min 33.40% · max shortfall 61.60 pp | 44.89% | weak_market_or_breadth_risk_reduction=63; cash_fee_buffer_or_whole_share_limit=2; issuer_sector_industry_cap=2 |

Pooled shortfall causes across all closes below 95%: selective-sizing-pooled@0: weak_market_or_breadth_risk_reduction=1122; issuer_sector_industry_cap=589; cash_fee_buffer_or_whole_share_limit=355; mark_move_or_target_timing=43; insufficient_eligible_names=22; initial_cash_start=1; selective-sizing-pooled@25: weak_market_or_breadth_risk_reduction=1123; issuer_sector_industry_cap=581; cash_fee_buffer_or_whole_share_limit=363; mark_move_or_target_timing=44; insufficient_eligible_names=22; initial_cash_start=1. Attribution is a primary-cause waterfall and does not count unfilled reservations as invested.

### NIFTY_500 · Selective Sizing trigger audit

Cost | Profile | Warm-up sessions | Eligible sessions | Eligible during warm-up | Trigger invoked reviews | Target changed sessions | First eligible | First classified | Reviews match sessions | Trigger applied on eligible dates | Changed only eligible
|---:|---|---:|---:|---:|---:|---:|---|---|---|---|---|
| 0 | selective-sizing-rotating | 251 | 346 | 0 | 346 | 78 | 2016-09-20 | 2016-01-06 | True | True | True |
| 0 | selective-sizing-pooled | 251 | 346 | 0 | 346 | 78 | 2016-09-20 | 2016-01-06 | True | True | True |
| 25 | selective-sizing-rotating | 251 | 347 | 0 | 347 | 78 | 2016-09-20 | 2016-01-06 | True | True | True |
| 25 | selective-sizing-pooled | 251 | 347 | 0 | 347 | 78 | 2016-09-20 | 2016-01-06 | True | True | True |

### NIFTY_200 · full period

Cost | Profile | Ending equity ₹ | Net CAGR | Win rate | Closed trips | Max DD | Recovery (peak→trough→recovery) | Mean invested | Fees ₹ | Turnover ₹ | Fills | 25% DD ceiling | Return band
|---:|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---|---|
| 0 | rank-first-daily | ₹2,903,591.23 | 9.33% | 45.25% | 1063 | 36.02% | 2018-01-23 / 2020-03-23 / 2021-02-25 (765 sessions peak->recovery; 233 trough->recovery) | 69.51% | ₹645,783.99 | ₹267,917,939.00 | 11793 | FAIL | below_target |
| 0 | selective-sizing-rotating | ₹3,089,048.83 | 9.89% | 45.33% | 1061 | 37.87% | 2018-01-23 / 2020-03-23 / 2021-03-02 (768 sessions peak->recovery; 236 trough->recovery) | 70.62% | ₹648,216.26 | ₹271,239,862.93 | 11757 | FAIL | below_target |
| 0 | selective-sizing-pooled | ₹2,923,701.15 | 9.39% | 45.91% | 1734 | 38.74% | 2018-01-23 / 2020-03-23 / 2021-03-03 (769 sessions peak->recovery; 237 trough->recovery) | 74.38% | ₹730,786.12 | ₹480,212,280.99 | 5841 | FAIL | below_target |
| 25 | rank-first-daily | ₹2,304,469.41 | 7.23% | 43.46% | 1063 | 38.88% | 2018-01-23 / 2020-03-23 / 2021-03-03 (769 sessions peak->recovery; 237 trough->recovery) | 69.37% | ₹888,858.19 | ₹232,451,085.14 | 11780 | FAIL | below_target |
| 25 | selective-sizing-rotating | ₹2,336,834.78 | 7.36% | 42.16% | 1058 | 41.07% | 2018-01-23 / 2020-03-23 / 2021-04-06 (790 sessions peak->recovery; 258 trough->recovery) | 70.52% | ₹879,230.16 | ₹229,286,748.96 | 11766 | FAIL | below_target |
| 25 | selective-sizing-pooled | ₹1,792,046.23 | 5.00% | 42.48% | 1728 | 48.36% | 2015-01-29 / 2020-03-23 / 2022-01-13 (1723 sessions peak->recovery; 451 trough->recovery) | 74.34% | ₹1,058,972.54 | ₹365,195,899.15 | 5855 | FAIL | below_target |

### NIFTY_200 · utilization (filled assets only)

Cost | Profile | First session close | First executable open | First close after open | Time to 95% | Mean invested | Closes 95–100% | Longest shortfall | Mean exposure of longest run | Longest-run causes
|---:|---|---:|---|---:|---|---:|---|---:|---:|---|
| 0 | rank-first-daily | 0.00% | 2015-01-02 · 19.77% | 2015-01-02 · 19.87% | 2015-02-04 · 24 sessions from start | 69.51% | 187/2961 (6.32%) | 2024-10-07 → 2025-06-06 · 166 sessions · min 38.16% · max shortfall 56.84 pp | 56.13% | n/a |
| 0 | selective-sizing-rotating | 0.00% | 2015-01-02 · 19.77% | 2015-01-02 · 19.87% | 2015-02-04 · 24 sessions from start | 70.62% | 204/2961 (6.89%) | 2024-10-07 → 2025-06-06 · 166 sessions · min 37.84% · max shortfall 57.16 pp | 56.30% | n/a |
| 0 | selective-sizing-pooled | 0.00% | 2015-01-02 · 79.99% | 2015-01-02 · 80.09% | 2015-01-19 · 13 sessions from start | 74.38% | 956/2961 (32.29%) | 2024-12-19 → 2025-03-26 · 68 sessions · min 34.14% · max shortfall 60.86 pp | 46.48% | weak_market_or_breadth_risk_reduction=64; issuer_sector_industry_cap=4 |
| 25 | rank-first-daily | 0.00% | 2015-01-02 · 19.77% | 2015-01-02 · 19.87% | 2015-02-04 · 24 sessions from start | 69.37% | 174/2961 (5.88%) | 2024-09-24 → 2025-06-06 · 174 sessions · min 37.25% · max shortfall 57.75 pp | 56.78% | n/a |
| 25 | selective-sizing-rotating | 0.00% | 2015-01-02 · 19.77% | 2015-01-02 · 19.87% | 2015-02-04 · 24 sessions from start | 70.52% | 199/2961 (6.72%) | 2024-08-23 → 2025-06-06 · 196 sessions · min 36.99% · max shortfall 58.01 pp | 59.91% | n/a |
| 25 | selective-sizing-pooled | 0.00% | 2015-01-02 · 80.07% | 2015-01-02 · 80.17% | 2015-01-19 · 13 sessions from start | 74.34% | 942/2961 (31.81%) | 2018-05-15 → 2018-08-29 · 75 sessions · min 41.92% · max shortfall 53.08 pp | 57.64% | weak_market_or_breadth_risk_reduction=54; issuer_sector_industry_cap=17; cash_fee_buffer_or_whole_share_limit=3; mark_move_or_target_timing=1 |

Pooled shortfall causes across all closes below 95%: selective-sizing-pooled@0: weak_market_or_breadth_risk_reduction=1022; issuer_sector_industry_cap=537; cash_fee_buffer_or_whole_share_limit=339; insufficient_eligible_names=70; mark_move_or_target_timing=34; opening_liquidity_or_price_limit_partial_fill=2; initial_cash_start=1; selective-sizing-pooled@25: weak_market_or_breadth_risk_reduction=1021; issuer_sector_industry_cap=535; cash_fee_buffer_or_whole_share_limit=341; insufficient_eligible_names=70; mark_move_or_target_timing=50; initial_cash_start=1; opening_liquidity_or_price_limit_partial_fill=1. Attribution is a primary-cause waterfall and does not count unfilled reservations as invested.

### NIFTY_200 · Selective Sizing trigger audit

Cost | Profile | Warm-up sessions | Eligible sessions | Eligible during warm-up | Trigger invoked reviews | Target changed sessions | First eligible | First classified | Reviews match sessions | Trigger applied on eligible dates | Changed only eligible
|---:|---|---:|---:|---:|---:|---:|---|---|---|---|---|
| 0 | selective-sizing-rotating | 251 | 401 | 0 | 401 | 82 | 2016-05-04 | 2016-01-06 | True | True | True |
| 0 | selective-sizing-pooled | 251 | 401 | 0 | 401 | 82 | 2016-05-04 | 2016-01-06 | True | True | True |
| 25 | selective-sizing-rotating | 251 | 404 | 0 | 404 | 83 | 2016-05-04 | 2016-01-06 | True | True | True |
| 25 | selective-sizing-pooled | 251 | 404 | 0 | 404 | 83 | 2016-05-04 | 2016-01-06 | True | True | True |

## Comparisons and gates

Unrounded differences; the parent PRD practical-tie tolerance is 1 percentage point. Positive drawdown improvement means a smaller drawdown than the control. `PASS`/`FAIL` applies the strict 25% drawdown ceiling to the candidate.

Universe | Extra bps | Comparison | CAGR delta | Win-rate delta | Drawdown improvement | 25% DD ceiling | Return band
|---|---:|---|---:|---:|---:|---|---|
| NIFTY_500 | 0 | pooled vs rotating Selective | +0.45 pp (tie) | -0.59 pp (tie) | -1.14 pp (regresses) | FAIL | fallback |
| NIFTY_500 | 0 | pooled vs Rank-First Daily | +0.87 pp (tie) | -0.76 pp (tie) | -0.58 pp (tie) | FAIL | fallback |
| NIFTY_500 | 25 | pooled vs rotating Selective | -2.10 pp (regresses) | -2.39 pp (regresses) | -0.45 pp (tie) | FAIL | below_target |
| NIFTY_500 | 25 | pooled vs Rank-First Daily | -1.46 pp (regresses) | -2.08 pp (regresses) | -0.37 pp (tie) | FAIL | below_target |
| NIFTY_200 | 0 | pooled vs rotating Selective | -0.50 pp (tie) | +0.57 pp (tie) | -0.87 pp (tie) | FAIL | below_target |
| NIFTY_200 | 0 | pooled vs Rank-First Daily | +0.06 pp (tie) | +0.66 pp (tie) | -2.72 pp (regresses) | FAIL | below_target |
| NIFTY_200 | 25 | pooled vs rotating Selective | -2.36 pp (regresses) | +0.32 pp (tie) | -7.28 pp (regresses) | FAIL | below_target |
| NIFTY_200 | 25 | pooled vs Rank-First Daily | -2.23 pp (regresses) | -0.99 pp (tie) | -9.47 pp (regresses) | FAIL | below_target |

### Nifty 500 versus Nifty 200 under the same arm

Descriptive only: neither universe is declared a winner. Nifty 500 minus Nifty 200 (positive means Nifty 500 higher; drawdown improvement means smaller maximum decline on Nifty 500) is reconstructed exploratory arithmetic, not a definitive universe ranking; membership evidence coverage differs and both universes remain incomplete.

Extra bps | Arm | CAGR (500 vs 200) | CAGR delta | Win rate (500 vs 200) | Win delta | Max DD (500 vs 200) | Drawdown improvement
|---:|---|---:|---:|---:|---:|---:|---:|
| 0 | rank-first-daily | 14.55% vs 9.33% | +5.23 pp (improves) | 46.89% vs 45.25% | +1.64 pp (improves) | 27.57% vs 36.02% | +8.44 pp (improves) |
| 0 | selective-sizing-rotating | 14.97% vs 9.89% | +5.08 pp (improves) | 46.72% vs 45.33% | +1.38 pp (improves) | 27.02% vs 37.87% | +10.85 pp (improves) |
| 0 | selective-sizing-pooled | 15.43% vs 9.39% | +6.04 pp (improves) | 46.13% vs 45.91% | +0.22 pp (tie) | 28.16% vs 38.74% | +10.58 pp (improves) |
| 25 | rank-first-daily | 12.03% vs 7.23% | +4.80 pp (improves) | 45.59% vs 43.46% | +2.13 pp (improves) | 30.58% vs 38.88% | +8.31 pp (improves) |
| 25 | selective-sizing-rotating | 12.67% vs 7.36% | +5.31 pp (improves) | 45.90% vs 42.16% | +3.75 pp (improves) | 30.50% vs 41.07% | +10.58 pp (improves) |
| 25 | selective-sizing-pooled | 10.56% vs 5.00% | +5.56 pp (improves) | 43.51% vs 42.48% | +1.04 pp (improves) | 30.94% vs 48.36% | +17.41 pp (improves) |

## Comparison periods and complete-year counts

Period returns compound the matching calendar-year returns without restarting the account; 2016–2025 excluding 2021 is a sensitivity check. Complete years are 2015–2025; 2026 is partial.

Universe | Cost | Profile | 2016–20 ann. | 2021–25 ann. | 2016–25 ann. | 2016–25 ex-2021 ann. | 2026 partial | Positive complete years | Years >1% / >2% / >5% (2016–25)
|---|---:|---|---:|---:|---:|---:|---:|---:|---|
| NIFTY_500 | 0 | rank-first-daily | 9.27% | 23.92% | 16.36% | 12.16% | 9.91% | 10/11 | 6 / 5 / 5 |
| NIFTY_500 | 0 | selective-sizing-rotating | 9.23% | 25.09% | 16.90% | 12.47% | 9.71% | 9/11 | 8 / 7 / 5 |
| NIFTY_500 | 0 | selective-sizing-pooled | 12.94% | 23.25% | 17.98% | 14.45% | 7.63% | 6/11 | 5 / 5 / 5 |
| NIFTY_500 | 25 | rank-first-daily | 7.29% | 20.60% | 13.75% | 9.79% | 7.42% | 5/11 | 5 / 5 / 5 |
| NIFTY_500 | 25 | selective-sizing-rotating | 6.93% | 22.49% | 14.44% | 10.17% | 8.19% | 7/11 | 5 / 5 / 5 |
| NIFTY_500 | 25 | selective-sizing-pooled | 8.53% | 17.37% | 12.87% | 9.44% | 3.73% | 5/11 | 5 / 5 / 4 |
| NIFTY_200 | 0 | rank-first-daily | 2.50% | 22.07% | 11.86% | 8.69% | 4.82% | 6/11 | 6 / 6 / 5 |
| NIFTY_200 | 0 | selective-sizing-rotating | 1.85% | 23.90% | 12.34% | 8.59% | 6.86% | 7/11 | 7 / 6 / 6 |
| NIFTY_200 | 0 | selective-sizing-pooled | 0.97% | 23.35% | 11.60% | 7.39% | 16.01% | 7/11 | 7 / 7 / 6 |
| NIFTY_200 | 25 | rank-first-daily | 0.50% | 19.84% | 9.75% | 6.62% | 2.83% | 6/11 | 6 / 6 / 5 |
| NIFTY_200 | 25 | selective-sizing-rotating | -0.42% | 20.79% | 9.67% | 5.97% | 5.00% | 6/11 | 6 / 6 / 5 |
| NIFTY_200 | 25 | selective-sizing-pooled | -2.95% | 18.14% | 7.08% | 2.91% | 11.80% | 6/11 | 6 / 6 / 4 |

## Annual returns

### NIFTY_500 · annual net returns side by side

Year | RFD 0 | Rotating 0 | Pooled 0 | RFD +25 | Rotating +25 | Pooled +25
|---|---:|---:|---:|---:|---:|---:|
2015 | 1.44% | 1.44% | -1.22% | -0.23% | -0.23% | -4.54%
2016 | 1.57% | -0.72% | 0.46% | -0.48% | -2.77% | -4.09%
2017 | 34.66% | 36.07% | 47.07% | 32.08% | 32.62% | 41.16%
2018 | -9.71% | -12.55% | -8.17% | -11.95% | -14.15% | -11.20%
2019 | 0.31% | 1.12% | -2.64% | -1.35% | -1.47% | -6.05%
2020 | 25.77% | 30.17% | 39.09% | 24.55% | 28.18% | 33.31%
2021 | 61.99% | 65.41% | 55.08% | 56.51% | 61.21% | 49.01%
2022 | 0.66% | 2.04% | -1.80% | -1.70% | 0.05% | -7.57%
2023 | 61.25% | 59.59% | 71.25% | 57.24% | 56.50% | 63.07%
2024 | 10.43% | 11.40% | 9.90% | 7.34% | 8.43% | 4.10%
2025 | 0.64% | 2.09% | -0.76% | -1.76% | 0.73% | -4.72%
2026 | 9.91%* | 9.71%* | 7.63%* | 7.42%* | 8.19%* | 3.73%*

`*` marks partial calendar year 2026 through 14 December 2026.

### NIFTY_200 · annual net returns side by side

Year | RFD 0 | Rotating 0 | Pooled 0 | RFD +25 | Rotating +25 | Pooled +25
|---|---:|---:|---:|---:|---:|---:|
2015 | -9.68% | -9.68% | -15.93% | -11.60% | -11.60% | -19.11%
2016 | -0.30% | -1.34% | -2.13% | -2.24% | -3.04% | -6.23%
2017 | 27.27% | 27.62% | 24.13% | 25.04% | 24.54% | 19.46%
2018 | -14.34% | -16.16% | -17.27% | -16.05% | -18.40% | -20.20%
2019 | -6.96% | -7.27% | -5.78% | -9.07% | -9.57% | -9.57%
2020 | 11.86% | 11.96% | 10.85% | 9.89% | 9.89% | 6.53%
2021 | 44.81% | 52.42% | 57.79% | 42.39% | 49.38% | 53.08%
2022 | 4.87% | 5.14% | 6.19% | 2.68% | 2.10% | 2.32%
2023 | 55.99% | 55.09% | 52.58% | 52.58% | 50.50% | 44.59%
2024 | 14.80% | 15.43% | 7.59% | 13.17% | 13.68% | 3.53%
2025 | -0.31% | 1.79% | 3.83% | -2.07% | -1.47% | -1.85%
2026 | 4.82%* | 6.86%* | 16.01%* | 2.83%* | 5.00%* | 11.80%*

`*` marks partial calendar year 2026 through 14 December 2026.

## Monthly returns

The complete monthly side-by-side tables are in the report appendix below and in `selective_sizing_pooled_comparison_v1_monthly.csv`.

### NIFTY_500 · monthly net returns side by side

Month | RFD 0 | Rotating 0 | Pooled 0 | RFD +25 | Rotating +25 | Pooled +25
|---|---:|---:|---:|---:|---:|---:|
2015-01 | 8.46% | 8.46% | 7.20% | 8.22% | 8.22% | 6.66%
2015-02 | -0.55% | -0.55% | -1.45% | -0.69% | -0.69% | -1.76%
2015-03 | 3.55% | 3.55% | 2.91% | 3.45% | 3.45% | 2.55%
2015-04 | -5.74% | -5.74% | -7.00% | -5.94% | -5.94% | -7.19%
2015-05 | 1.82% | 1.82% | 2.63% | 1.78% | 1.78% | 2.50%
2015-06 | -1.93% | -1.93% | -1.86% | -1.96% | -1.96% | -1.91%
2015-07 | 7.73% | 7.73% | 6.47% | 7.35% | 7.35% | 5.86%
2015-08 | -3.87% | -3.87% | -2.09% | -3.96% | -3.96% | -2.48%
2015-09 | -0.42% | -0.42% | -0.61% | -0.42% | -0.42% | -0.64%
2015-10 | -3.85% | -3.85% | -5.05% | -4.03% | -4.03% | -5.37%
2015-11 | -0.78% | -0.78% | -0.44% | -0.82% | -0.82% | -0.68%
2015-12 | -1.94% | -1.94% | -0.96% | -2.14% | -2.14% | -1.26%
2016-01 | -6.21% | -6.21% | -5.43% | -6.35% | -6.35% | -5.67%
2016-02 | -4.77% | -4.77% | -5.67% | -4.88% | -4.88% | -5.90%
2016-03 | 4.40% | 4.40% | 4.68% | 4.20% | 4.20% | 4.34%
2016-04 | 0.15% | 0.15% | -0.97% | 0.03% | 0.03% | -1.31%
2016-05 | 0.05% | 0.05% | 0.51% | -0.07% | -0.07% | -0.01%
2016-06 | -1.14% | -1.14% | -0.09% | -1.47% | -1.47% | -0.72%
2016-07 | 5.39% | 5.39% | 7.77% | 5.13% | 5.13% | 6.89%
2016-08 | 8.56% | 8.56% | 6.44% | 8.33% | 8.33% | 6.09%
2016-09 | 0.52% | 0.52% | -2.09% | 0.39% | 0.39% | -2.58%
2016-10 | 3.13% | 3.13% | 5.69% | 2.96% | 2.96% | 5.42%
2016-11 | -3.62% | -4.99% | -5.57% | -3.79% | -5.20% | -5.86%
2016-12 | -3.80% | -4.61% | -3.48% | -3.88% | -4.70% | -3.60%
2017-01 | 8.40% | 8.48% | 9.05% | 8.15% | 8.23% | 8.40%
2017-02 | 5.36% | 5.34% | 6.15% | 5.18% | 5.16% | 5.72%
2017-03 | 4.22% | 4.30% | 4.62% | 4.19% | 4.18% | 4.51%
2017-04 | 3.18% | 2.99% | 1.75% | 2.78% | 2.78% | 1.43%
2017-05 | -3.90% | -3.67% | -3.31% | -4.17% | -4.00% | -3.70%
2017-06 | -4.18% | -3.57% | -1.73% | -4.31% | -3.66% | -1.80%
2017-07 | 2.53% | 2.53% | 6.70% | 2.31% | 2.29% | 6.18%
2017-08 | -4.24% | -5.06% | -2.83% | -4.33% | -5.33% | -3.50%
2017-09 | 1.71% | 1.96% | 1.48% | 1.43% | 1.84% | 0.99%
2017-10 | 8.56% | 10.60% | 10.02% | 8.38% | 10.44% | 9.71%
2017-11 | 5.61% | 5.35% | 7.78% | 5.54% | 4.88% | 7.72%
2017-12 | 3.99% | 3.20% | 0.68% | 4.15% | 3.00% | 0.48%
2018-01 | 3.44% | 3.34% | 3.09% | 3.22% | 3.30% | 2.62%
2018-02 | -4.51% | -7.13% | -3.50% | -4.67% | -7.14% | -3.63%
2018-03 | -1.79% | -1.70% | -2.47% | -1.84% | -1.74% | -2.53%
2018-04 | 5.67% | 5.50% | 6.54% | 5.52% | 5.33% | 6.22%
2018-05 | -1.27% | -1.29% | -1.69% | -1.43% | -1.54% | -1.96%
2018-06 | -2.45% | -2.43% | -2.59% | -2.46% | -2.45% | -2.67%
2018-07 | 1.98% | 1.98% | 2.79% | 1.99% | 1.99% | 2.54%
2018-08 | 2.75% | 2.58% | 3.61% | 1.81% | 1.82% | 2.92%
2018-09 | -5.92% | -5.80% | -6.19% | -6.11% | -6.05% | -6.47%
2018-10 | -3.09% | -3.15% | -4.16% | -3.22% | -3.07% | -4.04%
2018-11 | -0.57% | -0.61% | 0.13% | -0.77% | -0.77% | -0.44%
2018-12 | -3.71% | -3.81% | -3.25% | -4.02% | -4.06% | -3.62%
2019-01 | -0.82% | -0.76% | -3.11% | -0.94% | -1.21% | -3.51%
2019-02 | 0.25% | 0.24% | 0.24% | 0.22% | 0.22% | 0.21%
2019-03 | 3.18% | 3.17% | 3.78% | 2.94% | 2.94% | 3.23%
2019-04 | 0.63% | 0.69% | -0.34% | 0.60% | 0.25% | -0.73%
2019-05 | -1.61% | -1.32% | -0.68% | -1.74% | -1.62% | -0.92%
2019-06 | -0.91% | -0.66% | -0.66% | -0.91% | -0.95% | -1.12%
2019-07 | -3.88% | -3.90% | -3.67% | -4.00% | -4.02% | -3.78%
2019-08 | 1.35% | 1.35% | 1.98% | 1.27% | 1.30% | 2.01%
2019-09 | 1.59% | 1.67% | 1.19% | 1.40% | 1.42% | 0.79%
2019-10 | 4.22% | 4.55% | 4.69% | 3.93% | 4.40% | 4.25%
2019-11 | -3.63% | -3.84% | -4.81% | -3.87% | -3.94% | -5.14%
2019-12 | 0.27% | 0.27% | -0.83% | 0.06% | 0.07% | -1.08%
2020-01 | 5.79% | 5.82% | 5.79% | 5.66% | 5.62% | 5.61%
2020-02 | -1.77% | -0.73% | -0.27% | -1.98% | -0.84% | -0.63%
2020-03 | -12.95% | -11.10% | -9.84% | -12.92% | -11.29% | -10.12%
2020-04 | 4.34% | 4.32% | 5.47% | 4.13% | 4.21% | 5.15%
2020-05 | -1.19% | -1.19% | -1.75% | -1.18% | -1.21% | -2.04%
2020-06 | 1.99% | 2.02% | 1.22% | 2.23% | 2.24% | 0.65%
2020-07 | 8.08% | 8.06% | 7.03% | 8.12% | 8.00% | 6.59%
2020-08 | 1.95% | 1.91% | 3.79% | 1.75% | 1.71% | 3.32%
2020-09 | 6.83% | 6.80% | 8.12% | 6.41% | 6.46% | 7.74%
2020-10 | -1.16% | -0.96% | 0.87% | -1.33% | -1.21% | 0.45%
2020-11 | 10.08% | 10.11% | 10.80% | 9.99% | 9.96% | 10.43%
2020-12 | 3.24% | 3.36% | 3.86% | 3.34% | 3.17% | 3.58%
2021-01 | -0.79% | -0.90% | 0.09% | -1.01% | -1.02% | 0.02%
2021-02 | 18.07% | 17.76% | 17.16% | 17.67% | 17.71% | 16.97%
2021-03 | 5.58% | 5.43% | -0.22% | 5.51% | 5.13% | -0.85%
2021-04 | 5.59% | 6.74% | 9.48% | 4.80% | 6.52% | 8.96%
2021-05 | 6.06% | 6.97% | 8.68% | 5.26% | 6.77% | 8.45%
2021-06 | -5.59% | -5.49% | -5.57% | -5.81% | -5.51% | -5.82%
2021-07 | 3.40% | 3.52% | 6.15% | 3.31% | 3.41% | 5.86%
2021-08 | -0.00% | 0.03% | -1.91% | -0.19% | -0.23% | -2.12%
2021-09 | 6.74% | 6.79% | 3.84% | 6.46% | 6.46% | 3.19%
2021-10 | -2.62% | -2.69% | -3.17% | -2.88% | -2.80% | -3.81%
2021-11 | 9.53% | 10.05% | 7.41% | 9.34% | 9.30% | 7.08%
2021-12 | 5.24% | 5.19% | 4.88% | 5.15% | 4.95% | 4.80%
2022-01 | 1.55% | 1.47% | 2.93% | 1.31% | 1.63% | 2.62%
2022-02 | -5.18% | -4.60% | -3.74% | -5.39% | -4.87% | -3.93%
2022-03 | 6.26% | 6.31% | 6.75% | 6.21% | 6.08% | 6.47%
2022-04 | -0.92% | -0.95% | -0.18% | -1.15% | -1.16% | -0.66%
2022-05 | -7.93% | -7.94% | -6.90% | -7.93% | -8.01% | -7.07%
2022-06 | -2.44% | -2.41% | -2.81% | -2.43% | -2.41% | -2.98%
2022-07 | 6.99% | 7.69% | 9.09% | 6.83% | 7.43% | 8.51%
2022-08 | 6.80% | 6.56% | 5.54% | 6.44% | 6.35% | 5.02%
2022-09 | -2.79% | -2.90% | -2.87% | -3.15% | -3.09% | -4.01%
2022-10 | 1.72% | 2.22% | 1.36% | 1.53% | 1.81% | 0.28%
2022-11 | 0.59% | 0.88% | -1.32% | 0.30% | 0.54% | -1.88%
2022-12 | -2.76% | -3.04% | -8.10% | -3.02% | -2.99% | -8.66%
2023-01 | -3.77% | -4.68% | -4.82% | -3.85% | -4.67% | -5.16%
2023-02 | -4.54% | -4.53% | -3.35% | -4.66% | -4.59% | -3.43%
2023-03 | 1.39% | 1.36% | 1.66% | 1.32% | 1.28% | 1.57%
2023-04 | 7.89% | 7.88% | 7.78% | 7.67% | 7.67% | 7.41%
2023-05 | -0.57% | -0.64% | 0.61% | -0.83% | -0.80% | 0.09%
2023-06 | 5.23% | 5.25% | 5.33% | 4.81% | 4.85% | 4.61%
2023-07 | 11.12% | 11.10% | 10.78% | 10.82% | 10.90% | 10.14%
2023-08 | 14.16% | 13.98% | 14.46% | 13.70% | 13.85% | 14.07%
2023-09 | 4.84% | 4.89% | 6.42% | 4.59% | 4.58% | 5.82%
2023-10 | 1.61% | 1.58% | 2.25% | 1.50% | 1.45% | 1.44%
2023-11 | 9.51% | 9.69% | 11.64% | 9.24% | 9.43% | 11.29%
2023-12 | 3.64% | 3.63% | 4.09% | 3.55% | 3.50% | 3.86%
2024-01 | 12.86% | 12.89% | 15.20% | 12.71% | 12.70% | 14.73%
2024-02 | -0.65% | -1.12% | -2.52% | -1.46% | -1.18% | -3.03%
2024-03 | -6.44% | -6.52% | -9.40% | -6.84% | -7.00% | -9.75%
2024-04 | 5.80% | 6.19% | 8.28% | 5.56% | 5.95% | 7.90%
2024-05 | -1.18% | -1.19% | -1.79% | -1.28% | -1.35% | -2.01%
2024-06 | -1.11% | -0.53% | 2.92% | -1.28% | -0.67% | 2.24%
2024-07 | 8.69% | 8.81% | 10.75% | 8.34% | 8.44% | 9.83%
2024-08 | -1.85% | -1.66% | -4.08% | -2.27% | -2.09% | -5.20%
2024-09 | -2.39% | -2.37% | -2.99% | -2.40% | -2.54% | -3.13%
2024-10 | -2.69% | -2.64% | -3.60% | -2.67% | -2.78% | -3.89%
2024-11 | -0.81% | -0.81% | -0.79% | -0.79% | -0.87% | -0.89%
2024-12 | 1.30% | 1.40% | 0.15% | 1.08% | 1.10% | -0.18%
2025-01 | -6.08% | -6.12% | -7.45% | -6.01% | -6.12% | -7.64%
2025-02 | -7.01% | -7.01% | -7.68% | -7.14% | -7.11% | -7.79%
2025-03 | 4.95% | 4.92% | 5.72% | 4.78% | 4.72% | 5.36%
2025-04 | -1.67% | 0.40% | -3.81% | -1.90% | 0.17% | -4.61%
2025-05 | 5.86% | 6.13% | 7.05% | 5.68% | 5.73% | 6.34%
2025-06 | 4.18% | 3.94% | 7.08% | 3.75% | 3.67% | 6.54%
2025-07 | -5.97% | -6.62% | -8.31% | -6.19% | -6.74% | -8.57%
2025-08 | -0.69% | -0.77% | -0.63% | -0.72% | -0.84% | -0.72%
2025-09 | 0.33% | 0.29% | 1.52% | 0.08% | 0.16% | 1.21%
2025-10 | 3.42% | 3.29% | 2.68% | 3.18% | 3.17% | 2.18%
2025-11 | 1.65% | 2.02% | 2.59% | 1.12% | 2.34% | 2.40%
2025-12 | 2.80% | 2.76% | 2.25% | 2.69% | 2.73% | 2.23%
2026-01 | -3.44% | -3.55% | -4.09% | -3.68% | -3.83% | -4.46%
2026-02 | -0.28% | -0.30% | -1.01% | -0.52% | -0.52% | -1.60%
2026-03 | -4.15% | -4.14% | -5.93% | -4.23% | -4.24% | -6.08%
2026-04 | 7.62% | 7.56% | 9.47% | 7.35% | 7.35% | 8.97%
2026-05 | 1.33% | 1.31% | 1.65% | 1.21% | 1.56% | 1.58%
2026-06 | -0.82% | -0.66% | -0.90% | -0.99% | -0.93% | -1.42%
2026-07 | -3.64% | -3.74% | -3.05% | -4.20% | -3.95% | -3.65%
2026-08 | 2.72% | 2.38% | 1.92% | 2.32% | 2.35% | 1.69%
2026-09 | -0.02% | 0.32% | 0.18% | -0.11% | 0.22% | -0.02%
2026-10 | -0.11% | -0.19% | -0.91% | -0.11% | -0.19% | -1.00%
2026-11 | 8.18% | 8.17% | 8.94% | 8.04% | 8.02% | 8.78%
2026-12 | 2.96% | 3.00% | 2.27% | 2.96% | 2.95% | 2.07%

December 2026 is partial (through 14 December 2026).

### NIFTY_200 · monthly net returns side by side

Month | RFD 0 | Rotating 0 | Pooled 0 | RFD +25 | Rotating +25 | Pooled +25
|---|---:|---:|---:|---:|---:|---:|
2015-01 | 9.73% | 9.73% | 8.40% | 9.44% | 9.44% | 7.60%
2015-02 | -2.24% | -2.24% | -3.11% | -2.37% | -2.37% | -3.50%
2015-03 | -0.13% | -0.13% | 0.33% | -0.32% | -0.32% | -0.05%
2015-04 | -3.74% | -3.74% | -6.18% | -3.95% | -3.95% | -6.42%
2015-05 | 1.35% | 1.35% | 1.23% | 1.32% | 1.32% | 1.17%
2015-06 | -4.36% | -4.36% | -6.94% | -4.47% | -4.47% | -7.09%
2015-07 | 0.32% | 0.32% | 0.55% | 0.06% | 0.06% | -0.10%
2015-08 | -4.80% | -4.80% | -4.02% | -5.21% | -5.21% | -4.36%
2015-09 | -1.07% | -1.07% | -0.59% | -1.08% | -1.08% | -0.70%
2015-10 | -2.03% | -2.03% | -3.13% | -2.26% | -2.26% | -3.33%
2015-11 | -0.85% | -0.85% | -0.93% | -0.99% | -0.99% | -1.16%
2015-12 | -1.53% | -1.53% | -1.95% | -1.67% | -1.67% | -2.27%
2016-01 | -2.98% | -2.98% | -2.89% | -3.14% | -3.14% | -3.12%
2016-02 | -3.62% | -3.62% | -3.48% | -3.73% | -3.73% | -3.70%
2016-03 | 4.88% | 4.88% | 4.77% | 4.70% | 4.70% | 4.40%
2016-04 | -0.10% | -0.10% | -1.92% | -0.23% | -0.23% | -2.22%
2016-05 | -0.13% | -0.13% | 1.46% | -0.35% | -0.35% | 1.01%
2016-06 | -0.35% | -0.35% | -0.29% | -0.66% | -0.66% | -0.79%
2016-07 | 3.09% | 3.09% | 3.82% | 2.86% | 2.86% | 3.37%
2016-08 | 2.14% | 2.14% | 1.88% | 2.01% | 2.01% | 1.43%
2016-09 | -1.98% | -1.98% | -3.70% | -2.05% | -2.05% | -4.08%
2016-10 | 2.42% | 2.59% | 2.79% | 2.14% | 2.52% | 2.47%
2016-11 | -1.32% | -2.44% | -1.83% | -1.42% | -2.63% | -2.36%
2016-12 | -1.97% | -2.05% | -2.28% | -2.02% | -1.99% | -2.36%
2017-01 | 9.10% | 9.08% | 10.06% | 8.89% | 8.88% | 9.68%
2017-02 | 3.73% | 3.73% | 3.04% | 3.72% | 3.71% | 2.76%
2017-03 | 2.88% | 2.88% | 3.34% | 2.96% | 2.97% | 3.08%
2017-04 | -1.22% | -1.22% | -1.20% | -1.34% | -1.40% | -1.50%
2017-05 | -2.97% | -2.97% | -6.64% | -3.74% | -3.77% | -7.19%
2017-06 | -2.79% | -2.78% | -2.02% | -3.01% | -3.01% | -2.23%
2017-07 | 6.92% | 6.91% | 6.82% | 6.94% | 6.93% | 6.42%
2017-08 | -2.50% | -2.82% | -3.52% | -2.70% | -3.03% | -4.19%
2017-09 | -1.79% | -2.26% | -4.08% | -2.03% | -2.47% | -4.52%
2017-10 | 5.90% | 6.65% | 6.88% | 5.74% | 7.03% | 7.08%
2017-11 | 4.01% | 4.47% | 5.62% | 4.38% | 3.68% | 5.26%
2017-12 | 4.03% | 3.99% | 5.01% | 3.77% | 3.70% | 4.85%
2018-01 | 3.42% | 3.53% | 4.22% | 3.38% | 3.19% | 3.78%
2018-02 | -5.11% | -6.11% | -6.07% | -5.10% | -6.42% | -6.10%
2018-03 | -2.20% | -2.17% | -1.79% | -2.24% | -2.29% | -1.74%
2018-04 | 5.70% | 5.44% | 5.56% | 5.54% | 5.17% | 5.12%
2018-05 | -3.92% | -3.79% | -5.15% | -4.01% | -4.10% | -5.44%
2018-06 | -2.80% | -2.80% | -3.00% | -2.85% | -2.84% | -3.06%
2018-07 | 1.73% | 1.71% | 2.50% | 1.62% | 1.57% | 2.48%
2018-08 | 1.79% | 1.33% | 2.22% | 1.00% | 0.99% | 1.08%
2018-09 | -5.66% | -6.30% | -7.47% | -5.82% | -6.51% | -7.49%
2018-10 | -3.06% | -3.06% | -4.52% | -3.06% | -3.17% | -4.66%
2018-11 | -0.90% | -0.75% | -0.40% | -1.04% | -1.04% | -1.01%
2018-12 | -3.66% | -3.75% | -3.89% | -4.10% | -3.97% | -4.37%
2019-01 | 0.23% | 0.23% | -1.10% | -0.01% | 0.05% | -1.42%
2019-02 | 0.54% | 0.56% | 0.99% | 0.49% | 0.51% | 0.92%
2019-03 | 3.17% | 3.21% | 3.58% | 2.96% | 2.94% | 2.95%
2019-04 | -0.07% | -0.26% | -0.05% | -0.21% | -0.63% | -0.55%
2019-05 | -0.95% | -1.01% | -0.54% | -1.26% | -1.05% | -0.78%
2019-06 | -1.45% | -1.27% | -2.13% | -1.72% | -1.46% | -2.64%
2019-07 | -7.14% | -7.96% | -7.02% | -7.26% | -8.34% | -7.25%
2019-08 | 0.43% | 0.36% | 0.66% | 0.38% | 0.42% | 0.62%
2019-09 | 1.62% | 2.12% | 3.58% | 1.49% | 1.81% | 2.83%
2019-10 | 1.38% | 1.73% | 2.59% | 1.08% | 1.42% | 2.10%
2019-11 | -3.60% | -3.72% | -4.20% | -3.77% | -3.98% | -4.40%
2019-12 | -0.95% | -1.02% | -1.77% | -1.24% | -1.18% | -1.89%
2020-01 | 2.53% | 2.52% | 1.03% | 2.37% | 2.34% | 0.64%
2020-02 | -2.31% | -3.42% | -3.01% | -2.47% | -3.48% | -3.44%
2020-03 | -10.95% | -10.39% | -10.22% | -11.09% | -10.49% | -10.03%
2020-04 | 3.52% | 3.47% | 2.84% | 3.40% | 3.37% | 2.65%
2020-05 | 0.36% | 0.34% | 0.09% | 0.31% | 0.20% | -0.21%
2020-06 | 3.60% | 3.60% | 3.27% | 3.51% | 3.40% | 2.87%
2020-07 | 3.26% | 3.21% | 3.61% | 3.11% | 3.16% | 3.29%
2020-08 | -0.75% | -0.75% | -0.87% | -0.93% | -0.90% | -1.32%
2020-09 | -1.06% | -1.08% | 0.33% | -1.23% | -1.32% | -0.01%
2020-10 | 2.68% | 3.55% | 1.51% | 2.49% | 3.23% | 0.78%
2020-11 | 6.50% | 6.43% | 6.97% | 6.29% | 6.26% | 6.66%
2020-12 | 5.07% | 5.05% | 5.93% | 4.91% | 4.88% | 5.56%
2021-01 | 3.06% | 3.10% | 0.75% | 3.06% | 2.85% | 0.31%
2021-02 | 17.76% | 17.77% | 18.95% | 17.45% | 17.54% | 18.52%
2021-03 | 7.46% | 7.21% | 5.26% | 6.75% | 6.89% | 5.25%
2021-04 | 1.64% | 4.08% | 5.77% | 1.46% | 3.82% | 4.98%
2021-05 | 3.76% | 5.86% | 8.07% | 3.70% | 5.94% | 7.92%
2021-06 | -5.05% | -4.72% | -5.23% | -4.89% | -4.96% | -5.43%
2021-07 | -2.95% | -2.11% | -0.15% | -2.63% | -2.69% | -0.35%
2021-08 | 1.29% | 0.96% | 2.05% | 0.98% | 0.98% | 1.78%
2021-09 | 4.61% | 4.56% | 4.42% | 4.30% | 4.31% | 4.12%
2021-10 | 0.21% | 0.36% | 0.25% | 0.05% | 0.18% | 0.09%
2021-11 | 3.17% | 3.06% | 4.02% | 3.00% | 3.19% | 3.90%
2021-12 | 4.30% | 4.34% | 4.07% | 4.21% | 4.37% | 3.99%
2022-01 | -1.82% | -1.81% | -0.41% | -2.05% | -2.08% | -0.63%
2022-02 | -3.73% | -3.65% | -3.37% | -3.87% | -3.86% | -3.55%
2022-03 | 3.45% | 3.34% | 2.99% | 3.26% | 3.20% | 2.78%
2022-04 | -2.97% | -3.04% | -4.13% | -3.37% | -3.32% | -4.51%
2022-05 | -6.64% | -6.66% | -6.65% | -6.63% | -6.71% | -6.95%
2022-06 | -0.98% | -0.96% | -0.75% | -1.08% | -1.07% | -0.76%
2022-07 | 8.32% | 8.34% | 11.14% | 7.83% | 8.00% | 10.73%
2022-08 | 11.96% | 11.94% | 14.14% | 11.61% | 11.71% | 13.71%
2022-09 | -0.97% | -0.73% | 0.58% | -0.91% | -1.12% | 0.34%
2022-10 | 1.31% | 1.42% | 0.48% | 1.13% | 1.26% | 0.01%
2022-11 | -1.92% | -1.95% | -1.47% | -2.22% | -2.25% | -1.90%
2022-12 | 0.19% | 0.22% | -4.51% | 0.34% | -0.26% | -4.96%
2023-01 | -4.55% | -5.24% | -6.66% | -4.72% | -5.30% | -7.38%
2023-02 | -3.50% | -4.27% | -5.67% | -3.55% | -5.05% | -8.02%
2023-03 | 1.11% | 1.06% | 1.20% | 0.99% | 0.93% | 1.08%
2023-04 | 9.16% | 9.20% | 9.30% | 9.00% | 8.96% | 9.06%
2023-05 | 1.30% | 1.28% | -0.16% | 1.11% | 1.11% | -0.80%
2023-06 | 5.53% | 5.50% | 4.51% | 5.25% | 5.25% | 3.98%
2023-07 | 6.16% | 6.16% | 8.03% | 5.96% | 5.97% | 7.83%
2023-08 | 10.32% | 10.26% | 7.83% | 9.97% | 9.92% | 8.32%
2023-09 | 2.91% | 2.99% | 3.72% | 2.75% | 2.87% | 3.71%
2023-10 | 0.45% | 0.50% | 2.25% | 0.08% | 0.11% | 1.95%
2023-11 | 8.66% | 9.81% | 11.92% | 8.52% | 9.57% | 11.70%
2023-12 | 9.12% | 8.99% | 8.58% | 8.99% | 8.82% | 8.19%
2024-01 | 5.09% | 4.99% | 4.72% | 4.87% | 4.85% | 4.38%
2024-02 | -2.59% | -2.51% | -2.20% | -2.75% | -2.64% | -2.50%
2024-03 | -2.88% | -3.09% | -4.81% | -3.18% | -3.38% | -5.45%
2024-04 | 7.63% | 7.28% | 6.58% | 7.35% | 7.16% | 6.25%
2024-05 | 0.30% | 0.34% | 0.24% | 0.27% | 0.24% | 0.23%
2024-06 | 1.25% | 1.18% | 3.00% | 1.69% | 1.67% | 2.49%
2024-07 | 7.09% | 7.12% | 3.30% | 6.87% | 6.88% | 3.03%
2024-08 | -0.05% | 1.01% | 0.43% | -0.28% | 0.62% | -0.04%
2024-09 | -0.27% | -0.16% | 0.33% | -0.32% | -0.33% | -0.10%
2024-10 | -1.48% | -1.48% | -2.97% | -1.65% | -1.64% | -3.02%
2024-11 | -1.65% | -1.66% | -2.28% | -1.64% | -1.72% | -2.40%
2024-12 | 2.13% | 2.07% | 1.62% | 1.89% | 1.84% | 1.22%
2025-01 | -7.31% | -7.33% | -7.41% | -7.17% | -7.18% | -7.47%
2025-02 | -3.83% | -3.66% | -4.28% | -3.79% | -3.80% | -4.32%
2025-03 | 5.09% | 4.82% | 5.07% | 4.91% | 4.92% | 4.59%
2025-04 | -0.06% | 0.89% | 4.72% | -0.24% | -0.22% | 2.06%
2025-05 | 2.38% | 2.71% | 2.20% | 2.29% | 2.18% | 1.49%
2025-06 | 4.40% | 4.36% | 5.36% | 4.06% | 4.17% | 4.91%
2025-07 | -2.07% | -1.97% | -3.86% | -2.17% | -2.50% | -4.13%
2025-08 | -1.16% | -1.19% | -0.36% | -1.24% | -1.29% | -0.51%
2025-09 | -1.83% | -1.77% | -1.42% | -2.08% | -2.05% | -1.65%
2025-10 | 1.59% | 1.57% | 1.98% | 1.23% | 1.31% | 1.80%
2025-11 | 0.94% | 1.69% | 2.10% | 0.73% | 1.53% | 1.95%
2025-12 | 2.24% | 2.35% | 0.56% | 2.02% | 2.13% | 0.19%
2026-01 | -1.25% | -1.13% | -0.52% | -1.53% | -1.46% | -0.80%
2026-02 | 1.44% | 1.44% | 3.39% | 1.18% | 1.16% | 3.06%
2026-03 | -5.79% | -5.54% | -6.04% | -5.91% | -5.68% | -6.43%
2026-04 | 5.17% | 6.35% | 8.32% | 4.68% | 5.69% | 7.40%
2026-05 | 6.55% | 6.34% | 6.51% | 6.32% | 6.08% | 6.20%
2026-06 | -1.73% | -1.30% | -1.80% | -1.74% | -1.39% | -2.02%
2026-07 | -1.89% | -1.41% | -0.64% | -1.78% | -1.07% | -0.81%
2026-08 | -0.55% | -0.63% | 0.42% | -0.61% | -0.91% | 0.25%
2026-09 | -3.67% | -4.03% | -4.25% | -4.04% | -3.90% | -4.35%
2026-10 | -0.78% | -0.89% | -0.25% | -0.98% | -1.09% | -0.29%
2026-11 | 6.10% | 6.30% | 8.15% | 6.02% | 6.20% | 7.54%
2026-12 | 1.95% | 2.00% | 2.81% | 1.99% | 2.08% | 2.54%

December 2026 is partial (through 14 December 2026).

## Q01 pooled first-batch proof (synthetic actual fills)

Scenario | Status | Invested % | Ending cash ₹ | Fees ₹ | Fills | 10 names filled | Within 95–100% |
|---|---|---:|---:|---:|---:|---|---|
| Standard pooled first batch | Q01_FILLED | 97.0570% | ₹29,389.14 | ₹1,386.86 | 10 | True | True |
| Stress +25 bps pooled first batch | Q01_FILLED | 97.0516% | ₹29,407.60 | ₹2,595.40 | 10 | True | True |
| 25% reservation fails | Q01_NOT_MET | 24.2225% | ₹757,380.25 | ₹520.50 | 10 | True | False |

Q01 standard and stress runs fill all 10 names together at the first next open. The reserve_fraction=0.25 arm demonstrates that a 24–25% reservation cannot reach 95–100% invested and is not forced.

## Reconciliation checks

Universe | Cost | Profile | Monthly product ends at equity | Annual product ends at equity | Annual cash+marked=NAV | Year-boundary links | Annual metrics match
|---|---:|---|---|---|---|---|---|
| NIFTY_500 | 0 | rank-first-daily | True (5,074,812.95) | True (5,074,812.95) | True | True | True |
| NIFTY_500 | 0 | selective-sizing-rotating | True (5,301,710.26) | True (5,301,710.26) | True | True | True |
| NIFTY_500 | 0 | selective-sizing-pooled | True (5,555,719.15) | True (5,555,719.15) | True | True | True |
| NIFTY_500 | 25 | rank-first-daily | True (3,887,461.76) | True (3,887,461.76) | True | True | True |
| NIFTY_500 | 25 | selective-sizing-rotating | True (4,160,326.04) | True (4,160,326.04) | True | True | True |
| NIFTY_500 | 25 | selective-sizing-pooled | True (3,321,693.84) | True (3,321,693.84) | True | True | True |
| NIFTY_200 | 0 | rank-first-daily | True (2,903,591.23) | True (2,903,591.23) | True | True | True |
| NIFTY_200 | 0 | selective-sizing-rotating | True (3,089,048.83) | True (3,089,048.83) | True | True | True |
| NIFTY_200 | 0 | selective-sizing-pooled | True (2,923,701.15) | True (2,923,701.15) | True | True | True |
| NIFTY_200 | 25 | rank-first-daily | True (2,304,469.41) | True (2,304,469.41) | True | True | True |
| NIFTY_200 | 25 | selective-sizing-rotating | True (2,336,834.78) | True (2,336,834.78) | True | True | True |
| NIFTY_200 | 25 | selective-sizing-pooled | True (1,792,046.23) | True (1,792,046.23) | True | True | True |

## Deltas from superseded `907723c2` results

Superseded source: commit `907723c2e4046f58e44b8992255ed3adfa4a88a7`; Pre-review pooled comparison: prior issuer full-ISIN key, shared sector/industry proxy undisclosed, output before review fixes; retained only to compute deltas.

Universe | Cost | Profile | Superseded CAGR / win / DD | Current CAGR / win / DD | CAGR delta | Win delta | DD delta (negative = smaller) | NAV changed | Fills changed
|---|---:|---|---:|---:|---:|---:|---:|---|---|
| NIFTY_500 | 0 | rank-first-daily | 14.5550% / 46.8852% / 27.5747% | 14.5550% / 46.8852% / 27.5747% | +0.0000 pp | +0.0000 pp | +0.0000 pp | False | False |
| NIFTY_500 | 0 | selective-sizing-rotating | 14.9749% / 46.7159% / 27.0216% | 14.9749% / 46.7159% / 27.0216% | +0.0000 pp | +0.0000 pp | +0.0000 pp | False | False |
| NIFTY_500 | 0 | selective-sizing-pooled | 15.4259% / 46.1260% / 28.1584% | 15.4259% / 46.1260% / 28.1584% | +0.0000 pp | +0.0000 pp | +0.0000 pp | False | False |
| NIFTY_500 | 25 | rank-first-daily | 12.0289% / 45.5894% / 30.5754% | 12.0289% / 45.5894% / 30.5754% | +0.0000 pp | +0.0000 pp | +0.0000 pp | False | False |
| NIFTY_500 | 25 | selective-sizing-rotating | 12.6665% / 45.9016% / 30.4986% | 12.6665% / 45.9016% / 30.4986% | +0.0000 pp | +0.0000 pp | +0.0000 pp | False | False |
| NIFTY_500 | 25 | selective-sizing-pooled | 10.5645% / 43.5142% / 30.9448% | 10.5645% / 43.5142% / 30.9448% | +0.0000 pp | +0.0000 pp | +0.0000 pp | False | False |
| NIFTY_200 | 0 | rank-first-daily | 9.3272% / 45.2493% / 36.0158% | 9.3272% / 45.2493% / 36.0158% | +0.0000 pp | +0.0000 pp | +0.0000 pp | False | False |
| NIFTY_200 | 0 | selective-sizing-rotating | 9.8949% / 45.3346% / 37.8706% | 9.8949% / 45.3346% / 37.8706% | +0.0000 pp | +0.0000 pp | +0.0000 pp | False | False |
| NIFTY_200 | 0 | selective-sizing-pooled | 9.3903% / 45.9054% / 38.7385% | 9.3903% / 45.9054% / 38.7385% | +0.0000 pp | +0.0000 pp | +0.0000 pp | False | False |
| NIFTY_200 | 25 | rank-first-daily | 7.2338% / 43.4619% / 38.8814% | 7.2338% / 43.4619% / 38.8814% | +0.0000 pp | +0.0000 pp | +0.0000 pp | False | False |
| NIFTY_200 | 25 | selective-sizing-rotating | 7.3590% / 42.1550% / 41.0745% | 7.3590% / 42.1550% / 41.0745% | +0.0000 pp | +0.0000 pp | +0.0000 pp | False | False |
| NIFTY_200 | 25 | selective-sizing-pooled | 5.0013% / 42.4769% / 48.3559% | 5.0013% / 42.4769% / 48.3559% | +0.0000 pp | +0.0000 pp | +0.0000 pp | False | False |


## Evidence limits and window

- The full reconstructed common window is 1 January 2015 through 14 December 2026 (2,961 sessions, including the restored 13 July 2020 session) for both universes; Nifty 500 and Nifty 200 use the same archived dates, membership path and costs. Partial 2026 is kept separate in annual/monthly rows.
- The longest contiguous common interval with any dated overlay evidence in `membership_daily_coverage.csv` is 17 August 2023 through 14 December 2026 (825 of its 2,960 rows), but only one full official anchor snapshot exists (19 October 2026) and 2,959 rows still rely on retained fallback constituents without complete independent point-in-time lists. Nifty 200 lacks dated lists on 1,546 of 2,961 sessions (1,415 with only derived coverage); the Nifty 500 overlay has 144 sessions without any dated overlay evidence. The matched symmetric section uses one common evidence path and omits Nifty 500-only 3-notice/recovered-quote corrections; the corrected Nifty 500 section adds those known corrections and reproduces the retained control parity accounts full-precision. All strategy histories remain exploratory reconstructed history for 1 January 2015 through 14 December 2026, not point-in-time validation or out-of-sample verification; only the retained-control parity reproduction is verified evidence, and there is no validated 10–15 year common window. No universe or profile winner is declared or promoted.
- The retained historical archive has no raw tick table or independent dated sector map; the pooled planner applies the standard NSE EQ ₹0.05 tick ceiling, uses the static October 2026 Industry snapshot as the 25% sector-cap proxy, and aggregates issuer exposure by verified ISIN issuer code. Adjusted prices and incomplete corporate-action/identity evidence remain limitations.
- Research only. No scheduled paper, broker or live setting changed.

### Runner membership coverage summary

Universe | Sessions | Symbols admitted | Dated overlay evidence sessions | Sessions without dated overlay evidence | Blocked days | Anchor day
|---|---:|---:|---:|---:|---:|---|
| NIFTY_500 | 2961 | 642 | 2817 | 144 | 2961 | 2026-10-16 |
| NIFTY_200 | 2961 | 302 | 2620 | 341 | 2961 | 2026-10-19 |
