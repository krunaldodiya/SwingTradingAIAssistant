# 2015–2026 matched portfolio and capital-utilization study

Retrospective research, 2015-01-01 through 2026-12-14 (2026 is partial); not promotion evidence. ₹1,000,000 starting capital, long-only, same retained Nifty 200 cohort and data, prior-close order selection and next-open execution, with control stop exits modeled intraday and estimated liquidation fees in NAV. Nominal 25, 50 and 100 bps round-trip cost scenarios. Rotation uses four staggered sleeves; simulated fills are complete, subject to open/gap constraints.

The fixed-cohort universe is survivorship-biased; point-in-time membership is incomplete, prices are adjusted, and distributions/demergers remain unresolved. Historical eligibility and actual execution are not verified. The hypotheses were declared after observing earlier tests. These limitations prevent a reliable performance or promotion claim. No candidate clears all three independent improvements over its own family baseline at any tested cost.

## Matched results at 25 bps

| Model | Net CAGR % | Win % | Max drawdown % | Mean / median exposure % | Idle / full sessions | Mean holdings | Worst 252 sessions % | Longest completed recovery sessions |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| swing-growth-v3 | 8.90 | 40.84 | -33.04 | 70.3 / 85.5 | 285 / 825 | 5.6 | -25.20 | 1498 |
| swing-growth-v4 | 10.20 | 40.72 | -31.76 | 63.1 / 83.1 | 579 / 798 | 5.0 | -30.22 | 1458 |
| fast | 16.79 | 47.07 | -31.63 | 68.5 / 68.7 | 1 / 0 | 13.3 | -20.83 | 545 |
| fast_guard | 16.07 | 45.25 | -26.01 | 61.8 / 62.1 | 1 / 0 | 14.3 | -16.98 | 695 |
| fast_40 | 14.27 | 47.72 | -30.85 | 60.9 / 60.8 | 1 / 0 | 13.3 | -23.21 | 545 |
| breadth | 15.89 | 53.33 | -21.15 | 64.7 / 66.5 | 1 / 0 | 13.7 | -13.28 | 651 |
| breadth_buffer | 16.00 | 53.66 | -21.32 | 65.3 / 67.1 | 1 / 0 | 13.7 | -13.34 | 650 |
| breadth_narrow75 | 17.08 | 53.90 | -25.67 | 70.9 / 71.1 | 1 / 0 | 13.5 | -15.45 | 594 |
| breadth_40 | 15.58 | 54.08 | -25.58 | 60.5 / 60.2 | 1 / 0 | 14.1 | -16.41 | 501 |
| defensive | 9.66 | 53.75 | -13.73 | 38.8 / 41.9 | 1 / 0 | 14.4 | -7.92 | 651 |
| defensive_recovery | 13.48 | 53.35 | -17.01 | 52.9 / 59.5 | 1 / 0 | 14.3 | -11.77 | 651 |
| defensive_40 | 10.05 | 54.80 | -16.70 | 38.8 / 39.9 | 1 / 0 | 15.2 | -10.30 | 501 |

| Model | Worst calendar year | Calendar return % |
|---|---:|---:|
| swing-growth-v3 | 2015 | -17.07 |
| swing-growth-v4 | 2015 | -17.44 |
| fast | 2015 | -10.68 |
| fast_guard | 2015 | -8.28 |
| fast_40 | 2025 | -10.68 |
| breadth | 2018 | -3.86 |
| breadth_buffer | 2018 | -3.62 |
| breadth_narrow75 | 2025 | -5.03 |
| breadth_40 | 2016 | -5.84 |
| defensive | 2018 | -3.07 |
| defensive_recovery | 2018 | -4.85 |
| defensive_40 | 2018 | -2.01 |

Win rate counts fee-inclusive instrument-level flat-to-flat closed episodes aggregated across sleeves. Open positions are excluded. Same-open cross-sleeve transfers stay in one episode, but gross simulated transaction fees remain. Idle means no invested value; fully deployed means cash/NAV ≤ 1% with a position. Exposure is gross close-marked stock value / NAV after estimated exit fees, so exposure and cash percentages can slightly exceed 100% in total without leverage. Recovery counts sessions, and an unfinished drawdown is excluded from completed recovery.

## Cost stress and higher deployment

| Model | Cost bps | CAGR % | Win % | Drawdown % | Mean cash % | Fees ₹ | Turnover ₹ |
|---|---:|---:|---:|---:|---:|---:|---:|
| swing-growth-v3 | 25 | 8.90 | 40.84 | -33.04 | 29.8 | 360,278 | 288,222,070 |
| swing-growth-v3 | 50 | 6.62 | 39.86 | -40.72 | 29.7 | 617,515 | 247,005,880 |
| swing-growth-v3 | 100 | 3.25 | 39.98 | -50.59 | 29.6 | 969,436 | 193,887,283 |
| swing-growth-v4 | 25 | 10.20 | 40.72 | -31.76 | 37.0 | 337,460 | 269,967,962 |
| swing-growth-v4 | 50 | 7.67 | 40.67 | -40.42 | 36.9 | 567,093 | 226,837,037 |
| swing-growth-v4 | 100 | 3.01 | 39.82 | -51.58 | 36.9 | 836,616 | 167,323,274 |
| fast | 25 | 16.79 | 47.07 | -31.63 | 31.6 | 306,966 | 245,573,060 |
| fast | 50 | 15.76 | 45.32 | -32.79 | 31.6 | 569,243 | 227,697,178 |
| fast | 100 | 13.88 | 43.42 | -35.04 | 31.6 | 1,001,108 | 200,221,625 |
| fast_guard | 25 | 16.07 | 45.25 | -26.01 | 38.3 | 291,589 | 233,271,013 |
| fast_guard | 50 | 14.92 | 45.36 | -27.44 | 38.4 | 537,769 | 215,107,593 |
| fast_guard | 100 | 12.80 | 41.39 | -30.30 | 38.5 | 925,213 | 185,042,693 |
| breadth | 25 | 15.89 | 53.33 | -21.15 | 35.4 | 260,032 | 208,025,536 |
| breadth | 50 | 14.91 | 52.60 | -22.69 | 35.5 | 485,343 | 194,137,369 |
| breadth | 100 | 12.99 | 50.81 | -25.49 | 35.6 | 849,848 | 169,969,590 |
| breadth_buffer | 25 | 16.00 | 53.66 | -21.32 | 34.8 | 255,365 | 204,292,113 |
| breadth_buffer | 50 | 15.06 | 52.52 | -22.71 | 34.8 | 477,794 | 191,117,784 |
| breadth_buffer | 100 | 13.17 | 50.72 | -25.61 | 34.9 | 839,642 | 167,928,415 |
| breadth_narrow75 | 25 | 17.08 | 53.90 | -25.67 | 29.2 | 280,655 | 224,523,688 |
| breadth_narrow75 | 50 | 16.10 | 52.89 | -25.85 | 29.2 | 524,700 | 209,880,089 |
| breadth_narrow75 | 100 | 14.15 | 50.75 | -28.67 | 29.3 | 919,170 | 183,833,998 |
| defensive | 25 | 9.66 | 53.75 | -13.73 | 61.3 | 109,036 | 87,228,587 |
| defensive | 50 | 9.10 | 53.04 | -14.63 | 61.4 | 209,616 | 83,846,411 |
| defensive | 100 | 7.96 | 49.92 | -16.54 | 61.6 | 386,919 | 77,383,746 |
| defensive_recovery | 25 | 13.48 | 53.35 | -17.01 | 47.1 | 202,179 | 161,743,570 |
| defensive_recovery | 50 | 12.59 | 52.65 | -18.36 | 47.2 | 379,940 | 151,976,115 |
| defensive_recovery | 100 | 10.88 | 49.77 | -20.90 | 47.4 | 675,258 | 135,051,523 |

Breadth narrow75 changes only the narrow-market target from 50% to 75%; broad-market target remains 100%. At 25 bps it increases mean exposure from 64.7% to 70.9% and CAGR by 1.19 percentage points, while drawdown worsens by 4.51 points and crosses the 25% ceiling. At 100 bps its win rate is lower than Breadth. These matched simulations isolate the rule change within this dataset, but do not establish future causality.

## Monthly trade episodes and holdings

| Model | Months with 1 new episode | Months with 20–30 new episodes | Total new episodes | Mean holdings |
|---|---:|---:|---:|---:|
| swing-growth-v3 | 4 | 0 | 865 | 5.6 |
| swing-growth-v4 | 5 | 0 | 789 | 5.0 |
| fast | 0 | 0 | 749 | 13.3 |
| fast_guard | 1 | 0 | 804 | 14.3 |
| fast_40 | 17 | 0 | 521 | 13.3 |
| breadth | 6 | 0 | 628 | 13.7 |
| breadth_buffer | 4 | 0 | 628 | 13.7 |
| breadth_narrow75 | 4 | 0 | 616 | 13.5 |
| breadth_40 | 19 | 0 | 442 | 14.1 |
| defensive | 5 | 0 | 652 | 14.4 |
| defensive_recovery | 4 | 0 | 654 | 14.3 |
| defensive_40 | 20 | 0 | 471 | 15.2 |

These are instrument flat-to-positive episodes, including repeat entries in different months, not raw signals or recommendations; sleeve transfers are netted. Monthly figures and turnover are in [the monthly CSV](portfolio_utilization_monthly.csv); the final month is partial. There is no trade quota.

## Exposure and returns by prior-close regime

Regime uses prior session cohort median 20-session return > 2% for rally, < −2% for bear, and otherwise sideways. Daily return is the mean daily portfolio return in the regime, not an annualized regime CAGR. Entry-regime win rates classify closed episodes by the regime at entry. Counts represent the observed sessions, not independent events.

| Model | Regime | Sessions | Mean exposure % | Mean daily return bps | Closed episodes / win % |
|---|---|---:|---:|---:|---:|
| swing-growth-v3 | rally | 1255 | 92.3 | 4.90 | 432 / 40.3 |
| swing-growth-v3 | sideways | 973 | 75.9 | 5.07 | 425 / 41.4 |
| swing-growth-v3 | bear | 732 | 25.3 | 0.61 | 0 / 0.0 |
| swing-growth-v4 | rally | 1255 | 88.9 | 5.50 | 462 / 37.0 |
| swing-growth-v4 | sideways | 973 | 63.3 | 5.88 | 319 / 46.1 |
| swing-growth-v4 | bear | 732 | 18.5 | 0.37 | 0 / 0.0 |
| fast | rally | 1255 | 69.3 | 10.46 | 318 / 47.5 |
| fast | sideways | 973 | 68.2 | 6.49 | 234 / 44.0 |
| fast | bear | 732 | 67.6 | 1.01 | 181 / 50.3 |
| fast_guard | rally | 1255 | 66.6 | 9.64 | 319 / 46.7 |
| fast_guard | sideways | 973 | 62.0 | 6.12 | 252 / 44.4 |
| fast_guard | bear | 732 | 53.1 | 1.38 | 218 / 44.0 |
| fast_40 | rally | 1255 | 61.8 | 8.00 | 233 / 48.9 |
| fast_40 | sideways | 973 | 60.7 | 6.33 | 147 / 48.3 |
| fast_40 | bear | 732 | 59.8 | 1.46 | 125 / 44.8 |
| breadth | rally | 1255 | 70.6 | 8.98 | 239 / 59.8 |
| breadth | sideways | 973 | 64.8 | 6.81 | 209 / 52.2 |
| breadth | bear | 732 | 54.4 | 1.36 | 167 / 45.5 |
| breadth_buffer | rally | 1255 | 71.3 | 9.17 | 235 / 60.9 |
| breadth_buffer | sideways | 973 | 65.5 | 6.77 | 215 / 53.5 |
| breadth_buffer | bear | 732 | 54.8 | 1.28 | 165 / 43.6 |
| breadth_narrow75 | rally | 1255 | 73.9 | 10.00 | 234 / 58.5 |
| breadth_narrow75 | sideways | 973 | 70.5 | 7.55 | 204 / 52.5 |
| breadth_narrow75 | bear | 732 | 66.3 | 0.66 | 165 / 49.1 |
| breadth_40 | rally | 1255 | 62.4 | 8.69 | 162 / 56.2 |
| breadth_40 | sideways | 973 | 61.4 | 7.81 | 148 / 54.1 |
| breadth_40 | bear | 732 | 56.0 | -0.01 | 119 / 51.3 |
| defensive | rally | 1255 | 43.0 | 5.21 | 267 / 59.2 |
| defensive | sideways | 973 | 39.6 | 4.11 | 216 / 52.3 |
| defensive | bear | 732 | 30.5 | 1.27 | 157 / 46.5 |
| defensive_recovery | rally | 1255 | 60.5 | 7.12 | 267 / 58.1 |
| defensive_recovery | sideways | 973 | 54.4 | 5.83 | 216 / 52.3 |
| defensive_recovery | bear | 732 | 38.0 | 1.86 | 158 / 46.8 |
| defensive_40 | rally | 1255 | 40.3 | 5.45 | 205 / 60.0 |
| defensive_40 | sideways | 973 | 40.3 | 4.88 | 149 / 51.7 |
| defensive_40 | bear | 732 | 34.1 | 0.43 | 104 / 49.0 |

## Cash drivers and diagnostics

Rotation target weights deliberately reserve cash in narrow or defensive regimes. Actual exposure also differs from target because of staggered review dates, cash reservations, integer sizing, gap limits and price changes. The following counts are sleeve review/execution events, not unique portfolio signals; a difference between desired and planned buys cannot be attributed to one cause from these records. Control signal and plan counts include portfolio constraints and held names.

| Model | Reviews or signal sessions | Zero-target or zero-ranked | Mean target weight % (reviews) | Desired / planned buys (reviews) | Missing open / gap skips |
|---|---:|---:|---:|---:|---:|
| swing-growth-v3 | 2959 | 1323 | — | — | 0 / 13 |
| swing-growth-v4 | 2959 | 1468 | — | — | 0 / 14 |
| fast | 592 | 0 | 99.7 | 4289 / 2886 | 0 / 43 |
| fast_guard | 592 | 0 | 81.8 | 4285 / 3359 | 0 / 47 |
| fast_40 | 296 | 0 | 99.6 | 2379 / 1532 | 0 / 19 |
| breadth | 592 | 0 | 81.8 | 4250 / 3354 | 0 / 40 |
| breadth_buffer | 592 | 0 | 81.8 | 4164 / 2701 | 0 / 33 |
| breadth_narrow75 | 592 | 0 | 90.8 | 4371 / 3229 | 0 / 39 |
| breadth_40 | 296 | 0 | 81.1 | 2320 / 1794 | 0 / 22 |
| defensive | 592 | 0 | 40.9 | 3561 / 3561 | 0 / 45 |
| defensive_recovery | 592 | 0 | 56.9 | 3775 / 3674 | 0 / 45 |
| defensive_40 | 296 | 0 | 40.5 | 1994 / 1994 | 0 / 27 |

Gap/stop rejects in controls combine both reasons. More detailed evidence is in [diagnostics](portfolio_diagnostics.csv), [daily utilization](portfolio_utilization_daily.csv), [round trips](portfolio_round_trips.csv), [fills](portfolio_fills.csv), [open positions](portfolio_open_positions.csv), [results including annual returns and quality metrics](portfolio_research.json), and [independent gates](portfolio_gates.json). [Hypotheses and execution assumptions](portfolio_hypotheses.md) describe the variants. Cash association alone does not prove missed returns.

No strategy is promoted. Accurate historical constituents, instrument identity and corporate-action/entitlement-adjusted total-return data remain necessary; chronological out-of-sample validation is deferred by current scope. The 25–30% objective has not been demonstrated.
