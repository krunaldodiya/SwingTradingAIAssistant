# Phase 3.1–3.2 selection, entry timing and unfilled-order diagnostics

**Status: exploratory reconstructed history diagnostic only (26 December 2026 IST). No promotion, default switch, scheduled paper, broker or live change; no baseline or strategy change.**

Window 2015-01-01–2026-12-14 (2,961 sessions, corrected Nifty 500, Rotation-4 Selective Sizing, ₹10,00,000, 25/50 bps; partial 2026 isolated).

## Baseline and retained #568 selection evidence

| Cost bps | Net CAGR % | Win rate % | Max DD % | Parity |
|---:|---:|---:|---:|---|
| 25 | 14.8326 | 46.6914 | 26.1853 | True |
| 50 | 12.4283 | 44.7094 | 28.7967 | True |

| Cohort | Cost bps | H | Obs | Evenings | Mean net % | Win % |
|---|---:|---:|---:|---:|---:|---:|
| final_shortlist | 25 | 5 | 28,837 | 2,954 | 0.0951 | 48.8033 |
| final_shortlist | 25 | 10 | 28,680 | 2,949 | 0.5495 | 50.1823 |
| final_shortlist | 25 | 20 | 28,386 | 2,939 | 1.4287 | 52.0571 |
| final_shortlist | 50 | 5 | 28,809 | 2,954 | -0.1745 | 46.4405 |
| final_shortlist | 50 | 10 | 28,652 | 2,949 | 0.2767 | 48.5468 |
| final_shortlist | 50 | 20 | 28,358 | 2,939 | 1.1552 | 50.9076 |
| next_10_eligible_alternatives | 25 | 5 | 28,076 | 2,935 | -0.0000 | 48.7647 |
| next_10_eligible_alternatives | 25 | 10 | 28,015 | 2,930 | 0.4547 | 51.1344 |
| next_10_eligible_alternatives | 25 | 20 | 27,866 | 2,920 | 1.2956 | 53.7291 |
| next_10_eligible_alternatives | 50 | 5 | 28,064 | 2,935 | -0.2668 | 46.1249 |
| next_10_eligible_alternatives | 50 | 10 | 28,003 | 2,930 | 0.1870 | 49.3976 |
| next_10_eligible_alternatives | 50 | 20 | 27,854 | 2,920 | 1.0253 | 52.5032 |

Matched final minus next-10 (carried from #568):

| Cost bps | H | Evening-weighted pp | Cell-equal pp | Cells ahead | Cell-days ahead |
|---:|---:|---:|---:|---:|---:|
| 25 | 5 | 0.5940 | 0.6025 | 48/78 | 1,182/2,269 |
| 25 | 10 | 0.4688 | 0.5626 | 41/78 | 1,140/2,261 |
| 25 | 20 | -0.4787 | 1.0535 | 45/78 | 1,018/2,253 |
| 50 | 5 | 0.5926 | 0.6010 | 48/78 | 1,183/2,269 |
| 50 | 10 | 0.4676 | 0.5612 | 41/78 | 1,140/2,261 |
| 50 | 20 | -0.4774 | 1.0508 | 45/78 | 1,017/2,253 |

Carried #568 scanner arms (all failed the predeclared screen and account gates):

| Arm | Discarded trips 25 | Discard net P&L ₹ | Signal-only 25 CAGR/Win/DD |
|---|---:|---:|---|
| E1_trend_gate_removed | 203 | -13,238.0965 | 13.8408 / 47.0312 / 30.7815 |
| E2_absolute_rank_only | 331 | 297,220.1170 | 13.8102 / 45.4400 / 34.5254 |
| E3_median_block_strength_rank | 831 | 1,691,597.5939 | n/a / n/a / n/a |
| E4_volume_confirmation_gate | 636 | 2,369,758.5781 | 3.1971 / 43.2733 / 41.3838 |

## Unfilled purchase orders

Disjoint fill states exclude end-of-sample reviews; `unfunded` means `reserved=0`; `shortfall` counts `requested > reserved` separately.

### Cost 25 bps

- Reviews: 2,961; requested orders active: 9,077; censored end-of-sample: 2; requested > reserved: 3,932
- Fill states: filled_full=7,027, partial_filled=0, reserved_unfilled=126, unfunded=1,924
- Shortfall states: fully_reserved=5,147, partially_reserved=2,008, unfunded=1,924
- Shares: requested=1,026,007, reserved=589,094, filled=572,972, unfilled=453,035, clipped_before_reservation=436,913
- Reserved-unfilled reasons: {"above_limit": 106, "other_unfilled": 1, "vetoed": 19}

| Kind | Requested | Active | Filled full | Partial | Reserved unfilled | Unfunded |
|---|---:|---:|---:|---:|---:|---:|
| new_entry | 5,940 | 5,940 | 4,306 | 0 | 83 | 1,551 |
| addition | 3,139 | 3,137 | 2,721 | 0 | 43 | 373 |

### Cost 50 bps

- Reviews: 2,961; requested orders active: 9,047; censored end-of-sample: 2; requested > reserved: 3,894
- Fill states: filled_full=7,008, partial_filled=0, reserved_unfilled=126, unfunded=1,913
- Shortfall states: fully_reserved=5,155, partially_reserved=1,981, unfunded=1,913
- Shares: requested=882,294, reserved=507,191, filled=493,992, unfilled=388,302, clipped_before_reservation=375,103
- Reserved-unfilled reasons: {"above_limit": 105, "other_unfilled": 1, "vetoed": 20}

| Kind | Requested | Active | Filled full | Partial | Reserved unfilled | Unfunded |
|---|---:|---:|---:|---:|---:|---:|
| new_entry | 5,909 | 5,909 | 4,295 | 0 | 83 | 1,531 |
| addition | 3,140 | 3,138 | 2,713 | 0 | 43 | 382 |

## Full-account Phase 3 backtest arms (primary)

Frozen corrected Nifty 500 Rotation-4 Selective Sizing account with only the pre-registered next-open purchase pause applied (existing engine and all other rules unchanged). Metrics are full-account net results at 25/50 bps; bootstrap intervals are deterministic circular 20-session block resamples (1,000 draws, seed 20261226) on the replay curve.

| Arm | Cost | Net CAGR % | Win % | Max DD % | Peak-Recovery sessions | Mean exp % | Fees ₹ | Turnover ₹ | Closed trips | Positive years | CAGR delta pp | Win delta pp | DD improvement pp | Bootstrap CAGR 95% | Bootstrap DD 95% | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|
| BASELINE_R4 | 25 | 14.8326 | 46.6914 | 26.1853 | 651 | 70.3182 | 881,095.3693 | 437,725,111.9900 | 1,345 | 7/11 | - | - | - | [3.6275, 27.7947] | [19.3876, 50.4553] | baseline |
| BASELINE_R4 | 50 | 12.4283 | 44.7094 | 28.7967 | 700 | 70.2482 | 1,264,040.2315 | 371,086,676.8200 | 1,342 | 7/11 | - | - | - | [1.3965, 25.1865] | [20.0013, 53.7431] | baseline |
| C_SMA20_CONFIRMATION | 25 | 12.7503 | 44.4850 | 23.2872 | 696 | 62.5719 | 682,149.0694 | 325,140,525.5500 | 1,097 | 5/11 | -2.0823 | -2.2065 | 2.8980 | [2.7922, 23.6911] | [17.8230, 48.0824] | rejected_for_this_milestone |
| C_SMA20_CONFIRMATION | 50 | 10.7722 | 43.2849 | 25.0566 | 701 | 62.5650 | 984,739.4903 | 282,884,879.3600 | 1,102 | 5/11 | -1.6560 | -1.4245 | 3.7402 | [1.0459, 21.6103] | [18.5735, 51.1117] | rejected_for_this_milestone |
| T_EXTENSION_PAUSE | 25 | 14.0031 | 47.5610 | 25.5594 | 424 | 69.0138 | 839,736.2439 | 408,264,472.6700 | 1,312 | 7/11 | -0.8296 | 0.8695 | 0.6259 | [3.2186, 26.6515] | [19.0522, 50.8038] | rejected_for_this_milestone |
| T_EXTENSION_PAUSE | 50 | 11.6298 | 45.1637 | 28.0758 | 701 | 68.9315 | 1,192,710.1176 | 344,731,037.8000 | 1,313 | 7/11 | -0.7985 | 0.4544 | 0.7209 | [1.0327, 24.0006] | [20.2768, 53.4880] | rejected_for_this_milestone |

Arm dispositions and failed predeclared gates:

- **C_SMA20_CONFIRMATION**: `rejected_for_this_milestone`; blocked dates=2,833, blocked symbol-days=12,911; failed gates=["25:cagr_below_15pct", "25:cagr_regressed_1pp", "25:win_regressed_1pp", "50:cagr_below_15pct", "50:drawdown_above_25pct", "50:cagr_regressed_1pp", "50:win_regressed_1pp", "25:no_material_improvement"]; promotion=none; continuation requires separate pre-registered validation.
- **T_EXTENSION_PAUSE**: `rejected_for_this_milestone`; blocked dates=1,398, blocked symbol-days=2,162; failed gates=["25:cagr_below_15pct", "25:drawdown_above_25pct", "50:cagr_below_15pct", "50:drawdown_above_25pct", "25:no_material_improvement"]; promotion=none; continuation requires separate pre-registered validation.

Complete-year threshold counts (2015–2025; partial 2026 isolated):

| Arm | Cost | Positive | ≥1% | ≥2% | ≥5% | Worst year % | Best year % |
|---|---:|---:|---:|---:|---:|---:|---:|
| BASELINE_R4 | 25 | 7 | 7 | 7 | 5 | -10.5141 | 74.7280 |
| BASELINE_R4 | 50 | 7 | 5 | 5 | 5 | -12.1182 | 68.7900 |
| C_SMA20_CONFIRMATION | 25 | 5 | 5 | 5 | 5 | -8.0291 | 65.8767 |
| C_SMA20_CONFIRMATION | 50 | 5 | 5 | 5 | 5 | -9.5586 | 61.9468 |
| T_EXTENSION_PAUSE | 25 | 7 | 7 | 7 | 5 | -8.9829 | 72.0478 |
| T_EXTENSION_PAUSE | 50 | 7 | 7 | 6 | 5 | -11.3167 | 65.5897 |

## Missed winners

Execution-missed winner = active selected purchase order with filled=0 and observed positive 20-session normalized forward net return; partial orders and no-order new candidates are separate categories. No rupee NAV impact is claimed.

| Cost bps | Category | H | Rows | Observed | Winners | Win % | Mean net % | Median net % | Censored | Unknown |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 | missed_order | 5 | 2,050 | 2,036 | 1,000 | 49.1159 | 0.0225 | -0.1280 | 11 | 3 |
| 25 | missed_order | 10 | 2,050 | 2,028 | 1,028 | 50.6903 | 0.5148 | 0.0775 | 19 | 3 |
| 25 | missed_order | 20 | 2,050 | 1,995 | 980 | 49.1228 | 0.7236 | -0.1868 | 52 | 3 |
| 25 | partial | 5 | 1,976 | 1,967 | 970 | 49.3137 | 0.2292 | -0.0610 | 9 | 0 |
| 25 | partial | 10 | 1,976 | 1,950 | 952 | 48.8205 | 0.5027 | -0.2090 | 26 | 0 |
| 25 | partial | 20 | 1,976 | 1,924 | 965 | 50.1559 | 0.8205 | 0.0400 | 52 | 0 |
| 25 | no_order | 5 | 249 | 249 | 91 | 36.5462 | -1.1061 | -1.0719 | 0 | 0 |
| 25 | no_order | 10 | 249 | 249 | 88 | 35.3414 | -1.3011 | -2.2339 | 0 | 0 |
| 25 | no_order | 20 | 249 | 249 | 97 | 38.9558 | -1.6043 | -2.8808 | 0 | 0 |
| 25 | denominators | - | active new-entry requested=5,940; missed new-entry=1,634; partial=1,578; no-order=249 | | | | | | | |
| 50 | missed_order | 5 | 2,039 | 2,026 | 955 | 47.1372 | -0.2126 | -0.4048 | 10 | 3 |
| 50 | missed_order | 10 | 2,039 | 2,017 | 986 | 48.8845 | 0.2845 | -0.1828 | 19 | 3 |
| 50 | missed_order | 20 | 2,039 | 1,985 | 955 | 48.1108 | 0.3640 | -0.4434 | 51 | 3 |
| 50 | partial | 5 | 1,950 | 1,940 | 896 | 46.1856 | -0.0916 | -0.3706 | 10 | 0 |
| 50 | partial | 10 | 1,950 | 1,922 | 911 | 47.3985 | 0.3025 | -0.4442 | 28 | 0 |
| 50 | partial | 20 | 1,950 | 1,894 | 918 | 48.4688 | 0.6342 | -0.3531 | 56 | 0 |
| 50 | no_order | 5 | 254 | 254 | 85 | 33.4646 | -1.3679 | -1.3092 | 0 | 0 |
| 50 | no_order | 10 | 254 | 254 | 89 | 35.0394 | -1.5488 | -2.4844 | 0 | 0 |
| 50 | no_order | 20 | 254 | 254 | 94 | 37.0079 | -1.9498 | -3.2669 | 0 | 0 |
| 50 | denominators | - | active new-entry requested=5,909; missed new-entry=1,614; partial=1,566; no-order=254 | | | | | | | |

Selection-missed next-10 alternatives (not unfilled orders):

| Cost bps | H | Rows | Observed | Winners | Win % | Mean net % | Median net % | Distinct symbols |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 | 5 | 28,481 | 28,407 | 13,827 | 48.6746 | -0.0018 | -0.1437 | 387 |
| 25 | 10 | 28,481 | 28,345 | 14,423 | 50.8838 | 0.4282 | 0.1446 | 387 |
| 25 | 20 | 28,481 | 28,193 | 15,066 | 53.4388 | 1.2421 | 0.7507 | 387 |
| 50 | 5 | 28,481 | 28,407 | 13,091 | 46.0837 | -0.2678 | -0.4087 | 387 |
| 50 | 10 | 28,481 | 28,345 | 13,942 | 49.1868 | 0.1612 | -0.1224 | 387 |
| 50 | 20 | 28,481 | 28,193 | 14,721 | 52.2151 | 0.9730 | 0.4873 | 387 |

Selection-missed next-10 rows are disjoint from the same-evening final-10 shortlist by construction (overlap rows: 0); they are not unfilled orders.

## Entry timing and confirmation matched-order tests

Identical baseline R4 new-entry fills; T1 waits one session, C1 also requires T+1 close > decision close. Resolved rule non-fills count as 0% in all-opportunity means; unknown/censored rows are excluded. Diagnostic only; no whole-account NAV or promotion claim.

### Cost 25 bps

- Baseline buy fills: 7,027; new-entry fills: 4,306; additions excluded: 2,721

| H | Arm | Scope | Opportunities | Arm rows | Arm mean % | Baseline mean % | Mean delta pp | Arm win % | Baseline win % | Filled rows | Non-fills | Unknown | Censored |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| 5 | T1 | equal | 4,288 | 4,283 | -0.8558 | -0.8920 | 0.0362 | 44.7583 | 44.9685 | 4,226 | {"missed_above_limit": 52, "vetoed": 5} | 0 | 5 |
| 5 | T1 | common | 4,288 | 4,288 | -0.9792 | -0.8902 | -0.0891 | 43.1203 | 44.9627 | 4,231 | {"missed_above_limit": 52, "vetoed": 5} | 0 | 0 |
| 5 | C1 | equal | 4,288 | 4,284 | -0.4953 | -0.8935 | 0.3982 | 21.9188 | 44.9580 | 2,109 | {"missed_above_limit": 25, "no_confirmation": 2149, "vetoed": 1} | 0 | 4 |
| 5 | C1 | common | 4,288 | 4,288 | -0.5778 | -0.8902 | 0.3123 | 20.9422 | 44.9627 | 2,113 | {"missed_above_limit": 25, "no_confirmation": 2149, "vetoed": 1} | 0 | 0 |
| 10 | T1 | equal | 4,261 | 4,260 | -0.4619 | -0.4335 | -0.0284 | 45.5399 | 46.5258 | 4,204 | {"missed_above_limit": 52, "vetoed": 4} | 0 | 1 |
| 10 | T1 | common | 4,261 | 4,261 | -0.5490 | -0.4342 | -0.1148 | 45.7170 | 46.5149 | 4,205 | {"missed_above_limit": 52, "vetoed": 4} | 0 | 0 |
| 10 | C1 | equal | 4,261 | 4,261 | -0.3953 | -0.4342 | 0.0389 | 21.8728 | 46.5149 | 2,096 | {"missed_above_limit": 25, "no_confirmation": 2139, "vetoed": 1} | 0 | 0 |
| 10 | C1 | common | 4,261 | 4,261 | -0.4258 | -0.4342 | 0.0084 | 22.0605 | 46.5149 | 2,096 | {"missed_above_limit": 25, "no_confirmation": 2139, "vetoed": 1} | 0 | 0 |
| 20 | T1 | equal | 4,222 | 4,219 | 0.5393 | 0.5670 | -0.0277 | 49.5378 | 50.1067 | 4,163 | {"missed_above_limit": 52, "vetoed": 4} | 0 | 3 |
| 20 | T1 | common | 4,222 | 4,222 | 0.4599 | 0.5808 | -0.1209 | 49.6447 | 50.1421 | 4,166 | {"missed_above_limit": 52, "vetoed": 4} | 0 | 0 |
| 20 | C1 | equal | 4,222 | 4,222 | 0.1301 | 0.5808 | -0.4507 | 24.1592 | 50.1421 | 2,080 | {"missed_above_limit": 25, "no_confirmation": 2116, "vetoed": 1} | 0 | 0 |
| 20 | C1 | common | 4,222 | 4,222 | 0.0981 | 0.5808 | -0.4827 | 23.9934 | 50.1421 | 2,080 | {"missed_above_limit": 25, "no_confirmation": 2116, "vetoed": 1} | 0 | 0 |

### Cost 50 bps

- Baseline buy fills: 7,008; new-entry fills: 4,295; additions excluded: 2,713

| H | Arm | Scope | Opportunities | Arm rows | Arm mean % | Baseline mean % | Mean delta pp | Arm win % | Baseline win % | Filled rows | Non-fills | Unknown | Censored |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| 5 | T1 | equal | 4,277 | 4,272 | -1.1381 | -1.1852 | 0.0472 | 42.6732 | 42.7200 | 4,214 | {"missed_above_limit": 53, "vetoed": 5} | 0 | 5 |
| 5 | T1 | common | 4,277 | 4,277 | -1.2713 | -1.1807 | -0.0905 | 40.5191 | 42.7169 | 4,219 | {"missed_above_limit": 53, "vetoed": 5} | 0 | 0 |
| 5 | C1 | equal | 4,277 | 4,274 | -0.6748 | -1.1867 | 0.5119 | 20.7768 | 42.7000 | 2,105 | {"missed_above_limit": 26, "no_confirmation": 2142, "vetoed": 1} | 0 | 3 |
| 5 | C1 | common | 4,277 | 4,277 | -0.7525 | -1.1807 | 0.4282 | 19.4763 | 42.7169 | 2,108 | {"missed_above_limit": 26, "no_confirmation": 2142, "vetoed": 1} | 0 | 0 |
| 10 | T1 | equal | 4,250 | 4,247 | -0.7319 | -0.7600 | 0.0281 | 44.0782 | 44.9965 | 4,190 | {"missed_above_limit": 53, "vetoed": 4} | 0 | 3 |
| 10 | T1 | common | 4,250 | 4,250 | -0.8625 | -0.7532 | -0.1093 | 43.4588 | 44.9882 | 4,193 | {"missed_above_limit": 53, "vetoed": 4} | 0 | 0 |
| 10 | C1 | equal | 4,250 | 4,249 | -0.6108 | -0.7502 | 0.1395 | 21.1579 | 44.9988 | 2,090 | {"missed_above_limit": 26, "no_confirmation": 2132, "vetoed": 1} | 0 | 1 |
| 10 | C1 | common | 4,250 | 4,250 | -0.6596 | -0.7532 | 0.0936 | 20.8000 | 44.9882 | 2,091 | {"missed_above_limit": 26, "no_confirmation": 2132, "vetoed": 1} | 0 | 0 |
| 20 | T1 | equal | 4,211 | 4,207 | 0.2496 | 0.2859 | -0.0363 | 48.5857 | 49.0849 | 4,150 | {"missed_above_limit": 53, "vetoed": 4} | 0 | 4 |
| 20 | T1 | common | 4,211 | 4,211 | 0.1930 | 0.3036 | -0.1105 | 48.4683 | 49.1095 | 4,154 | {"missed_above_limit": 53, "vetoed": 4} | 0 | 0 |
| 20 | C1 | equal | 4,211 | 4,211 | -0.0990 | 0.3036 | -0.4026 | 23.3674 | 49.1095 | 2,074 | {"missed_above_limit": 26, "no_confirmation": 2110, "vetoed": 1} | 0 | 0 |
| 20 | C1 | common | 4,211 | 4,211 | -0.1109 | 0.3036 | -0.4145 | 23.1774 | 49.1095 | 2,074 | {"missed_above_limit": 26, "no_confirmation": 2110, "vetoed": 1} | 0 | 0 |

Predeclared matched-order T1/C1 screen (20-session equal-hold, 25/50 bps):

| Arm | Count ok | 25 bps screen | 50 bps directional | Paired no material regression | Disposition |
|---|---|---|---|---|---|
| T1 | True | False | False | True | rejected_for_this_milestone |
| C1 | True | False | False | False | rejected_for_this_milestone |

## Uncertainty and limitations

Deterministic circular block bootstrap over decision-day order (20-session blocks, 1,000 resamples, seed 20261226) is reported in JSON/CSV for primary 20-session missed-winner means and timing deltas.

- Exploratory reconstructed corrected Nifty 500 history; incomplete point-in-time membership/identity/actions/calendar and static October 2026 Industry proxy; no unseen walk-forward validation.
- Bootstrap intervals resample decision-day order (20 observed decision days per block, not necessarily 20 consecutive exchange sessions); point estimates are evening-weighted day means and are descriptive, not row-weighted deltas.
- Normalized missed-winner outcomes use a sleeve slot budget of 2.5% of baseline equity (₹1,00,000 fallback in isolated fixtures) rather than one share, because fixed delivery charges distort a single-share return. This is a disclosed post-review methodology correction; see the PRD deviation note.
- Missed-winner and timing figures are normalized opportunity diagnostics, not portfolio P&L, not avoidable profit and not a promotion signal. No cash, replacement, compounding or tax modeling is performed.
- Partial 2026 is isolated in year tables; benchmarks/alpha are out of scope and remain owned by backtest reporting. No scheduled/paper/broker/live change.

## Evidence files

- `phase3_unfilled_orders.csv` — SHA-256 `06b41a37dec2b37ac47da26190fc65ee6be4af345977712bcb122c8dec056611`
- `phase3_missed_winners.csv` — SHA-256 `3751eb633d4e7b01aa9ea3badf25b8945b59bd6acda83dae4d1684b8ffd7e075`
- `phase3_entry_timing.csv` — SHA-256 `69961ea6cc0b05fa642208a14b1e6fc519fdcbb4e1d679ce82dc8194b6823dcf`
- `phase3_selection_evidence.csv` — SHA-256 `23ac1c237df7efdbb274a2035ef5098be4a8d309d830762ba7f02887cd632cad`
- `phase3_backtest_arms.csv` — SHA-256 `0ddcba5600113c22af4ad11cd60a84a59ede8a7dc9f49eb50e13a19aef784b8a`
