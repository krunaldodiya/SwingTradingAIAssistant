# Phase 3.3–3.5 exits, profit taking, trims, retention and losing-month attribution

**Status: exploratory reconstructed-history research only (26 December 2026 IST). No promotion, default switch, scheduled paper, broker or live change; no baseline/strategy/policy change.**

Window 2015-01-01–2026-12-14 (2,961 sessions, corrected Nifty 500, Rotation-4 Selective Sizing, ₹10,00,000, 25/50 bps; partial 2026 isolated).

## Full-account arm results (primary)

Frozen engine with only the pre-registered review target-weight transform; no ranking, cash, cost or execution changes. Bootstrap intervals are deterministic circular 20-session block resamples (1,000 draws, seed 20261226).

| Account | Cost | Ending equity ₹ | Net CAGR % | Win % | Max DD % | Recovery sessions | Mean exp % | Median exp % | 95–100% sessions | Fees ₹ | Turnover ₹ | Closed trips | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| BASELINE_R4 | 25 | 5,223,817.0607 | 14.8326 | 46.6914 | 26.1853 | 651 | 70.3182 | 78.0891 | 5.9439 | 881,095.3693 | 437,725,111.9900 | 1,345 | baseline |
| BASELINE_R4 | 50 | 4,056,376.8485 | 12.4283 | 44.7094 | 28.7967 | 700 | 70.2482 | 78.0419 | 5.9102 | 1,264,040.2315 | 371,086,676.8200 | 1,342 | baseline |
| PROFIT_TRIM_TRAIL20_15 | 25 | 4,307,166.5382 | 12.9939 | 47.7110 | 24.4765 | 496 | 66.9695 | 72.3913 | 1.1145 | 927,853.2418 | 431,575,242.7800 | 1,398 | rejected_for_this_milestone; ΔCAGR=-1.8387pp ΔWin=1.0196pp ΔDD=1.7088pp |
| PROFIT_TRIM_TRAIL20_15 | 50 | 3,115,087.6756 | 9.9721 | 45.3830 | 27.6565 | 704 | 66.9049 | 72.5778 | 1.1483 | 1,273,462.4244 | 353,397,921.4000 | 1,397 | rejected_for_this_milestone; ΔCAGR=-2.4561pp ΔWin=0.6736pp ΔDD=1.1402pp |
| EXIT_TRAIL20_LOSS_10 | 25 | 4,731,971.8431 | 13.8866 | 42.2561 | 25.3513 | 651 | 67.1150 | 75.5000 | 3.4786 | 1,045,617.0169 | 517,207,840.8900 | 1,640 | rejected_for_this_milestone; ΔCAGR=-0.9460pp ΔWin=-4.4354pp ΔDD=0.8340pp |
| EXIT_TRAIL20_LOSS_10 | 50 | 3,467,207.2171 | 10.9618 | 39.9390 | 28.5758 | 705 | 67.0271 | 75.5770 | 3.4448 | 1,452,428.2929 | 419,732,792.1800 | 1,640 | rejected_for_this_milestone; ΔCAGR=-1.4665pp ΔWin=-4.7704pp ΔDD=0.2209pp |
| RETAIN_TOP20_REPLACEMENT | 25 | 5,524,503.4246 | 15.3715 | 46.2979 | 26.0948 | 411 | 71.5181 | 80.4958 | 9.2199 | 811,084.1054 | 404,955,597.2100 | 1,175 | rejected_for_this_milestone; ΔCAGR=0.5389pp ΔWin=-0.3936pp ΔDD=0.0904pp |
| RETAIN_TOP20_REPLACEMENT | 50 | 4,382,437.3160 | 13.1578 | 45.1031 | 27.0901 | 426 | 71.4478 | 80.5114 | 8.7470 | 1,181,367.5240 | 349,762,826.3600 | 1,164 | rejected_for_this_milestone; ΔCAGR=0.7295pp ΔWin=0.3937pp ΔDD=1.7066pp |

Arm dispositions and transform activity:

- **PROFIT_TRIM_TRAIL20_15**: `rejected_for_this_milestone`; continuation_candidate=False; 25bps: triggers=2827, changed_days=1370, unavailable=127, no_candidate=0, no_new_target=0, missing_rank=0; 50bps: triggers=2822, changed_days=1365, unavailable=127, no_candidate=0, no_new_target=0, missing_rank=0; failed gates=["25:cagr_below_15pct", "25:cagr_regressed_1pp", "50:cagr_below_15pct", "50:drawdown_above_25pct", "50:cagr_regressed_1pp"]; promotion=none; continuation requires separate pre-registered validation.
- **EXIT_TRAIL20_LOSS_10**: `rejected_for_this_milestone`; continuation_candidate=False; 25bps: triggers=1856, changed_days=1123, unavailable=146, no_candidate=0, no_new_target=0, missing_rank=0; 50bps: triggers=1855, changed_days=1120, unavailable=146, no_candidate=0, no_new_target=0, missing_rank=0; failed gates=["25:cagr_below_15pct", "25:drawdown_above_25pct", "25:win_regressed_1pp", "50:cagr_below_15pct", "50:drawdown_above_25pct", "50:cagr_regressed_1pp", "50:win_regressed_1pp", "25:no_material_improvement"]; promotion=none; continuation requires separate pre-registered validation.
- **RETAIN_TOP20_REPLACEMENT**: `rejected_for_this_milestone`; continuation_candidate=False; 25bps: triggers=1175, changed_days=1175, unavailable=0, no_candidate=1786, no_new_target=0, missing_rank=0; 50bps: triggers=1182, changed_days=1182, unavailable=0, no_candidate=1779, no_new_target=0, missing_rank=0; failed gates=["25:drawdown_above_25pct", "50:cagr_below_15pct", "50:drawdown_above_25pct", "25:no_material_improvement"]; promotion=none; continuation requires separate pre-registered validation.

## Annual counts and bootstrap uncertainty

Complete years are 2015–2025 (11 years); partial 2026 is isolated. Annual counts use complete years only.

| Account | Cost | Positive years | ≥1% years | ≥2% years | ≥5% years | Worst year % | Best year % | CAGR 95% CI % | Max DD 95% CI % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| BASELINE_R4 | 25 | 7 / 11 | 7 | 7 | 5 | -10.5141 | 74.7280 | 3.6275 to 27.7947 | 19.3876 to 50.4553 |
| BASELINE_R4 | 50 | 7 / 11 | 5 | 5 | 5 | -12.1182 | 68.7900 | 1.3965 to 25.1865 | 20.0013 to 53.7431 |
| PROFIT_TRIM_TRAIL20_15 | 25 | 7 / 11 | 7 | 7 | 5 | -10.6965 | 56.2714 | 3.2793 to 24.4120 | 18.1970 to 47.2707 |
| PROFIT_TRIM_TRAIL20_15 | 50 | 7 / 11 | 6 | 5 | 5 | -12.5215 | 50.5515 | 0.4906 to 21.1862 | 19.4627 to 51.7477 |
| EXIT_TRAIL20_LOSS_10 | 25 | 7 / 11 | 6 | 6 | 5 | -11.9775 | 76.8517 | 3.5217 to 25.9872 | 18.5369 to 49.4986 |
| EXIT_TRAIL20_LOSS_10 | 50 | 6 / 11 | 5 | 5 | 4 | -14.1302 | 73.3873 | 0.8320 to 22.6628 | 19.9066 to 54.0961 |
| RETAIN_TOP20_REPLACEMENT | 25 | 7 / 11 | 7 | 7 | 5 | -9.3073 | 67.0803 | 4.1191 to 28.8549 | 19.5826 to 51.0178 |
| RETAIN_TOP20_REPLACEMENT | 50 | 7 / 11 | 7 | 6 | 5 | -10.7907 | 65.1064 | 1.9497 to 26.6322 | 20.5818 to 53.5241 |

## Drawdown windows

| Account | Cost | Peak | Trough | Recovery | Peak→trough sessions | Trough→recovery sessions | Peak→recovery sessions |
|---|---:|---|---|---|---:|---:|---:|
| BASELINE_R4 | 25 | 2018-01-23 | 2020-03-23 | 2020-09-14 | 532 | 119 | 651 |
| BASELINE_R4 | 50 | 2018-01-23 | 2020-03-23 | 2020-11-23 | 532 | 168 | 700 |
| PROFIT_TRIM_TRAIL20_15 | 25 | 2018-09-07 | 2020-03-23 | 2020-09-14 | 377 | 119 | 496 |
| PROFIT_TRIM_TRAIL20_15 | 50 | 2018-01-23 | 2020-03-23 | 2020-11-27 | 532 | 172 | 704 |
| EXIT_TRAIL20_LOSS_10 | 25 | 2018-01-23 | 2020-03-23 | 2020-09-14 | 532 | 119 | 651 |
| EXIT_TRAIL20_LOSS_10 | 50 | 2018-01-23 | 2020-03-23 | 2020-12-01 | 532 | 173 | 705 |
| RETAIN_TOP20_REPLACEMENT | 25 | 2015-08-19 | 2016-06-24 | 2017-04-21 | 208 | 203 | 411 |
| RETAIN_TOP20_REPLACEMENT | 50 | 2015-08-19 | 2016-06-24 | 2017-05-15 | 208 | 218 | 426 |

## Losing-month attribution including open holdings

FIFO monthly attribution reconciles NAV change to existing-holdings and new-purchase components minus fees; open-holdings contribution is unrealized_change_existing + unrealized_new_end, with month-end open positions and invested value from daily reconstruction. Recovery sessions are sessions after a losing month to reach pre-month NAV, or n/a if unrecovered.

| Account | Cost | Losing months | Existing component ₹ | New purchases ₹ | Fees ₹ | Realized existing ₹ | Realized new ₹ | Unrealized existing ₹ | Unrealized new ₹ | Open-holdings unrealized ₹ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| BASELINE_R4 | 25 | 65 | -2,782,360.9400 | -1,770,956.0000 | 381,750.4902 | 322,763.3033 | -895,387.9900 | -3,105,124.2433 | -875,568.0100 | -3,980,692.2533 |
| BASELINE_R4 | 50 | 67 | -2,332,607.0900 | -1,516,098.8600 | 572,093.5344 | 310,589.4167 | -774,637.5400 | -2,643,196.5067 | -741,461.3200 | -3,384,657.8267 |
| PROFIT_TRIM_TRAIL20_15 | 25 | 64 | -1,903,264.4100 | -1,525,754.9800 | 372,336.6431 | -60,736.5600 | -650,251.9500 | -1,842,527.8500 | -875,503.0300 | -2,718,030.8800 |
| PROFIT_TRIM_TRAIL20_15 | 50 | 67 | -1,548,789.3300 | -1,252,810.0600 | 550,140.0719 | 44,546.8700 | -563,455.2100 | -1,593,336.2000 | -689,354.8500 | -2,282,691.0500 |
| EXIT_TRAIL20_LOSS_10 | 25 | 66 | -1,929,424.1900 | -2,235,161.0500 | 499,620.4530 | 1,171,615.8967 | -1,963,586.4700 | -3,101,040.0867 | -271,574.5800 | -3,372,614.6667 |
| EXIT_TRAIL20_LOSS_10 | 50 | 68 | -1,560,347.3800 | -1,793,553.2800 | 730,178.7114 | 1,020,422.8300 | -1,616,456.5800 | -2,580,770.2100 | -177,096.7000 | -2,757,866.9100 |
| RETAIN_TOP20_REPLACEMENT | 25 | 64 | -3,218,157.6200 | -1,736,404.1700 | 351,552.2804 | 397,226.5000 | -824,949.1800 | -3,615,384.1200 | -911,454.9900 | -4,526,839.1100 |
| RETAIN_TOP20_REPLACEMENT | 50 | 68 | -2,675,718.7600 | -1,559,916.0900 | 551,731.6827 | 453,602.7667 | -769,582.9900 | -3,129,321.5267 | -790,333.1000 | -3,919,654.6267 |

| Account | Cost | Losing months | Recovered | Unrecovered | Median recovery | Mean recovery | Max recovery | Avg month-end open positions | Max month-end open positions | Avg month-end invested ₹ | Max abs residual ₹ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| BASELINE_R4 | 25 | 65 | 65 | 0 | 26 | 75.5385 | 483 | 13 | 20 | 1,327,671.1669 | 0.0000 |
| BASELINE_R4 | 50 | 67 | 67 | 0 | 34 | 93.6269 | 558 | 12.9254 | 19 | 1,136,666.4967 | 0.0000 |
| PROFIT_TRIM_TRAIL20_15 | 25 | 64 | 64 | 0 | 19.0000 | 72.9844 | 483 | 12.9844 | 18 | 1,097,955.0519 | 0.0000 |
| PROFIT_TRIM_TRAIL20_15 | 50 | 67 | 67 | 0 | 26 | 91.8358 | 557 | 13.0746 | 19 | 921,819.3718 | 0.0000 |
| EXIT_TRAIL20_LOSS_10 | 25 | 66 | 66 | 0 | 24.5000 | 80.0455 | 562 | 12.5606 | 19 | 1,136,336.8867 | 0.0000 |
| EXIT_TRAIL20_LOSS_10 | 50 | 68 | 67 | 1 | 28 | 91.6269 | 543 | 12.5294 | 19 | 955,794.9212 | 0.0000 |
| RETAIN_TOP20_REPLACEMENT | 25 | 64 | 64 | 0 | 27.5000 | 75.1250 | 480 | 13.2500 | 20 | 1,317,484.0541 | 0.0000 |
| RETAIN_TOP20_REPLACEMENT | 50 | 68 | 68 | 0 | 29.0000 | 84.2647 | 557 | 13.2353 | 20 | 1,137,766.5557 | 0.0000 |

Per-month rows (account, cost, month, NAV, components, realized/unrealized splits, open holdings, fees, residual and recovery sessions) are in `phase3_losing_month_attribution.csv` and the JSON artifact.

## Limitations

- Exploratory reconstructed corrected Nifty 500 history; incomplete point-in-time membership/identity/actions/calendar and static October 2026 Industry proxy; no unseen walk-forward validation.
- Transform rules are deterministic at review close using only the amended feature-panel adjusted closes; missing/misaligned/non-finite history and retained uncertain/unresolved corporate-action span days leave the baseline target unchanged and are counted as unavailable. No benchmark alpha claim; #592 owns benchmark reporting.
- Bootstrap intervals resample daily returns in deterministic circular 20-session blocks and are approximate descriptive intervals, not forward confidence guarantees.
- No promotion; every arm requires separate pre-registered future validation even if a gate were met. No scheduled paper, broker, order/GTT or live change.

## Evidence files

- `phase3_exit_arm_summary.csv` — SHA-256 `ea8bfa32b1d3a8c9659e1b5c9d9f4928fc4e8f8af4b66c52118f0551f72ef51c`
- `phase3_exit_transform_stats.csv` — SHA-256 `08ad8659edf5a6793b623a2ac6bf3cde0db4306352b6481f16adabc61f63abc9`
- `phase3_losing_month_attribution.csv` — SHA-256 `22189535250dc58efe2791e8187c4f65c3fe3707ff882a58fa756164bbc1f472`
