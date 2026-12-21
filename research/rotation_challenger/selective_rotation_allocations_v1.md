# Selective Sizing rotating allocation-count experiment

Status: **EXPLORATORY_RECONSTRUCTED_HISTORY** · research only · issue #561 · PR reference separate

This experiment compares 1, 2, 3, 4, 5, 6 and 10 equal rotating capital allocations for the original Selective Sizing strategy. Rotation-4 is the frozen baseline and the existing pooled Selective Sizing and Rank-First Daily arms remain separate controls. No default profile, scheduled paper task, broker path or live behavior changed.

## Scope, data and cost assumptions

- Window: **2015-01-01 through 2026-12-14** (2,961 exchange sessions; 2026 is partial through 14 December 2026).
- Starting capital: ₹1,000,000; no holdings; long-only cash equity; no leverage
- Costs: standard modeled Angel One NSE delivery tariff (`25 bps` scenario, extra=0) and standard + 25 bps round-trip stress (`50 bps` scenario, extra=25). Cost components are recomputed from actual fills using the frozen tariff and reconciled to fill charges.
- Primary panel: corrected Nifty 500 (recovered quotes, split/abbreviated actions, custody/calendar restoration, 3-notice amendment). Secondary panels: matched reconstructed symmetric Nifty 500 and Nifty 200. Corrected and symmetric results are kept separate.
- **Data limitations:** historical membership is incomplete and reconstructed (Nifty 200 lacks dated lists on 1,546 of 2,961 sessions, 1,415 derived; longest common any-overlay interval 17 August 2023–14 December 2026, 825 rows; one full official anchor on 19 October 2026 and 2,959 fallback rows). The only retained classification is the static October 2026 Industry field, used for the two-per-industry-per-sleeve label and reported sector-proxy concentration diagnostics for all sessions; the rotating experiment does not apply the pooled planner's 25% portfolio sector cap, and there is no independent dated sector map. Corporate-action/identity evidence is partial. All results are exploratory reconstructed history, not point-in-time validated, walk-forward or out-of-sample performance. No universe/profile winner is declared and no promotion occurs.
- **Disclosure records:** the global software-engineering handbook index was unavailable in this environment; the repository canonical adapter and local policies were applied. Gross-before-cost arms remove the full modeled tariff and recompute trigger flags from the zero-cost Daily reference rather than merely subtracting fees from net results. Actual loaded simulation module hashes are recorded in metadata.source_fingerprints and match the current worktree; each panel records both a context metadata hash and a content data hash covering raw/adjusted bars and dated orders, rankings, regimes, actions, locks, blocked sets, transfers, bonus restrictions, marks and identities.

## Baseline parity (Rotation-4 mandatory proof)

### Corrected Nifty 500

| Cost | Curve exact | Fills exact | Audit row exact | Saved metrics match | Rounded reference match | Status |
|---:|---|---|---|---|---|---|
| 25 | True | True | True | True | {'ending_equity_inr': True, 'net_cagr_pct': True, 'win_rate_pct': True, 'max_drawdown_pct': True, 'mean_exposure_pct': True} | PASS |
| 50 | True | True | True | True | {'ending_equity_inr': True, 'net_cagr_pct': True, 'win_rate_pct': True, 'max_drawdown_pct': True} | PASS |

Rotation-4 uses the unchanged original phases `(0,5,10,15)` and reproduces full curve/fill arrays, retained hashes/metrics, corrected audit row, annual balances, allocation sleeve cash/NAV and transaction charges exactly. See `rotation_allocations_parity.csv` / evidence JSON for the detailed checks.

### Symmetric reconstructed Nifty 500

| Cost | Curve exact | Fills exact | Audit row exact | Saved metrics match | Rounded reference match | Status |
|---:|---|---|---|---|---|---|
| 25 | True | True | n/a | True | n/a | PASS |
| 50 | True | True | n/a | True | n/a | PASS |

Rotation-4 uses the unchanged original phases `(0,5,10,15)` and reproduces full curve/fill arrays and retained hashes/metrics exactly; symmetric panels have no corrected audit row and retained balances reconcile. See `rotation_allocations_parity.csv` / evidence JSON for the detailed checks.

### Symmetric reconstructed Nifty 200

| Cost | Curve exact | Fills exact | Audit row exact | Saved metrics match | Rounded reference match | Status |
|---:|---|---|---|---|---|---|
| 25 | True | True | n/a | True | n/a | PASS |
| 50 | True | True | n/a | True | n/a | PASS |

Rotation-4 uses the unchanged original phases `(0,5,10,15)` and reproduces full curve/fill arrays and retained hashes/metrics exactly; symmetric panels have no corrected audit row and retained balances reconcile. See `rotation_allocations_parity.csv` / evidence JSON for the detailed checks.

## Existing pooled Selective Sizing and Rank-First Daily controls (retained evidence)

These controls come from the retained corrected/symmetric evidence JSON because this experiment changes only the rotating allocation count. They are not silently re-run or merged into the rotation results; Rotation-4 is the frozen rotating baseline and is verified against this retained evidence above.

Panel | Source | Account | Net CAGR % | Win rate % | Max DD % | Mean invested % | Ending equity ₹ | Fees ₹ | Turnover ₹
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| corrected_nifty500 | selective_sizing_corrected_comparison_v1.json | rank-first-daily@0 | 13.7128 | 47.1074 | 26.9625 | 69.07 | 4,646,370.06 | 850,070.10 | 406,000,474.82 |
| corrected_nifty500 | selective_sizing_corrected_comparison_v1.json | rank-first-daily@25 | 11.3206 | 45.1156 | 29.3027 | 69.01 | 3,603,602.14 | 1,206,146.80 | 344,899,550.64 |
| corrected_nifty500 | selective_sizing_corrected_comparison_v1.json | selective-sizing-pooled@0 | 13.1376 | 44.8376 | 34.9687 | 74.13 | 4,373,106.39 | 1,028,351.97 | 732,159,686.32 |
| corrected_nifty500 | selective_sizing_corrected_comparison_v1.json | selective-sizing-pooled@25 | 8.6969 | 41.5459 | 42.0854 | 74.06 | 2,709,698.67 | 1,462,196.75 | 529,182,294.84 |
| corrected_nifty500 | selective_sizing_corrected_comparison_v1.json | selective-sizing-rotating@0 | 14.8326 | 46.6914 | 26.1853 | 70.32 | 5,223,817.06 | 881,095.37 | 437,725,111.99 |
| corrected_nifty500 | selective_sizing_corrected_comparison_v1.json | selective-sizing-rotating@25 | 12.4283 | 44.7094 | 28.7967 | 70.25 | 4,056,376.85 | 1,264,040.23 | 371,086,676.82 |
| symmetric_nifty500 | selective_sizing_pooled_comparison_v1.json | rank-first-daily@0 | 14.5550 | 46.8852 | 27.5747 | 68.48 | 5,074,812.95 | 893,810.19 | 449,691,182.37 |
| symmetric_nifty500 | selective_sizing_pooled_comparison_v1.json | rank-first-daily@25 | 12.0289 | 45.5894 | 30.5754 | 68.44 | 3,887,461.76 | 1,288,209.70 | 380,957,483.81 |
| symmetric_nifty500 | selective_sizing_pooled_comparison_v1.json | selective-sizing-pooled@0 | 15.4259 | 46.1260 | 28.1584 | 73.56 | 5,555,719.15 | 1,312,506.10 | 994,305,359.27 |
| symmetric_nifty500 | selective_sizing_pooled_comparison_v1.json | selective-sizing-pooled@25 | 10.5645 | 43.5142 | 30.9448 | 73.50 | 3,321,693.84 | 1,896,822.68 | 715,590,571.21 |
| symmetric_nifty500 | selective_sizing_pooled_comparison_v1.json | selective-sizing-rotating@0 | 14.9749 | 46.7159 | 27.0216 | 69.43 | 5,301,710.26 | 897,293.35 | 458,162,533.05 |
| symmetric_nifty500 | selective_sizing_pooled_comparison_v1.json | selective-sizing-rotating@25 | 12.6665 | 45.9016 | 30.4986 | 69.38 | 4,160,326.04 | 1,301,842.44 | 389,137,273.97 |
| symmetric_nifty200 | selective_sizing_pooled_comparison_v1.json | rank-first-daily@0 | 9.3272 | 45.2493 | 36.0158 | 69.51 | 2,903,591.23 | 645,783.99 | 267,917,939.00 |
| symmetric_nifty200 | selective_sizing_pooled_comparison_v1.json | rank-first-daily@25 | 7.2338 | 43.4619 | 38.8814 | 69.37 | 2,304,469.41 | 888,858.19 | 232,451,085.14 |
| symmetric_nifty200 | selective_sizing_pooled_comparison_v1.json | selective-sizing-pooled@0 | 9.3903 | 45.9054 | 38.7385 | 74.38 | 2,923,701.15 | 730,786.12 | 480,212,280.99 |
| symmetric_nifty200 | selective_sizing_pooled_comparison_v1.json | selective-sizing-pooled@25 | 5.0013 | 42.4769 | 48.3559 | 74.34 | 1,792,046.23 | 1,058,972.54 | 365,195,899.15 |
| symmetric_nifty200 | selective_sizing_pooled_comparison_v1.json | selective-sizing-rotating@0 | 9.8949 | 45.3346 | 37.8706 | 70.62 | 3,089,048.83 | 648,216.26 | 271,239,862.93 |
| symmetric_nifty200 | selective_sizing_pooled_comparison_v1.json | selective-sizing-rotating@25 | 7.3590 | 42.1550 | 41.0745 | 70.52 | 2,336,834.78 | 879,230.16 | 229,286,748.96 |

## Side-by-side comparison

### Corrected Nifty 500 · 25 bps standard modeled delivery tariff

| Metric | Rotation-1 | Rotation-2 | Rotation-3 | Rotation-4 | Rotation-5 | Rotation-6 | Rotation-10 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Net CAGR % | 13.1189 | 13.2166 | 13.8543 | 14.8326 | 13.8003 | 12.7719 | 13.4707 |
| Gross CAGR before costs % | 18.9548 | 17.8479 | 18.3150 | 19.3501 | 18.1787 | 16.9663 | 17.4906 |
| Win rate % | 44.1515 | 46.5589 | 47.0548 | 46.6914 | 45.2153 | 45.9848 | 47.4855 |
| Maximum drawdown % | 37.0642 | 32.9666 | 28.9215 | 26.1853 | 26.6752 | 28.3948 | 29.4089 |
| Ending capital ₹ | 4,364,457.46 | 4,409,719.62 | 4,715,952.80 | 5,223,817.06 | 4,689,285.02 | 4,207,099.27 | 4,529,482.66 |
| Average capital utilization % | 74.79 | 72.80 | 71.40 | 70.32 | 69.22 | 68.12 | 65.39 |
| Total fees ₹ | 1,039,733.38 | 912,905.85 | 860,038.96 | 881,095.37 | 827,831.26 | 775,047.28 | 719,669.24 |
| Gross turnover ₹ | 741,135,868.91 | 547,708,353.24 | 454,013,076.51 | 437,725,111.99 | 364,806,978.46 | 304,808,280.80 | 232,375,923.25 |
| Average holding days (sessions) | 15.16 | 20.71 | 24.82 | 28.63 | 31.81 | 35.13 | 45.15 |
| Average unique symbols | 10.14 | 11.30 | 12.07 | 12.74 | 13.23 | 13.86 | 15.71 |
| Positive complete years | 7 | 6 | 7 | 7 | 7 | 6 | 7 |
| Recovery duration (peak→recovery sessions) | 727 | 705 | 700 | 651 | 653 | 700 | 704 |
| Sharpe (rf=0) | 0.762 | 0.782 | 0.821 | 0.875 | 0.832 | 0.786 | 0.835 |
| Sortino (rf=0) | 1.048 | 1.078 | 1.126 | 1.200 | 1.134 | 1.070 | 1.137 |
| Profit factor | 1.367 | 1.458 | 1.568 | 1.629 | 1.612 | 1.611 | 1.782 |
| Average winning trade ₹ | 11,577.69 | 11,933.02 | 12,848.40 | 15,168.15 | 15,019.59 | 13,505.11 | 13,895.79 |
| Average losing trade ₹ | -6,695.85 | -7,129.36 | -7,281.12 | -8,153.73 | -7,689.33 | -7,138.87 | -7,050.71 |
| Reward-to-risk ratio | 1.729 | 1.674 | 1.765 | 1.860 | 1.953 | 1.892 | 1.971 |
| Expectancy per trade ₹ | 1,372.19 | 1,745.88 | 2,190.80 | 2,735.59 | 2,578.58 | 2,354.22 | 2,895.84 |
| Calmar ratio | 0.354 | 0.401 | 0.479 | 0.566 | 0.517 | 0.450 | 0.458 |
| Max consecutive losing trades/days/months | 16/9/6 | 16/15/7 | 13/15/7 | 14/10/5 | 17/10/5 | 22/10/5 | 19/10/7 |
| Worst / median / best complete-year return % | -14.14 / 2.30 / 62.66 | -11.90 / 1.75 / 67.68 | -10.74 / 0.84 / 67.17 | -10.51 / 2.77 / 74.73 | -10.05 / 3.90 / 67.92 | -8.44 / 5.15 / 60.59 | -7.06 / 5.47 / 64.86 |
| Rolling 1y min / median CAGR % | -23.62 / 9.30 | -21.53 / 7.55 | -18.05 / 7.69 | -17.45 / 9.88 | -17.28 / 8.98 | -17.87 / 6.69 | -18.54 / 7.24 |
| Rolling 3y min / median CAGR % | -7.72 / 18.49 | -6.77 / 17.81 | -4.96 / 18.23 | -2.88 / 17.41 | -3.95 / 16.03 | -5.94 / 15.95 | -5.37 / 15.61 |
| Rolling 5y min / median CAGR % | -5.26 / 15.44 | -4.79 / 16.01 | -3.51 / 16.72 | -1.34 / 18.54 | -1.70 / 16.39 | -2.97 / 14.55 | -2.48 / 15.21 |
| Performance excluding 2021 CAGR % | 10.00 | 9.40 | 10.11 | 10.71 | 10.01 | 9.36 | 9.84 |
| FD 7.5% final ₹ / strategy excess ₹ | 2,373,776 / 1,990,682 | 2,373,776 / 2,035,944 | 2,373,776 / 2,342,177 | 2,373,776 / 2,850,041 | 2,373,776 / 2,315,509 | 2,373,776 / 1,833,323 | 2,373,776 / 2,155,707 |
| Transaction costs % average equity | 53.7859 | 45.7877 | 41.6923 | 38.0472 | 38.2647 | 39.3588 | 35.6394 |
| Closed round trips | 2,086 | 1,671 | 1,477 | 1,345 | 1,254 | 1,183 | 1,034 |
| 25% or lower DD ceiling | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL |

### Corrected Nifty 500 · 50 bps (standard + 25 bps stress)

| Metric | Rotation-1 | Rotation-2 | Rotation-3 | Rotation-4 | Rotation-5 | Rotation-6 | Rotation-10 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Net CAGR % | 8.8775 | 9.6194 | 10.9934 | 12.4283 | 11.5436 | 10.6820 | 11.7833 |
| Gross CAGR before costs % | 18.9548 | 17.8479 | 18.3150 | 19.3501 | 18.1787 | 16.9663 | 17.4906 |
| Win rate % | 41.6507 | 43.3174 | 45.0205 | 44.7094 | 43.6204 | 44.4444 | 46.3035 |
| Maximum drawdown % | 42.8583 | 37.3547 | 32.1271 | 28.7967 | 29.1729 | 32.0711 | 31.5610 |
| Ending capital ₹ | 2,763,992.35 | 2,997,736.94 | 3,479,031.74 | 4,056,376.85 | 3,690,865.09 | 3,364,117.56 | 3,786,795.89 |
| Average capital utilization % | 74.76 | 72.73 | 71.32 | 70.25 | 69.11 | 68.07 | 65.26 |
| Total fees ₹ | 1,493,548.65 | 1,297,689.84 | 1,233,664.70 | 1,264,040.23 | 1,149,126.40 | 1,047,484.50 | 934,518.63 |
| Gross turnover ₹ | 542,479,403.53 | 422,750,083.77 | 374,284,429.47 | 371,086,676.82 | 311,990,797.93 | 264,243,822.33 | 206,821,964.83 |
| Average holding days (sessions) | 15.15 | 20.63 | 24.92 | 28.65 | 31.86 | 35.11 | 45.39 |
| Average unique symbols | 10.12 | 11.29 | 12.03 | 12.72 | 13.25 | 13.80 | 15.70 |
| Positive complete years | 5 | 5 | 5 | 7 | 6 | 6 | 7 |
| Recovery duration (peak→recovery sessions) | 1,359 | 750 | 728 | 700 | 706 | 731 | 727 |
| Sharpe (rf=0) | 0.556 | 0.604 | 0.679 | 0.755 | 0.717 | 0.677 | 0.747 |
| Sortino (rf=0) | 0.758 | 0.826 | 0.926 | 1.032 | 0.974 | 0.918 | 1.013 |
| Profit factor | 1.238 | 1.315 | 1.430 | 1.508 | 1.498 | 1.492 | 1.658 |
| Average winning trade ₹ | 8,649.26 | 9,552.08 | 10,702.43 | 13,022.62 | 12,957.18 | 11,818.80 | 12,447.41 |
| Average losing trade ₹ | -4,986.63 | -5,549.78 | -6,128.85 | -6,984.51 | -6,694.32 | -6,338.23 | -6,475.23 |
| Reward-to-risk ratio | 1.734 | 1.721 | 1.746 | 1.865 | 1.936 | 1.865 | 1.922 |
| Expectancy per trade ₹ | 692.81 | 991.96 | 1,448.67 | 1,960.56 | 1,877.74 | 1,731.56 | 2,286.61 |
| Calmar ratio | 0.207 | 0.258 | 0.342 | 0.432 | 0.396 | 0.333 | 0.373 |
| Max consecutive losing trades/days/months | 15/9/7 | 20/15/7 | 15/15/7 | 14/10/7 | 17/10/7 | 22/10/5 | 17/11/7 |
| Worst / median / best complete-year return % | -17.36 / -1.06 / 56.20 | -13.48 / -1.96 / 60.52 | -12.58 / -1.54 / 64.10 | -12.12 / 0.92 / 68.79 | -11.19 / 2.18 / 65.46 | -10.23 / 3.61 / 60.04 | -8.25 / 4.22 / 61.84 |
| Rolling 1y min / median CAGR % | -26.44 / 4.51 | -23.46 / 3.91 | -19.28 / 4.68 | -18.54 / 7.24 | -19.19 / 6.85 | -19.67 / 4.20 | -20.19 / 5.62 |
| Rolling 3y min / median CAGR % | -11.75 / 13.13 | -9.91 / 13.35 | -7.31 / 14.97 | -4.82 / 15.10 | -5.69 / 13.72 | -8.08 / 13.23 | -6.79 / 13.61 |
| Rolling 5y min / median CAGR % | -9.12 / 11.06 | -7.85 / 12.22 | -5.72 / 13.59 | -3.22 / 16.04 | -3.50 / 14.12 | -4.86 / 12.35 | -3.94 / 13.48 |
| Performance excluding 2021 CAGR % | 5.52 | 5.97 | 7.23 | 8.49 | 7.74 | 7.14 | 8.22 |
| FD 7.5% final ₹ / strategy excess ₹ | 2,373,776 / 390,216 | 2,373,776 / 623,961 | 2,373,776 / 1,105,256 | 2,373,776 / 1,682,601 | 2,373,776 / 1,317,089 | 2,373,776 / 990,342 | 2,373,776 / 1,413,020 |
| Transaction costs % average equity | 104.3840 | 83.6614 | 72.5567 | 64.2320 | 62.0860 | 61.2069 | 51.9372 |
| Closed round trips | 2,084 | 1,676 | 1,466 | 1,342 | 1,254 | 1,179 | 1,028 |
| 25% or lower DD ceiling | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL |

### Symmetric reconstructed Nifty 500 · 25 bps standard modeled delivery tariff

| Metric | Rotation-1 | Rotation-2 | Rotation-3 | Rotation-4 | Rotation-5 | Rotation-6 | Rotation-10 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Net CAGR % | 15.3144 | 14.5940 | 16.0055 | 14.9749 | 15.3250 | 14.9091 | 14.2467 |
| Gross CAGR before costs % | 20.7198 | 19.0839 | 20.1844 | 19.2874 | 19.4583 | 18.8235 | 17.9590 |
| Win rate % | 46.1970 | 45.3901 | 47.4831 | 46.7159 | 46.6667 | 47.7598 | 48.4013 |
| Maximum drawdown % | 29.5153 | 28.9617 | 29.3604 | 27.0216 | 26.8370 | 26.7557 | 25.2371 |
| Ending capital ₹ | 5,491,869.35 | 5,095,501.09 | 5,898,518.61 | 5,301,710.26 | 5,497,906.45 | 5,265,577.74 | 4,913,946.12 |
| Average capital utilization % | 74.02 | 71.97 | 70.62 | 69.43 | 68.43 | 67.55 | 64.70 |
| Total fees ₹ | 1,303,066.53 | 1,022,707.99 | 969,513.66 | 897,293.35 | 901,313.76 | 853,980.18 | 758,189.49 |
| Gross turnover ₹ | 986,072,832.92 | 657,058,681.31 | 557,500,819.28 | 458,162,533.05 | 431,418,519.92 | 371,264,259.76 | 255,164,479.61 |
| Average holding days (sessions) | 15.66 | 21.48 | 26.46 | 30.44 | 34.27 | 38.14 | 49.09 |
| Average unique symbols | 9.82 | 10.87 | 11.60 | 12.26 | 12.79 | 13.35 | 14.94 |
| Positive complete years | 5 | 6 | 8 | 9 | 9 | 8 | 8 |
| Recovery duration (peak→recovery sessions) | n/a | 701 | 705 | 700 | 696 | 700 | 417 |
| Sharpe (rf=0) | 0.879 | 0.859 | 0.937 | 0.898 | 0.918 | 0.907 | 0.894 |
| Sortino (rf=0) | 1.209 | 1.179 | 1.287 | 1.228 | 1.256 | 1.240 | 1.220 |
| Profit factor | 1.357 | 1.441 | 1.618 | 1.602 | 1.638 | 1.675 | 1.839 |
| Average winning trade ₹ | 16,460.08 | 16,537.54 | 17,782.41 | 17,601.96 | 19,344.37 | 18,266.80 | 16,993.52 |
| Average losing trade ₹ | -10,411.85 | -9,541.58 | -9,938.08 | -9,634.55 | -10,335.77 | -9,969.66 | -8,669.71 |
| Reward-to-risk ratio | 1.581 | 1.733 | 1.789 | 1.827 | 1.872 | 1.832 | 1.960 |
| Expectancy per trade ₹ | 2,002.19 | 2,295.75 | 3,224.47 | 3,089.24 | 3,514.96 | 3,516.01 | 3,751.63 |
| Calmar ratio | 0.519 | 0.504 | 0.545 | 0.554 | 0.571 | 0.557 | 0.565 |
| Max consecutive losing trades/days/months | 17/15/7 | 16/15/7 | 22/15/7 | 14/15/7 | 17/9/7 | 21/9/7 | 11/9/7 |
| Worst / median / best complete-year return % | -8.49 / -1.13 / 75.33 | -9.96 / 3.04 / 68.06 | -12.17 / 6.24 / 68.76 | -12.55 / 2.09 / 65.41 | -11.63 / 2.53 / 64.96 | -10.74 / 3.54 / 63.44 | -7.31 / 8.78 / 60.99 |
| Rolling 1y min / median CAGR % | -19.38 / 10.03 | -21.61 / 9.67 | -19.29 / 11.27 | -16.02 / 10.22 | -15.59 / 10.47 | -15.17 / 8.83 | -16.52 / 10.08 |
| Rolling 3y min / median CAGR % | 0.99 / 17.16 | -1.72 / 18.28 | -1.78 / 20.48 | -1.94 / 18.07 | -0.99 / 17.98 | -1.47 / 17.12 | -0.24 / 17.84 |
| Rolling 5y min / median CAGR % | 2.38 / 19.22 | -0.01 / 17.66 | -0.53 / 19.15 | 0.26 / 17.46 | 1.40 / 17.83 | 0.90 / 16.76 | 0.91 / 16.28 |
| Performance excluding 2021 CAGR % | 12.39 | 11.30 | 12.33 | 11.43 | 11.83 | 11.48 | 10.92 |
| FD 7.5% final ₹ / strategy excess ₹ | 2,373,776 / 3,118,093 | 2,373,776 / 2,721,725 | 2,373,776 / 3,524,743 | 2,373,776 / 2,927,934 | 2,373,776 / 3,124,131 | 2,373,776 / 2,891,802 | 2,373,776 / 2,540,170 |
| Transaction costs % average equity | 50.9014 | 42.7916 | 38.7120 | 37.3656 | 35.6899 | 35.6324 | 34.5261 |
| Closed round trips | 1,959 | 1,551 | 1,331 | 1,218 | 1,125 | 1,049 | 907 |
| 25% or lower DD ceiling | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL |

### Symmetric reconstructed Nifty 500 · 50 bps (standard + 25 bps stress)

| Metric | Rotation-1 | Rotation-2 | Rotation-3 | Rotation-4 | Rotation-5 | Rotation-6 | Rotation-10 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Net CAGR % | 10.6197 | 10.9361 | 12.9254 | 12.6665 | 13.2004 | 12.9414 | 12.8691 |
| Gross CAGR before costs % | 20.7198 | 19.0839 | 20.1844 | 19.2874 | 19.4583 | 18.8235 | 17.9590 |
| Win rate % | 43.4827 | 42.8849 | 46.0150 | 45.9016 | 45.7066 | 45.6023 | 45.7459 |
| Maximum drawdown % | 32.4192 | 33.4912 | 32.6740 | 30.4986 | 29.8133 | 29.1012 | 26.5218 |
| Ending capital ₹ | 3,341,554.32 | 3,457,634.30 | 4,276,049.37 | 4,160,326.04 | 4,402,205.96 | 4,283,286.79 | 4,250,639.06 |
| Average capital utilization % | 73.96 | 71.97 | 70.56 | 69.38 | 68.40 | 67.49 | 64.69 |
| Total fees ₹ | 1,907,643.30 | 1,485,282.59 | 1,416,542.00 | 1,301,842.44 | 1,294,702.05 | 1,194,286.07 | 1,016,802.93 |
| Gross turnover ₹ | 720,464,796.91 | 505,885,547.41 | 452,985,746.04 | 389,137,273.97 | 371,599,224.17 | 322,742,295.12 | 233,848,292.24 |
| Average holding days (sessions) | 15.62 | 21.52 | 26.43 | 30.31 | 34.41 | 38.14 | 49.25 |
| Average unique symbols | 9.82 | 10.86 | 11.57 | 12.23 | 12.77 | 13.31 | 14.95 |
| Positive complete years | 5 | 5 | 6 | 7 | 8 | 7 | 8 |
| Recovery duration (peak→recovery sessions) | n/a | 731 | 750 | 727 | 706 | 727 | 707 |
| Sharpe (rf=0) | 0.650 | 0.676 | 0.784 | 0.781 | 0.809 | 0.805 | 0.821 |
| Sortino (rf=0) | 0.885 | 0.920 | 1.070 | 1.064 | 1.102 | 1.095 | 1.118 |
| Profit factor | 1.240 | 1.324 | 1.478 | 1.496 | 1.539 | 1.574 | 1.736 |
| Average winning trade ₹ | 12,204.04 | 12,964.26 | 14,317.75 | 14,762.42 | 16,583.16 | 16,199.60 | 16,030.41 |
| Average losing trade ₹ | -7,571.29 | -7,353.25 | -8,255.95 | -8,372.59 | -9,069.01 | -8,627.62 | -7,788.16 |
| Reward-to-risk ratio | 1.612 | 1.763 | 1.734 | 1.763 | 1.829 | 1.878 | 2.058 |
| Expectancy per trade ₹ | 1,027.56 | 1,359.89 | 2,131.35 | 2,246.76 | 2,655.73 | 2,694.16 | 3,107.85 |
| Calmar ratio | 0.328 | 0.327 | 0.396 | 0.415 | 0.443 | 0.445 | 0.485 |
| Max consecutive losing trades/days/months | 17/15/7 | 16/15/7 | 21/15/7 | 14/11/7 | 18/9/7 | 22/9/7 | 12/9/7 |
| Worst / median / best complete-year return % | -11.29 / -4.78 / 67.57 | -12.84 / -1.58 / 62.97 | -13.64 / 3.37 / 64.18 | -14.15 / 0.73 / 61.21 | -13.59 / 1.32 / 61.23 | -12.06 / 1.47 / 60.21 | -8.35 / 7.86 / 62.04 |
| Rolling 1y min / median CAGR % | -23.07 / 5.01 | -24.33 / 5.82 | -20.70 / 8.07 | -17.90 / 8.19 | -16.84 / 8.31 | -16.78 / 7.11 | -17.21 / 9.03 |
| Rolling 3y min / median CAGR % | -2.37 / 12.43 | -4.67 / 14.12 | -4.27 / 16.79 | -4.21 / 15.61 | -3.08 / 15.87 | -2.89 / 15.17 | -1.58 / 16.04 |
| Rolling 5y min / median CAGR % | -1.16 / 14.82 | -3.11 / 13.87 | -2.87 / 15.96 | -1.88 / 14.92 | -0.43 / 15.39 | -0.71 / 14.77 | -0.28 / 15.10 |
| Performance excluding 2021 CAGR % | 7.77 | 7.74 | 9.33 | 9.21 | 9.78 | 9.56 | 9.37 |
| FD 7.5% final ₹ / strategy excess ₹ | 2,373,776 / 967,778 | 2,373,776 / 1,083,858 | 2,373,776 / 1,902,273 | 2,373,776 / 1,786,550 | 2,373,776 / 2,028,430 | 2,373,776 / 1,909,511 | 2,373,776 / 1,876,863 |
| Transaction costs % average equity | 101.6166 | 80.4097 | 69.5999 | 63.8152 | 59.4679 | 57.1603 | 50.5150 |
| Closed round trips | 1,964 | 1,546 | 1,330 | 1,220 | 1,118 | 1,046 | 905 |
| 25% or lower DD ceiling | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL |

### Symmetric reconstructed Nifty 200 · 25 bps standard modeled delivery tariff

| Metric | Rotation-1 | Rotation-2 | Rotation-3 | Rotation-4 | Rotation-5 | Rotation-6 | Rotation-10 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Net CAGR % | 8.6221 | 9.5575 | 9.8484 | 9.8949 | 10.2166 | 9.6557 | 10.5182 |
| Gross CAGR before costs % | 13.9462 | 14.3974 | 14.4130 | 14.3660 | 14.2308 | 13.6696 | 14.0206 |
| Win rate % | 44.4319 | 45.2015 | 46.5077 | 45.3346 | 44.8384 | 45.7516 | 47.8146 |
| Maximum drawdown % | 40.9859 | 39.6586 | 39.1065 | 37.8706 | 36.4527 | 36.2245 | 31.6720 |
| Ending capital ₹ | 2,687,483.09 | 2,977,548.11 | 3,073,436.20 | 3,089,048.83 | 3,198,867.13 | 3,009,617.92 | 3,305,092.69 |
| Average capital utilization % | 74.98 | 73.01 | 71.64 | 70.62 | 69.62 | 68.81 | 66.34 |
| Total fees ₹ | 711,727.45 | 651,039.62 | 663,372.31 | 648,216.26 | 638,657.30 | 619,392.26 | 602,683.11 |
| Gross turnover ₹ | 463,112,080.92 | 344,447,653.13 | 311,662,801.07 | 271,239,862.93 | 246,431,121.17 | 221,896,138.72 | 180,842,322.11 |
| Average holding days (sessions) | 17.20 | 24.05 | 29.58 | 34.42 | 39.28 | 42.88 | 57.29 |
| Average unique symbols | 9.80 | 10.79 | 11.53 | 12.17 | 12.59 | 13.18 | 14.58 |
| Positive complete years | 7 | 7 | 7 | 7 | 7 | 7 | 7 |
| Recovery duration (peak→recovery sessions) | 793 | 770 | 769 | 768 | 759 | 759 | 757 |
| Sharpe (rf=0) | 0.589 | 0.657 | 0.679 | 0.687 | 0.710 | 0.683 | 0.746 |
| Sortino (rf=0) | 0.801 | 0.894 | 0.923 | 0.936 | 0.968 | 0.932 | 1.019 |
| Profit factor | 1.299 | 1.443 | 1.492 | 1.570 | 1.648 | 1.620 | 1.833 |
| Average winning trade ₹ | 7,307.28 | 8,092.83 | 9,056.67 | 9,635.98 | 10,490.43 | 10,290.72 | 11,968.85 |
| Average losing trade ₹ | -4,496.83 | -4,625.06 | -5,278.56 | -5,089.04 | -5,174.03 | -5,358.79 | -5,984.07 |
| Reward-to-risk ratio | 1.625 | 1.750 | 1.716 | 1.893 | 2.028 | 1.920 | 2.000 |
| Expectancy per trade ₹ | 747.96 | 1,123.61 | 1,388.42 | 1,586.49 | 1,849.66 | 1,801.11 | 2,600.04 |
| Calmar ratio | 0.210 | 0.241 | 0.252 | 0.261 | 0.280 | 0.267 | 0.332 |
| Max consecutive losing trades/days/months | 13/9/7 | 17/9/7 | 16/10/9 | 13/12/7 | 16/12/9 | 14/10/7 | 17/10/7 |
| Worst / median / best complete-year return % | -18.26 / 5.52 / 57.98 | -16.05 / 4.55 / 61.66 | -15.47 / 4.82 / 59.99 | -16.16 / 5.14 / 55.09 | -13.97 / 4.16 / 54.19 | -13.10 / 4.82 / 48.83 | -10.29 / 6.12 / 51.61 |
| Rolling 1y min / median CAGR % | -25.12 / 6.54 | -25.51 / 8.42 | -22.20 / 7.84 | -21.27 / 7.59 | -22.79 / 7.92 | -21.66 / 7.10 | -18.33 / 8.21 |
| Rolling 3y min / median CAGR % | -11.34 / 13.72 | -10.13 / 13.22 | -8.48 / 13.66 | -8.89 / 13.44 | -8.36 / 15.18 | -8.06 / 13.36 | -5.21 / 14.81 |
| Rolling 5y min / median CAGR % | -8.69 / 10.03 | -7.91 / 9.80 | -6.15 / 10.99 | -6.04 / 10.68 | -5.68 / 11.55 | -5.12 / 10.97 | -2.95 / 12.79 |
| Performance excluding 2021 CAGR % | 5.06 | 6.44 | 6.59 | 6.78 | 7.01 | 6.76 | 7.51 |
| FD 7.5% final ₹ / strategy excess ₹ | 2,373,776 / 313,707 | 2,373,776 / 603,772 | 2,373,776 / 699,660 | 2,373,776 / 715,273 | 2,373,776 / 825,091 | 2,373,776 / 635,842 | 2,373,776 / 931,317 |
| Transaction costs % average equity | 52.8076 | 46.0489 | 42.7739 | 41.5905 | 40.0043 | 38.9297 | 34.9280 |
| Closed round trips | 1,769 | 1,365 | 1,174 | 1,061 | 959 | 918 | 755 |
| 25% or lower DD ceiling | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL |

### Symmetric reconstructed Nifty 200 · 50 bps (standard + 25 bps stress)

| Metric | Rotation-1 | Rotation-2 | Rotation-3 | Rotation-4 | Rotation-5 | Rotation-6 | Rotation-10 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Net CAGR % | 3.9191 | 6.1993 | 7.0837 | 7.3590 | 8.0521 | 7.9875 | 9.0367 |
| Gross CAGR before costs % | 13.9462 | 14.3974 | 14.4130 | 14.3660 | 14.2308 | 13.6696 | 14.0206 |
| Win rate % | 40.7969 | 42.5018 | 43.3817 | 42.1550 | 44.6392 | 44.6995 | 47.0976 |
| Maximum drawdown % | 50.8626 | 45.1332 | 42.3186 | 41.0745 | 38.4181 | 38.5372 | 33.1668 |
| Ending capital ₹ | 1,583,321.29 | 2,052,317.65 | 2,266,195.99 | 2,336,834.78 | 2,523,676.82 | 2,505,694.08 | 2,812,689.14 |
| Average capital utilization % | 74.89 | 72.92 | 71.52 | 70.52 | 69.53 | 68.71 | 66.25 |
| Total fees ₹ | 1,019,782.99 | 934,517.36 | 944,615.86 | 879,230.16 | 870,230.41 | 834,756.56 | 782,647.20 |
| Gross turnover ₹ | 348,219,703.90 | 282,753,674.79 | 266,580,985.37 | 229,286,748.96 | 217,543,993.23 | 199,379,031.70 | 165,337,370.69 |
| Average holding days (sessions) | 17.08 | 24.01 | 29.73 | 34.52 | 38.85 | 42.85 | 57.08 |
| Average unique symbols | 9.79 | 10.79 | 11.55 | 12.17 | 12.59 | 13.13 | 14.58 |
| Positive complete years | 6 | 5 | 6 | 6 | 6 | 6 | 7 |
| Recovery duration (peak→recovery sessions) | 1,881 | 1,568 | 810 | 790 | 768 | 769 | 758 |
| Sharpe (rf=0) | 0.319 | 0.461 | 0.517 | 0.537 | 0.581 | 0.583 | 0.658 |
| Sortino (rf=0) | 0.429 | 0.623 | 0.698 | 0.726 | 0.788 | 0.792 | 0.895 |
| Profit factor | 1.103 | 1.248 | 1.317 | 1.385 | 1.470 | 1.486 | 1.680 |
| Average winning trade ₹ | 5,457.26 | 6,558.91 | 7,751.48 | 8,231.36 | 8,738.35 | 9,134.57 | 10,523.89 |
| Average losing trade ₹ | -3,410.60 | -3,883.58 | -4,511.15 | -4,329.95 | -4,791.98 | -4,970.07 | -5,575.25 |
| Reward-to-risk ratio | 1.600 | 1.689 | 1.718 | 1.901 | 1.824 | 1.838 | 1.888 |
| Expectancy per trade ₹ | 207.21 | 554.67 | 808.59 | 965.27 | 1,247.85 | 1,334.63 | 2,007.06 |
| Calmar ratio | 0.077 | 0.137 | 0.167 | 0.179 | 0.210 | 0.207 | 0.272 |
| Max consecutive losing trades/days/months | 13/12/9 | 19/12/9 | 16/12/9 | 13/12/7 | 16/12/9 | 14/10/7 | 17/10/7 |
| Worst / median / best complete-year return % | -21.42 / 1.31 / 52.26 | -18.42 / -0.82 / 55.03 | -17.68 / 2.21 / 54.16 | -18.40 / 2.10 / 50.50 | -14.87 / 2.30 / 51.26 | -14.70 / 2.94 / 48.69 | -11.20 / 5.00 / 49.96 |
| Rolling 1y min / median CAGR % | -27.45 / 2.47 | -27.10 / 5.20 | -24.34 / 4.65 | -22.86 / 4.84 | -24.04 / 5.34 | -22.75 / 4.75 | -19.40 / 6.60 |
| Rolling 3y min / median CAGR % | -14.90 / 9.02 | -12.69 / 10.07 | -10.62 / 10.76 | -11.26 / 10.95 | -9.67 / 12.68 | -9.63 / 12.07 | -6.23 / 13.05 |
| Rolling 5y min / median CAGR % | -12.32 / 5.74 | -10.38 / 6.81 | -8.04 / 8.39 | -8.15 / 7.98 | -7.08 / 9.89 | -6.51 / 9.41 | -4.00 / 11.45 |
| Performance excluding 2021 CAGR % | 0.36 | 3.01 | 3.81 | 4.24 | 4.87 | 4.97 | 6.02 |
| FD 7.5% final ₹ / strategy excess ₹ | 2,373,776 / -790,455 | 2,373,776 / -321,458 | 2,373,776 / -107,580 | 2,373,776 / -36,941 | 2,373,776 / 149,901 | 2,373,776 / 131,918 | 2,373,776 / 438,913 |
| Transaction costs % average equity | 102.4138 | 81.5659 | 72.1111 | 66.8124 | 61.9946 | 58.5105 | 49.8451 |
| Closed round trips | 1,782 | 1,367 | 1,171 | 1,058 | 970 | 915 | 758 |
| 25% or lower DD ceiling | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL |

## Independent annual reset simulations

Each January starts a fresh account with ₹10,00,000 cash and zero holdings; reset results are independent simulations, not slices of the continuous curve. Partial 2026 is reported separately and excluded from complete-year counts. Detailed yearly rows are in `rotation_allocations_annual_reset.csv`.

### Corrected Nifty 500 · standard cost 25 bps annual reset summary

| Metric | Rotation-1 | Rotation-2 | Rotation-3 | Rotation-4 | Rotation-5 | Rotation-6 | Rotation-10 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Positive complete years | 6 | 6 | 7 | 6 | 7 | 6 | 6 |
| Complete years | 11 | 11 | 11 | 11 | 11 | 11 | 11 |
| Mean complete-year return % | 12.96 | 12.68 | 13.22 | 13.52 | 12.26 | 10.59 | 11.12 |
| Median complete-year return % | 2.30 | 1.75 | 0.86 | 2.77 | 2.09 | 0.35 | 3.25 |
| Worst complete-year return % | -15.18 | -12.28 | -12.61 | -13.35 | -11.91 | -11.70 | -10.74 |
| Best complete-year return % | 61.02 | 60.96 | 60.24 | 61.07 | 58.92 | 53.04 | 56.29 |
| Partial 2026 return % | 20.08 | 21.75 | 23.56 | 23.09 | 23.01 | 26.24 | 27.10 |
| Mean complete-year max drawdown % | 16.45 | 15.63 | 15.01 | 14.76 | 14.76 | 14.98 | 13.97 |
| Mean complete-year exposure % | 74.06 | 71.74 | 70.04 | 68.67 | 67.54 | 66.18 | 62.47 |
| Complete-year fees sum ₹ | 623,386.44 | 583,956.95 | 563,999.20 | 547,312.38 | 533,193.08 | 517,645.64 | 472,678.18 |
| All-year fees sum incl. partial 2026 ₹ | 674,767.41 | 630,765.64 | 607,910.04 | 590,240.02 | 573,525.63 | 556,684.25 | 507,075.13 |

### Symmetric reconstructed Nifty 500 · standard cost 25 bps annual reset summary

| Metric | Rotation-1 | Rotation-2 | Rotation-3 | Rotation-4 | Rotation-5 | Rotation-6 | Rotation-10 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Positive complete years | 5 | 5 | 6 | 7 | 9 | 9 | 8 |
| Complete years | 11 | 11 | 11 | 11 | 11 | 11 | 11 |
| Mean complete-year return % | 16.41 | 14.86 | 15.86 | 14.96 | 15.44 | 14.54 | 13.77 |
| Median complete-year return % | -1.27 | -0.74 | 1.44 | 1.44 | 2.53 | 3.54 | 3.02 |
| Worst complete-year return % | -10.50 | -10.86 | -13.95 | -15.83 | -14.86 | -14.37 | -12.54 |
| Best complete-year return % | 72.93 | 65.60 | 64.82 | 57.58 | 56.33 | 54.33 | 58.59 |
| Partial 2026 return % | 8.66 | 9.22 | 13.23 | 7.33 | 9.91 | 11.74 | 13.39 |
| Mean complete-year max drawdown % | 14.70 | 14.68 | 15.03 | 15.31 | 15.25 | 15.50 | 14.71 |
| Mean complete-year exposure % | 73.64 | 71.41 | 69.78 | 68.31 | 67.18 | 66.12 | 62.77 |
| Complete-year fees sum ₹ | 606,627.48 | 565,827.45 | 552,636.91 | 536,781.46 | 526,160.37 | 508,925.78 | 467,154.10 |
| All-year fees sum incl. partial 2026 ₹ | 652,243.29 | 608,973.06 | 594,686.79 | 576,789.38 | 566,022.55 | 546,376.74 | 502,684.27 |

### Symmetric reconstructed Nifty 200 · standard cost 25 bps annual reset summary

| Metric | Rotation-1 | Rotation-2 | Rotation-3 | Rotation-4 | Rotation-5 | Rotation-6 | Rotation-10 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Positive complete years | 7 | 7 | 7 | 7 | 7 | 7 | 7 |
| Complete years | 11 | 11 | 11 | 11 | 11 | 11 | 11 |
| Mean complete-year return % | 10.26 | 11.18 | 11.46 | 11.50 | 11.50 | 10.66 | 10.69 |
| Median complete-year return % | 5.07 | 4.00 | 3.75 | 4.90 | 5.43 | 3.57 | 8.47 |
| Worst complete-year return % | -18.29 | -16.05 | -15.48 | -17.07 | -14.15 | -15.11 | -13.88 |
| Best complete-year return % | 55.01 | 60.93 | 57.13 | 51.86 | 47.99 | 44.04 | 40.15 |
| Partial 2026 return % | 11.36 | 10.31 | 5.38 | 3.76 | 2.88 | 1.46 | -1.05 |
| Mean complete-year max drawdown % | 15.22 | 14.58 | 14.10 | 13.98 | 13.96 | 14.01 | 13.11 |
| Mean complete-year exposure % | 74.67 | 72.48 | 70.76 | 69.62 | 68.34 | 67.40 | 63.96 |
| Complete-year fees sum ₹ | 570,532.24 | 526,102.09 | 513,730.09 | 500,053.51 | 487,366.39 | 464,467.35 | 418,274.67 |
| All-year fees sum incl. partial 2026 ₹ | 608,715.66 | 562,910.35 | 550,028.67 | 536,689.18 | 524,136.97 | 500,482.76 | 451,732.55 |

## Transaction costs, turnover and utilization

Cost components are computed per executed fill from the frozen tariff: brokerage, STT, GST, exchange, IPFT, SEBI, stamp duty, DP charges and additional 25 bps stress. Orders, fills and completed instrument round trips are counted separately; planned reservations are compared with next-open fills. Gross-before-cost variants are simulated with zero charges but identical whole-share, liquidity and limit mechanics, so affordability-driven quantity changes are retained. Detailed columns are in `rotation_allocations_summary.csv`.

### Corrected Nifty 500 standard cost key operating metrics

| Metric | Rotation-1 | Rotation-2 | Rotation-3 | Rotation-4 | Rotation-5 | Rotation-6 | Rotation-10 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Gross CAGR before costs % | 18.9548 | 17.8479 | 18.3150 | 19.3501 | 18.1787 | 16.9663 | 17.4906 |
| Net CAGR after costs % | 13.1189 | 13.2166 | 13.8543 | 14.8326 | 13.8003 | 12.7719 | 13.4707 |
| Estimated cost drag pp | 5.8359 | 4.6313 | 4.4607 | 4.5175 | 4.3785 | 4.1944 | 4.0199 |
| Executed purchase orders | 3,701 | 5,160 | 6,136 | 7,027 | 7,766 | 8,441 | 10,314 |
| Executed sale orders | 2,960 | 4,297 | 5,261 | 6,056 | 6,781 | 7,419 | 9,283 |
| Fills | 6,661 | 9,457 | 11,397 | 13,083 | 14,547 | 15,860 | 19,597 |
| Completed round trips | 2,086 | 1,671 | 1,477 | 1,345 | 1,254 | 1,183 | 1,034 |
| Partial purchase orders | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Cancelled/unfilled purchases | 61 | 76 | 105 | 128 | 153 | 153 | 150 |
| Gross turnover ₹ | 741,135,869 | 547,708,353 | 454,013,077 | 437,725,112 | 364,806,978 | 304,808,281 | 232,375,923 |
| Annualized turnover × avg NAV | 32.07 | 22.98 | 18.41 | 15.81 | 14.11 | 12.95 | 9.63 |
| Brokerage ₹ | 123,251.17 | 171,632.39 | 196,154.65 | 213,737.31 | 223,073.79 | 222,427.30 | 207,091.28 |
| STT ₹ | 741,135.87 | 547,708.35 | 454,013.08 | 437,725.11 | 364,806.98 | 304,808.28 | 232,375.92 |
| GST ₹ | 37,070.13 | 49,441.45 | 56,740.84 | 62,627.98 | 66,459.27 | 68,246.95 | 71,679.17 |
| Exchange charges ₹ | 22,752.13 | 16,814.10 | 13,937.75 | 13,437.72 | 11,199.21 | 9,357.31 | 7,133.71 |
| IPFT ₹ | 0.74 | 0.55 | 0.45 | 0.44 | 0.36 | 0.30 | 0.23 |
| SEBI charges ₹ | 741.14 | 547.71 | 454.01 | 437.73 | 364.81 | 304.81 | 232.38 |
| Stamp duty ₹ | 55,582.19 | 41,081.30 | 34,058.18 | 32,809.08 | 27,346.84 | 22,842.33 | 17,396.56 |
| DP charges ₹ | 59,200.00 | 85,680.00 | 104,680.00 | 120,320.00 | 134,580.00 | 147,060.00 | 183,760.00 |
| Additional stress ₹ | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| Total transaction costs ₹ | 1,039,733.38 | 912,905.85 | 860,038.96 | 881,095.37 | 827,831.26 | 775,047.28 | 719,669.24 |
| Costs % average equity | 53.7859 | 45.7877 | 41.6923 | 38.0472 | 38.2647 | 39.3588 | 35.6394 |
| Average cost per executed order ₹ | 156.09 | 96.53 | 75.46 | 67.35 | 56.91 | 48.87 | 36.72 |
| Mean invested % | 74.79 | 72.80 | 71.40 | 70.32 | 69.22 | 68.12 | 65.39 |
| Median invested % | 88.59 | 83.18 | 79.68 | 78.09 | 76.34 | 74.59 | 70.85 |
| Sessions 75–90% | 21.45 | 28.00 | 33.27 | 36.68 | 38.77 | 38.91 | 37.05 |
| Sessions 90–95% | 10.06 | 15.77 | 14.49 | 13.20 | 10.10 | 8.11 | 3.21 |
| Sessions 95–100% | 30.53 | 15.13 | 10.00 | 5.94 | 4.09 | 2.16 | 0.20 |
| Time to first 95% (sessions) | 8 | 9 | 10 | 11 | 12 | 72 | 827 |
| Longest below 95% (sessions) | 63 | 92 | 261 | 410 | 361 | 492 | 1,998 |
| Avg unique symbols held | 10.14 | 11.30 | 12.07 | 12.74 | 13.23 | 13.86 | 15.71 |
| Max symbol concentration % | 15.24 | 14.54 | 14.08 | 14.34 | 13.45 | 13.43 | 14.18 |
| Avg holding days (sessions) | 15.16 | 20.71 | 24.82 | 28.63 | 31.81 | 35.13 | 45.15 |

Unique-holding and concentration columns in this main experiment are symbol-level. Validated issuer-code company counts, issuer concentration, position-overhang causes, multi-allocation profitability and repeated-qualification/accumulation diagnostics are kept separate in `rotation_allocations_diagnostics_v1.md` / `.json` and `rotation_allocations_issuer_identity.csv`.

## Qualification repetition diagnostic (separate from primary selection)

Qualification is membership in the unchanged decision-close breadth shortlist. Streak length uses only sessions up to T; subsequent 5/10/20-session returns start at the next executable open and end at the close of session T+H, with intervening verified share-action multipliers and identity transfers applied (unsupported multipliers/transfers fail closed). This diagnostic never feeds selection; repeated/overlapping observations are controlled by trimmed means (top/bottom 1% removed), symbol-equal-weight means and regime breakdown. Full rows: `rotation_allocations_qualification_streaks.csv`.

## Robustness, regimes and sensitivity

Period summaries are continuous-account slices (holdings/cash carried through) and are not fresh resets; fresh-start sensitivity and rotation-phase-offset sensitivity are reported separately in `rotation_allocations_sensitivity.csv`. Regime and volatility-state returns are conditional compounded returns grouped by prior-close breadth regime and matched Daily reference state. See `rotation_allocations_robustness.csv`.

## Explicit answers to the experiment questions

### Corrected Nifty 500

**25 bps standard modeled delivery tariff**

1. **Is Rotation-5 better than Rotation-4?** CAGR delta -1.0324 pp (regresses); win delta -1.4761 pp (regresses); drawdown improvement -0.4900 pp (tie). Material improvement requires both CAGR and win rate to improve by at least 1 point; here that is False.
2. **Highest net CAGR:** Rotation-4 (14.8326%).
3. **Highest win rate:** Rotation-10 (47.4855%).
4. **Lowest maximum drawdown:** Rotation-4 (26.1853%).
5. **Lowest transaction cost relative to average equity:** Rotation-10 (35.6394%) of average equity.
6. **Best utilization:** by mean invested, Rotation-1 (74.79%); by time in 95–100% band, Rotation-1 (30.53%).
7. **Most consistent annual returns:** Rotation-10 (7/11 positive complete years; worst year -7.06%).
8. **Best risk-adjusted performance by Sharpe (rf=0):** Rotation-4 (0.875).
9. **Higher-cost survival:** standard best net CAGR is Rotation-4; stress best is Rotation-4; same best variant = True. All variants are re-run at stress costs; gross-to-net affordability effects are modeled independently.
10. **Sufficient evidence to change the default profile?** No. Qualifying variants under the absolute 15% fallback floor and 25% drawdown ceiling at this cost: none. No profile is promoted; results are exploratory reconstructed history with incomplete point-in-time membership, static industry/sector proxy, incomplete corporate-action evidence and no verified 10–15 year walk-forward window.

**50 bps (standard + 25 bps stress)**

1. **Is Rotation-5 better than Rotation-4?** CAGR delta -0.8847 pp (tie); win delta -1.0890 pp (regresses); drawdown improvement -0.3761 pp (tie). Material improvement requires both CAGR and win rate to improve by at least 1 point; here that is False.
2. **Highest net CAGR:** Rotation-4 (12.4283%).
3. **Highest win rate:** Rotation-10 (46.3035%).
4. **Lowest maximum drawdown:** Rotation-4 (28.7967%).
5. **Lowest transaction cost relative to average equity:** Rotation-10 (51.9372%) of average equity.
6. **Best utilization:** by mean invested, Rotation-1 (74.76%); by time in 95–100% band, Rotation-1 (30.40%).
7. **Most consistent annual returns:** Rotation-10 (7/11 positive complete years; worst year -8.25%).
8. **Best risk-adjusted performance by Sharpe (rf=0):** Rotation-4 (0.755).
9. **Higher-cost survival:** standard best net CAGR is Rotation-4; stress best is Rotation-4; same best variant = True. All variants are re-run at stress costs; gross-to-net affordability effects are modeled independently.
10. **Sufficient evidence to change the default profile?** No. Qualifying variants under the absolute 15% fallback floor and 25% drawdown ceiling at this cost: none. No profile is promoted; results are exploratory reconstructed history with incomplete point-in-time membership, static industry/sector proxy, incomplete corporate-action evidence and no verified 10–15 year walk-forward window.

### Symmetric reconstructed Nifty 500

**25 bps standard modeled delivery tariff**

1. **Is Rotation-5 better than Rotation-4?** CAGR delta 0.3500 pp (tie); win delta -0.0493 pp (tie); drawdown improvement 0.1846 pp (tie). Material improvement requires both CAGR and win rate to improve by at least 1 point; here that is False.
2. **Highest net CAGR:** Rotation-3 (16.0055%).
3. **Highest win rate:** Rotation-10 (48.4013%).
4. **Lowest maximum drawdown:** Rotation-10 (25.2371%).
5. **Lowest transaction cost relative to average equity:** Rotation-10 (34.5261%) of average equity.
6. **Best utilization:** by mean invested, Rotation-1 (74.02%); by time in 95–100% band, Rotation-1 (29.72%).
7. **Most consistent annual returns:** Rotation-5 (9/11 positive complete years; worst year -11.63%).
8. **Best risk-adjusted performance by Sharpe (rf=0):** Rotation-3 (0.937).
9. **Higher-cost survival:** standard best net CAGR is Rotation-3; stress best is Rotation-5; same best variant = False. All variants are re-run at stress costs; gross-to-net affordability effects are modeled independently.
10. **Sufficient evidence to change the default profile?** No. Qualifying variants under the absolute 15% fallback floor and 25% drawdown ceiling at this cost: none. No profile is promoted; results are exploratory reconstructed history with incomplete point-in-time membership, static industry/sector proxy, incomplete corporate-action evidence and no verified 10–15 year walk-forward window.

**50 bps (standard + 25 bps stress)**

1. **Is Rotation-5 better than Rotation-4?** CAGR delta 0.5339 pp (tie); win delta -0.1950 pp (tie); drawdown improvement 0.6853 pp (tie). Material improvement requires both CAGR and win rate to improve by at least 1 point; here that is False.
2. **Highest net CAGR:** Rotation-5 (13.2004%).
3. **Highest win rate:** Rotation-3 (46.0150%).
4. **Lowest maximum drawdown:** Rotation-10 (26.5218%).
5. **Lowest transaction cost relative to average equity:** Rotation-10 (50.5150%) of average equity.
6. **Best utilization:** by mean invested, Rotation-1 (73.96%); by time in 95–100% band, Rotation-1 (29.85%).
7. **Most consistent annual returns:** Rotation-10 (8/11 positive complete years; worst year -8.35%).
8. **Best risk-adjusted performance by Sharpe (rf=0):** Rotation-10 (0.821).
9. **Higher-cost survival:** standard best net CAGR is Rotation-3; stress best is Rotation-5; same best variant = False. All variants are re-run at stress costs; gross-to-net affordability effects are modeled independently.
10. **Sufficient evidence to change the default profile?** No. Qualifying variants under the absolute 15% fallback floor and 25% drawdown ceiling at this cost: none. No profile is promoted; results are exploratory reconstructed history with incomplete point-in-time membership, static industry/sector proxy, incomplete corporate-action evidence and no verified 10–15 year walk-forward window.

### Symmetric reconstructed Nifty 200

**25 bps standard modeled delivery tariff**

1. **Is Rotation-5 better than Rotation-4?** CAGR delta 0.3216 pp (tie); win delta -0.4962 pp (tie); drawdown improvement 1.4179 pp (improves). Material improvement requires both CAGR and win rate to improve by at least 1 point; here that is False.
2. **Highest net CAGR:** Rotation-10 (10.5182%).
3. **Highest win rate:** Rotation-10 (47.8146%).
4. **Lowest maximum drawdown:** Rotation-10 (31.6720%).
5. **Lowest transaction cost relative to average equity:** Rotation-10 (34.9280%) of average equity.
6. **Best utilization:** by mean invested, Rotation-1 (74.98%); by time in 95–100% band, Rotation-1 (34.45%).
7. **Most consistent annual returns:** Rotation-10 (7/11 positive complete years; worst year -10.29%).
8. **Best risk-adjusted performance by Sharpe (rf=0):** Rotation-10 (0.746).
9. **Higher-cost survival:** standard best net CAGR is Rotation-10; stress best is Rotation-10; same best variant = True. All variants are re-run at stress costs; gross-to-net affordability effects are modeled independently.
10. **Sufficient evidence to change the default profile?** No. Qualifying variants under the absolute 15% fallback floor and 25% drawdown ceiling at this cost: none. No profile is promoted; results are exploratory reconstructed history with incomplete point-in-time membership, static industry/sector proxy, incomplete corporate-action evidence and no verified 10–15 year walk-forward window.

**50 bps (standard + 25 bps stress)**

1. **Is Rotation-5 better than Rotation-4?** CAGR delta 0.6931 pp (tie); win delta 2.4842 pp (improves); drawdown improvement 2.6564 pp (improves). Material improvement requires both CAGR and win rate to improve by at least 1 point; here that is False.
2. **Highest net CAGR:** Rotation-10 (9.0367%).
3. **Highest win rate:** Rotation-10 (47.0976%).
4. **Lowest maximum drawdown:** Rotation-10 (33.1668%).
5. **Lowest transaction cost relative to average equity:** Rotation-10 (49.8451%) of average equity.
6. **Best utilization:** by mean invested, Rotation-1 (74.89%); by time in 95–100% band, Rotation-1 (34.41%).
7. **Most consistent annual returns:** Rotation-10 (7/11 positive complete years; worst year -11.20%).
8. **Best risk-adjusted performance by Sharpe (rf=0):** Rotation-10 (0.658).
9. **Higher-cost survival:** standard best net CAGR is Rotation-10; stress best is Rotation-10; same best variant = True. All variants are re-run at stress costs; gross-to-net affordability effects are modeled independently.
10. **Sufficient evidence to change the default profile?** No. Qualifying variants under the absolute 15% fallback floor and 25% drawdown ceiling at this cost: none. No profile is promoted; results are exploratory reconstructed history with incomplete point-in-time membership, static industry/sector proxy, incomplete corporate-action evidence and no verified 10–15 year walk-forward window.

## Reproduction

Corrected Nifty 500 (run from the repository worktree; the runner script directory is first on Python's import path, so recorded result-affecting modules load from this worktree):

```sh
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_rotation_allocation_experiment.py \
  corrected --output "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-allocations-corrected.json"
```

Symmetric reconstructed Nifty 500 / Nifty 200:

```sh
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_rotation_allocation_experiment.py \
  symmetric --output "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-allocations-symmetric.json"
```

Merge, render Markdown/CSV/dashboard evidence:

```sh
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_rotation_allocation_experiment.py \
  render \
  --corrected "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-allocations-corrected.json" \
  --symmetric "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-allocations-symmetric.json" \
  --output research/rotation_challenger/selective_rotation_allocations_v1.json
```

Separate replay-only diagnostics (same uniform worktree PYTHONPATH):

```sh
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_rotation_allocation_diagnostics.py corrected --output "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-diagnostics-corrected.json"
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_rotation_allocation_diagnostics.py symmetric --output "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-diagnostics-symmetric.json"
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_rotation_allocation_diagnostics.py render --corrected "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-diagnostics-corrected.json" --symmetric "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-diagnostics-symmetric.json" --output research/rotation_challenger/rotation_allocations_diagnostics_v1.json
```

## Artifacts

- `selective_rotation_allocations_v1.json` — complete machine-readable evidence and fingerprints
- `selective_rotation_allocations_v1.md` — this report
- `selective_rotation_allocations_v1.html` — self-contained interactive dashboard with profile, universe, cost, period and annual-reset selectors
- `rotation_allocations_*.csv` — summary, annual reset, monthly/annual returns, costs, utilization, holdings, streaks, robustness, sensitivity and parity tables
