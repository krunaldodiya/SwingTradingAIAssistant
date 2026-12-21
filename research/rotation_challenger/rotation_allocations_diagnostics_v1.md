# Rotation allocation diagnostics · identity, overhang, overlap and repetition

**Status: exploratory reconstructed research diagnostics. Separate from original strategy logic; no ranking, sizing, exposure, exit or cost rule changed and no promotion follows.**

Primary evidence: corrected Nifty 500; secondary: matched reconstructed symmetric Nifty 500/Nifty 200. Costs: 25 bps standard modeled scenario and 50 bps (+25 bps stress) scenario. These diagnostics inspect the completed Rotation-4 and variant replays; they do not feed selection or execution.

## 1. Validated issuer identities and concentration

Every held symbol is mapped through a checksum-valid ISIN to its validated NSE issuer code (`ISIN[3:7]`). Company counts and concentration below aggregate securities sharing an issuer code, rather than counting ticker symbols alone. Symbols with missing or invalid ISIN would fail closed; all held identities passed. The validated symbol/issuer counts cover the panel context's full validated security-ID map, so a mapped symbol need not be held in every replay.

The rotating experiment applies the two-per-Industry-per-sleeve label on the static October 2026 Industry snapshot and does not apply the pooled planner's 25% portfolio sector cap. The maximum sector/industry proxy concentration column is a descriptive diagnostic on raw daily holdings, not an enforced limit.

| Panel | Cost | Validated symbols / issuers | Avg symbols / issuers held | Max symbols / issuers held | Max allocation positions | Max symbol conc % | Max issuer conc % | Max sector/industry proxy conc % | Max symbol / issuer multi-allocation holdings |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Corrected Nifty 500 | 25 | 1133 / 968 (multi-symbol issuers: 148) | 12.74 / 12.70 | 20 / 20 | 39.05 avg / 59 max | 14.34 | 19.83 | 32.01 | 17 / 17 |
| Corrected Nifty 500 | 50 | 1133 / 968 (multi-symbol issuers: 148) | 12.72 / 12.69 | 20 / 20 | 39.07 avg / 59 max | 14.33 | 19.85 | 32.93 | 17 / 17 |
| Symmetric reconstructed Nifty 500 | 25 | 903 / 894 (multi-symbol issuers: 9) | 12.26 / 12.26 | 18 / 18 | 37.98 avg / 43 max | 13.83 | 13.83 | 23.59 | 13 / 13 |
| Symmetric reconstructed Nifty 500 | 50 | 903 / 894 (multi-symbol issuers: 9) | 12.23 / 12.23 | 18 / 18 | 37.94 avg / 43 max | 13.51 | 13.51 | 23.59 | 13 / 13 |
| Symmetric reconstructed Nifty 200 | 25 | 356 / 354 (multi-symbol issuers: 2) | 12.17 / 12.17 | 18 / 18 | 38.04 avg / 40 max | 13.43 | 13.43 | 23.40 | 14 / 14 |
| Symmetric reconstructed Nifty 200 | 50 | 356 / 354 (multi-symbol issuers: 2) | 12.17 / 12.17 | 18 / 18 | 38.07 avg / 40 max | 13.44 | 13.44 | 22.62 | 14 / 14 |

All-variant issuer counts, concentration and multi-allocation counts are in `rotation_allocations_issuer_identity.csv`; symbol-level and issuer-level maxima match wherever one symbol maps to one issuer.

## 2. Why Rotation-4 held more than 40 allocation positions

Nominal target capacity is four sleeves × ten names = 40 sleeve-symbol positions. Holdings can exceed this when a sleeve holds a symbol that is no longer in the latest applicable review target. The table and stale-reason breakdown below identify every excess position on the maximum day from actual replay targets, fills, locks, actions, transfer/corporate-action evidence, missing quotes and liquidity capacity. No position is double-counted.

### Corrected Nifty 500 · cost 25 bps · maximum day 2022-02-23

- Maximum allocation positions: **59** (nominal 40; excess 19); maximum reached on 9 sessions (2021-08-26 through 2022-02-23).
- Sessions above nominal target: **442 / 2961** (14.93%); average stale positions on those sessions 9.55.
- On the maximum day: allocation positions 59, stale 19, active target positions 40, unique symbols 18, unique issuers 18; per sleeve {'0': 14, '5': 15, '10': 15, '15': 15}.
- Stale reasons on that day: {'missing_close_on_review': 19}.

Stale positions on the maximum day (sleeve / symbol / issuer / quantity / reason / drop review):

| Sleeve | Symbol | Issuer | Qty | Reason | Last target review | Drop review | Missing review close |
|---|---|---|---:|---|---|---|---|
| 0 | ADANIENSOL | 931S | 44 | missing_close_on_review | 2021-06-03 | 2021-06-09 | 2021-06-09 |
| 0 | ATGL | 399L | 42 | missing_close_on_review | 2021-06-03 | 2021-06-09 | 2021-06-09 |
| 0 | JSWENERGY | 121E | 288 | missing_close_on_review | 2021-07-26 | 2021-07-30 | 2021-07-30 |
| 0 | TRIDENT | 064C | 1,582 | missing_close_on_review | 2022-01-17 | 2022-01-21 | 2022-01-21 |
| 5 | ADANIENSOL | 931S | 43 | missing_close_on_review | 2021-06-04 | 2021-06-10 | 2021-06-10 |
| 5 | ATGL | 399L | 50 | missing_close_on_review | 2021-06-04 | 2021-06-10 | 2021-06-10 |
| 5 | FLUOROCHEM | 09N3 | 12 | missing_close_on_review | 2022-02-04 | 2022-02-10 | 2022-02-10 |
| 5 | JSWENERGY | 121E | 258 | missing_close_on_review | 2021-07-27 | 2021-08-02 | 2021-08-02 |
| 5 | TRIDENT | 064C | 1,448 | missing_close_on_review | 2022-01-18 | 2022-01-24 | 2022-01-24 |
| 10 | ADANIENSOL | 931S | 27 | missing_close_on_review | 2021-06-07 | 2021-06-11 | 2021-06-11 |
| 10 | ATGL | 399L | 32 | missing_close_on_review | 2021-06-07 | 2021-06-11 | 2021-06-11 |
| 10 | FLUOROCHEM | 09N3 | 8 | missing_close_on_review | 2022-02-07 | 2022-02-11 | 2022-02-11 |
| 10 | JSWENERGY | 121E | 208 | missing_close_on_review | 2021-07-28 | 2021-08-03 | 2021-08-03 |
| 10 | TRIDENT | 064C | 865 | missing_close_on_review | 2022-01-19 | 2022-01-25 | 2022-01-25 |
| 15 | ADANIENSOL | 931S | 38 | missing_close_on_review | 2021-06-08 | 2021-06-14 | 2021-06-14 |
| 15 | ATGL | 399L | 42 | missing_close_on_review | 2021-06-08 | 2021-06-14 | 2021-06-14 |
| 15 | FLUOROCHEM | 09N3 | 8 | missing_close_on_review | 2022-02-08 | 2022-02-14 | 2022-02-14 |
| 15 | JSWENERGY | 121E | 219 | missing_close_on_review | 2021-07-23 | 2021-07-29 | 2021-07-29 |
| 15 | TRIDENT | 064C | 1,149 | missing_close_on_review | 2022-01-20 | 2022-01-27 | 2022-01-27 |

### Corrected Nifty 500 · cost 50 bps · maximum day 2022-02-22

- Maximum allocation positions: **59** (nominal 40; excess 19); maximum reached on 7 sessions (2021-08-26 through 2022-02-22).
- Sessions above nominal target: **435 / 2961** (14.69%); average stale positions on those sessions 9.66.
- On the maximum day: allocation positions 59, stale 19, active target positions 40, unique symbols 18, unique issuers 18; per sleeve {'0': 14, '5': 15, '10': 15, '15': 15}.
- Stale reasons on that day: {'missing_close_on_review': 19}.

### Symmetric reconstructed Nifty 500 · cost 25 bps · maximum day 2022-05-26

- Maximum allocation positions: **43** (nominal 40; excess 3); maximum reached on 2022-05-26.
- Sessions above nominal target: **10 / 2961** (0.34%); average stale positions on those sessions 1.80.
- On the maximum day: allocation positions 43, stale 3, active target positions 40, unique symbols 14, unique issuers 14; per sleeve {'15': 11, '0': 11, '5': 10, '10': 11}.
- Stale reasons on that day: {'locked_symbol_blocked_sell': 3}.

### Symmetric reconstructed Nifty 500 · cost 50 bps · maximum day 2022-05-26

- Maximum allocation positions: **43** (nominal 40; excess 3); maximum reached on 2022-05-26.
- Sessions above nominal target: **10 / 2961** (0.34%); average stale positions on those sessions 1.80.
- On the maximum day: allocation positions 43, stale 3, active target positions 40, unique symbols 14, unique issuers 14; per sleeve {'15': 11, '0': 11, '5': 10, '10': 11}.
- Stale reasons on that day: {'locked_symbol_blocked_sell': 3}.

### Symmetric reconstructed Nifty 200 · cost 25 bps · maximum day 2026-12-07

- Maximum allocation positions: **40** (nominal 40; excess 0); maximum reached on 1191 sessions (2015-01-07 through 2026-12-07).
- Sessions above nominal target: **0 / 2961** (0.00%); average stale positions on those sessions 0.00.
- On the maximum day: allocation positions 40, stale 0, active target positions 40, unique symbols 11, unique issuers 11; per sleeve {'5': 10, '10': 10, '15': 10, '0': 10}.
- Stale reasons on that day: {}.

### Symmetric reconstructed Nifty 200 · cost 50 bps · maximum day 2026-12-07

- Maximum allocation positions: **40** (nominal 40; excess 0); maximum reached on 1185 sessions (2015-01-07 through 2026-12-07).
- Sessions above nominal target: **0 / 2961** (0.00%); average stale positions on those sessions 0.00.
- On the maximum day: allocation positions 40, stale 0, active target positions 40, unique symbols 11, unique issuers 11; per sleeve {'5': 10, '10': 10, '15': 10, '0': 10}.
- Stale reasons on that day: {}.

Reason definitions: `partial_exit_residual` means at least one sell fill occurred after the drop review but some quantity remained; `locked_symbol_blocked_sell` means a lock overlapped a session after the drop; `missing_close_on_review` means the corrected EQ execution series had no close on the review session that removed the symbol (for example non-EQ/BE-series periods or quote gaps), so the engine's quoted-book plan did not create a sell order; `missing_open_quote_deferred` means no execution open existed; `liquidity_capacity_blocked` means 0.5% participation capacity was zero; `share_action_cancelled_sell`/`bonus_restricted_units` identify corporate-action barriers; `transferred_or_successor_holding`/`never_in_review_targets` capture transfer or target-history cases. A reason is assigned once per stale position on the maximum day, so the counts sum exactly to stale positions.

`rotation_allocations_position_overhang.csv` contains maximum-day details, per-position stale reasons, stale reason counts/quantities, per-sleeve counts and top overhang sessions for every panel/cost/variant.

## 3. Profitability by number of allocations holding a stock

Three complementary lenses avoid confusing event, position and symbol: (a) sleeve-level closed trips grouped by the maximum number of sleeves holding that symbol concurrently during the trip; (b) daily exact symbol contribution to NAV change when held in 1–4 sleeves concurrently; (c) symbol lifetime contribution grouped by maximum simultaneous sleeves. Closed and open P&L reconcile to NAV change.

### Corrected Nifty 500 · Rotation-4 · 25 bps

| Concurrent allocations (max during trip) | Closed sleeve trips | Winners | Win % | Net P&L ₹ | Share of closed P&L % | Avg return on bought % |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 350 | 154 | 44.00 | 30,839 | 0.84 | 0.30 |
| 2 | 446 | 206 | 46.19 | 65,996 | 1.79 | 0.44 |
| 3 | 659 | 293 | 44.46 | 60,375 | 1.64 | 0.26 |
| 4 | 2807 | 1360 | 48.45 | 3,532,047 | 95.74 | 2.14 |

| Concurrent allocations (daily) | Symbol-days | Net contribution ₹ | Share of total NAV change % | Mean aggregate bucket exposure per day ₹ |
|---:|---:|---:|---:|---:|
| 1 | 7032 | 51,289 | 1.21 | 76,094 |
| 2 | 4944 | -59,719 | -1.41 | 119,174 |
| 3 | 5377 | 646,882 | 15.32 | 202,966 |
| 4 | 21710 | 3,585,365 | 84.88 | 1,264,260 |

| Max concurrent allocations (symbol lifetime) | Symbols | Winners | Net P&L ₹ | Share of total NAV change % |
|---:|---:|---:|---:|---:|
| 1 | 45 | 15 | -16,415 | -0.39 |
| 2 | 24 | 9 | -30,992 | -0.73 |
| 3 | 25 | 9 | -11,836 | -0.28 |
| 4 | 307 | 157 | 4,283,060 | 101.40 |

All panel/cost/variant overlap tables are in `rotation_allocations_multi_allocation_profitability.csv`.

## 4. Repeated qualification and accumulation in Rotation-4

A repeated-qualification trip appears in the unchanged scanner shortlist on at least two decision closes while held (including entry decision). An accumulated trip has at least two BUY fills for the same sleeve/symbol trip (initial entry plus at least one add before a flat exit). Both are descriptive tags on completed trips and never change selection. Open positions are reported separately and included in reconciliation.

### Corrected Nifty 500 · Rotation-4 · cost 25 bps

Reconciliation: closed trips ₹3,689,257.79 + open positions ₹534,559.27 = ₹4,223,817.06 vs NAV change ₹4,223,817.06 (difference ₹0.000000; max daily reconciliation error ₹0.000000).

| Group | Bucket | Trips | Win % | Net P&L ₹ | Share of closed P&L % | Share of total NAV change % | Avg P&L ₹ | Return on bought % |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| all | all | 4262 | 47.23 | 3,689,258 | 100.00 | 87.34 | 866 | 1.72 |
| repeated_qualification | false | 469 | 43.28 | 24,402 | 0.66 | 0.58 | 52 | 0.18 |
| repeated_qualification | true | 3793 | 47.72 | 3,664,856 | 99.34 | 86.77 | 966 | 1.83 |
| accumulation | false | 2578 | 44.45 | 670,372 | 18.17 | 15.87 | 260 | 0.74 |
| accumulation | true | 1684 | 51.48 | 3,018,886 | 81.83 | 71.47 | 1,793 | 2.45 |
| combination | accumulation_only | 18 | 72.22 | 34,228 | 0.93 | 0.81 | 1,902 | 3.65 |
| combination | both | 1666 | 51.26 | 2,984,658 | 80.90 | 70.66 | 1,792 | 2.44 |
| combination | neither | 451 | 42.13 | -9,826 | -0.27 | -0.23 | -22 | -0.08 |
| combination | repeated_qualification_only | 2127 | 44.95 | 680,198 | 18.44 | 16.10 | 320 | 0.87 |
| entry_type | new_company_purchase | 1345 | 45.06 | 591,655 | 16.04 | 14.01 | 440 | 0.96 |
| entry_type | repeat_company_other_allocations | 2917 | 48.23 | 3,097,603 | 83.96 | 73.34 | 1,062 | 2.03 |

Open positions at cutoff: 44 sleeve positions, net P&L ₹534,559.27 (unrealized ₹460,133.16, partial realized ₹74,426.11).

### Corrected Nifty 500 · Rotation-4 · cost 50 bps

Reconciliation: closed trips ₹2,638,118.97 + open positions ₹418,257.88 = ₹3,056,376.85 vs NAV change ₹3,056,376.85 (difference ₹-0.000000; max daily reconciliation error ₹0.000000).

| Group | Bucket | Trips | Win % | Net P&L ₹ | Share of closed P&L % | Share of total NAV change % | Avg P&L ₹ | Return on bought % |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| all | all | 4251 | 45.45 | 2,638,119 | 100.00 | 86.32 | 621 | 1.45 |
| repeated_qualification | false | 460 | 41.30 | -8,266 | -0.31 | -0.27 | -18 | -0.07 |
| repeated_qualification | true | 3791 | 45.95 | 2,646,385 | 100.31 | 86.59 | 698 | 1.55 |
| accumulation | false | 2573 | 42.44 | 105,510 | 4.00 | 3.45 | 41 | 0.14 |
| accumulation | true | 1678 | 50.06 | 2,532,609 | 96.00 | 82.86 | 1,509 | 2.42 |
| combination | accumulation_only | 17 | 76.47 | 33,447 | 1.27 | 1.09 | 1,967 | 4.91 |
| combination | both | 1661 | 49.79 | 2,499,161 | 94.73 | 81.77 | 1,505 | 2.41 |
| combination | neither | 443 | 39.95 | -41,714 | -1.58 | -1.36 | -94 | -0.39 |
| combination | repeated_qualification_only | 2130 | 42.96 | 147,224 | 5.58 | 4.82 | 69 | 0.22 |
| entry_type | new_company_purchase | 1343 | 44.01 | 360,539 | 13.67 | 11.80 | 268 | 0.68 |
| entry_type | repeat_company_other_allocations | 2908 | 46.11 | 2,277,580 | 86.33 | 74.52 | 783 | 1.76 |

Open positions at cutoff: 44 sleeve positions, net P&L ₹418,257.88 (unrealized ₹364,928.82, partial realized ₹53,329.05).

### Symmetric reconstructed Nifty 500 · Rotation-4 · cost 25 bps

Reconciliation: closed trips ₹3,768,425.86 + open positions ₹533,284.40 = ₹4,301,710.26 vs NAV change ₹4,301,710.26 (difference ₹0.000000; max daily reconciliation error ₹0.000000).

| Group | Bucket | Trips | Win % | Net P&L ₹ | Share of closed P&L % | Share of total NAV change % | Avg P&L ₹ | Return on bought % |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| all | all | 4009 | 46.47 | 3,768,426 | 100.00 | 87.60 | 940 | 1.68 |
| repeated_qualification | false | 383 | 37.86 | -35,203 | -0.93 | -0.82 | -92 | -0.29 |
| repeated_qualification | true | 3626 | 47.38 | 3,803,629 | 100.93 | 88.42 | 1,049 | 1.79 |
| accumulation | false | 2313 | 44.44 | 704,102 | 18.68 | 16.37 | 304 | 0.76 |
| accumulation | true | 1696 | 49.23 | 3,064,324 | 81.32 | 71.24 | 1,807 | 2.32 |
| combination | accumulation_only | 9 | 33.33 | 911 | 0.02 | 0.02 | 101 | 0.25 |
| combination | both | 1687 | 49.32 | 3,063,414 | 81.29 | 71.21 | 1,816 | 2.33 |
| combination | neither | 374 | 37.97 | -36,113 | -0.96 | -0.84 | -97 | -0.30 |
| combination | repeated_qualification_only | 1939 | 45.69 | 740,215 | 19.64 | 17.21 | 382 | 0.92 |
| entry_type | new_company_purchase | 1221 | 44.88 | 766,781 | 20.35 | 17.83 | 628 | 1.24 |
| entry_type | repeat_company_other_allocations | 2788 | 47.17 | 3,001,645 | 79.65 | 69.78 | 1,077 | 1.84 |

Open positions at cutoff: 40 sleeve positions, net P&L ₹533,284.40 (unrealized ₹489,955.10, partial realized ₹43,329.30).

### Symmetric reconstructed Nifty 500 · Rotation-4 · cost 50 bps

Reconciliation: closed trips ₹2,744,940.80 + open positions ₹415,385.23 = ₹3,160,326.04 vs NAV change ₹3,160,326.04 (difference ₹-0.000000; max daily reconciliation error ₹0.000000).

| Group | Bucket | Trips | Win % | Net P&L ₹ | Share of closed P&L % | Share of total NAV change % | Avg P&L ₹ | Return on bought % |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| all | all | 4007 | 45.00 | 2,744,941 | 100.00 | 86.86 | 685 | 1.44 |
| repeated_qualification | false | 389 | 36.50 | -40,216 | -1.47 | -1.27 | -103 | -0.37 |
| repeated_qualification | true | 3618 | 45.91 | 2,785,157 | 101.47 | 88.13 | 770 | 1.55 |
| accumulation | false | 2339 | 42.15 | 318,573 | 11.61 | 10.08 | 136 | 0.40 |
| accumulation | true | 1668 | 48.98 | 2,426,368 | 88.39 | 76.78 | 1,455 | 2.19 |
| combination | accumulation_only | 12 | 41.67 | 3,370 | 0.12 | 0.11 | 281 | 0.81 |
| combination | both | 1656 | 49.03 | 2,422,998 | 88.27 | 76.67 | 1,463 | 2.20 |
| combination | neither | 377 | 36.34 | -43,586 | -1.59 | -1.38 | -116 | -0.42 |
| combination | repeated_qualification_only | 1962 | 43.27 | 362,159 | 13.19 | 11.46 | 185 | 0.52 |
| entry_type | new_company_purchase | 1222 | 44.60 | 529,427 | 19.29 | 16.75 | 433 | 1.01 |
| entry_type | repeat_company_other_allocations | 2785 | 45.17 | 2,215,514 | 80.71 | 70.10 | 796 | 1.60 |

Open positions at cutoff: 40 sleeve positions, net P&L ₹415,385.23 (unrealized ₹386,033.03, partial realized ₹29,352.20).

### Symmetric reconstructed Nifty 200 · Rotation-4 · cost 25 bps

Reconciliation: closed trips ₹1,702,415.57 + open positions ₹386,633.26 = ₹2,089,048.83 vs NAV change ₹2,089,048.83 (difference ₹0.000000; max daily reconciliation error ₹0.000000).

| Group | Bucket | Trips | Win % | Net P&L ₹ | Share of closed P&L % | Share of total NAV change % | Avg P&L ₹ | Return on bought % |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| all | all | 3572 | 46.47 | 1,702,416 | 100.00 | 81.49 | 477 | 1.28 |
| repeated_qualification | false | 356 | 37.08 | -73,821 | -4.34 | -3.53 | -207 | -0.90 |
| repeated_qualification | true | 3216 | 47.51 | 1,776,236 | 104.34 | 85.03 | 552 | 1.42 |
| accumulation | false | 1994 | 43.18 | -46,503 | -2.73 | -2.23 | -23 | -0.09 |
| accumulation | true | 1578 | 50.63 | 1,748,919 | 102.73 | 83.72 | 1,108 | 2.13 |
| combination | accumulation_only | 24 | 41.67 | -14,792 | -0.87 | -0.71 | -616 | -1.47 |
| combination | both | 1554 | 50.77 | 1,763,711 | 103.60 | 84.43 | 1,135 | 2.18 |
| combination | neither | 332 | 36.75 | -59,029 | -3.47 | -2.83 | -178 | -0.82 |
| combination | repeated_qualification_only | 1662 | 44.46 | 12,526 | 0.74 | 0.60 | 8 | 0.03 |
| entry_type | new_company_purchase | 1064 | 45.96 | 408,821 | 24.01 | 19.57 | 384 | 1.14 |
| entry_type | repeat_company_other_allocations | 2508 | 46.69 | 1,293,595 | 75.99 | 61.92 | 516 | 1.34 |

Open positions at cutoff: 39 sleeve positions, net P&L ₹386,633.26 (unrealized ₹241,512.31, partial realized ₹145,120.95).

### Symmetric reconstructed Nifty 200 · Rotation-4 · cost 50 bps

Reconciliation: closed trips ₹1,034,420.64 + open positions ₹302,414.13 = ₹1,336,834.78 vs NAV change ₹1,336,834.78 (difference ₹0.000000; max daily reconciliation error ₹0.000000).

| Group | Bucket | Trips | Win % | Net P&L ₹ | Share of closed P&L % | Share of total NAV change % | Avg P&L ₹ | Return on bought % |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| all | all | 3566 | 44.45 | 1,034,421 | 100.00 | 77.38 | 290 | 0.92 |
| repeated_qualification | false | 355 | 33.80 | -81,346 | -7.86 | -6.08 | -229 | -1.18 |
| repeated_qualification | true | 3211 | 45.62 | 1,115,767 | 107.86 | 83.46 | 347 | 1.05 |
| accumulation | false | 1988 | 41.20 | -165,652 | -16.01 | -12.39 | -83 | -0.38 |
| accumulation | true | 1578 | 48.54 | 1,200,073 | 116.01 | 89.77 | 761 | 1.73 |
| combination | accumulation_only | 21 | 38.10 | -14,797 | -1.43 | -1.11 | -705 | -1.93 |
| combination | both | 1557 | 48.68 | 1,214,870 | 117.44 | 90.88 | 780 | 1.77 |
| combination | neither | 334 | 33.53 | -66,549 | -6.43 | -4.98 | -199 | -1.09 |
| combination | repeated_qualification_only | 1654 | 42.74 | -99,103 | -9.58 | -7.41 | -60 | -0.27 |
| entry_type | new_company_purchase | 1061 | 43.73 | 238,454 | 23.05 | 17.84 | 225 | 0.78 |
| entry_type | repeat_company_other_allocations | 2505 | 44.75 | 795,967 | 76.95 | 59.54 | 318 | 0.97 |

Open positions at cutoff: 39 sleeve positions, net P&L ₹302,414.13 (unrealized ₹190,612.12, partial realized ₹111,802.01).

## Variant comparison for repeated qualification and accumulation (corrected Nifty 500, 25 bps)

| Variant | Closed P&L ₹ | Repeated qualification trips / share of P&L % / win % | Non-repeated trips / share % / win % | Accumulated trips / share % / win % | Non-accumulated trips / share % / win % | Both repeat+accum trips / P&L ₹ |
|---|---:|---:|---:|---:|---:|---:|
| Rotation-1 | 2,862,380 | 1554 / 99.46 / 47.30 | 532 / 0.54 / 34.96 | 877 / 87.39 / 47.78 | 1209 / 12.61 / 41.52 | 859 / 2,468,606 |
| Rotation-2 | 2,921,253 | 2491 / 101.21 / 48.01 | 511 / -1.21 / 39.14 | 1221 / 86.33 / 48.73 | 1781 / 13.67 / 44.97 | 1202 / 2,511,065 |
| Rotation-3 | 3,238,501 | 3231 / 96.20 / 47.26 | 481 / 3.80 / 44.70 | 1450 / 77.31 / 49.86 | 2262 / 22.69 / 45.05 | 1427 / 2,442,037 |
| Rotation-4 | 3,689,258 | 3793 / 99.34 / 47.72 | 469 / 0.66 / 43.28 | 1684 / 81.83 / 51.48 | 2578 / 18.17 / 44.45 | 1666 / 2,984,658 |
| Rotation-5 | 3,243,142 | 4317 / 99.04 / 46.72 | 446 / 0.96 / 41.93 | 1884 / 73.21 / 49.79 | 2879 / 26.79 / 43.97 | 1871 / 2,312,706 |
| Rotation-6 | 2,816,394 | 4799 / 96.49 / 47.63 | 442 / 3.51 / 44.34 | 2049 / 79.17 / 51.10 | 3192 / 20.83 / 44.96 | 2029 / 2,146,351 |
| Rotation-10 | 3,026,256 | 6335 / 98.37 / 48.56 | 395 / 1.63 / 45.57 | 2445 / 73.56 / 53.05 | 4285 / 26.44 / 45.72 | 2438 / 2,227,943 |

All panel/cost/variant repeated-qualification, accumulation, combination, entry-type and open-position rows are in `rotation_allocations_repeat_qualification.csv`.

## Evidence files and limitations

- `rotation_allocations_diagnostics_v1.json` — complete machine-readable diagnostics, source and input fingerprints
- `rotation_allocations_diagnostics_v1.md` — this report
- `rotation_allocations_issuer_identity.csv` — validated issuer counts, concentration and multi-allocation holdings
- `rotation_allocations_position_overhang.csv` — maximum-day explanations and top overhang sessions
- `rotation_allocations_multi_allocation_profitability.csv` — trip, daily-contribution and symbol-lifetime overlap metrics
- `rotation_allocations_repeat_qualification.csv` — repeated qualification, accumulation, combination, entry-type and open-position metrics

These are retrospective exploratory diagnostics on reconstructed history, with incomplete point-in-time membership and static October 2026 Industry classification used for the two-per-industry-per-sleeve label and reported sector-proxy concentration diagnostics (no portfolio-wide 25% sector cap is applied in the rotating experiment). Payment/cost, corporate-action, gap-mark and execution assumptions are identical to the main rotation experiment and every replay hash is verified against that evidence. Repeated qualification and accumulation are observational associations, not causal effects or a promoted rule.
