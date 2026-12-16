# Nifty 200 versus Nifty 500

Exploratory comparison over the same 1 January 2015 through 14 December 2026 window, with ₹1 million starting cash, no leverage, prior-close decisions and 25, 50 and 100 bps round-trip modeled costs. The 2026 calendar result is partial. These are fixed official constituent snapshots and unadjusted Bhavcopy prices.

| Universe | Official rows | Admitted | Exclusions |
|---|---:|---:|---|
| nifty200 | 200 | 196 | 1 gaps after first bar, 3 insufficient bars |
| nifty500 | 501 | 475 | 6 gaps after first bar, 13 insufficient bars, 1 no same isin bars, 6 snapshot series not EQ |

Digest validation accepted 3204 archives including warm-up. The paired accounts share the same scored sessions. The retained official files declare the same October 15, 2026 snapshot window end, with Nifty 500 retrieved October 17 and Nifty 200 October 19. A fresh official download failed during this run. The archived snapshots are the source for both cohorts. See the [archive and index checksums](universe_sources.json) and [constituent-level coverage and exclusions](universe_coverage.csv).

ISIN continuity is required. The sample excludes securities with any missing session after their first usable bar. That ex-post completeness filter adds selection bias, and a later listing enters only when its observed history satisfies the strategy gates. The liquidity filter uses at least ₹50 and ₹25 crore median 20-session turnover. The common entry safety check screens recent daily moves over 35%. Industry labels come from the snapshots. Unbooked splits, distributions, demergers and identifier changes can alter returns and rankings. Both cohorts use raw prices to avoid mixing price bases. Results cannot isolate the effect of universe size from selection, differences in constituent composition or these data limitations.

## Matched results at 25 bps

| Model | Nifty 200 CAGR / win / drawdown % | Nifty 500 CAGR / win / drawdown % | CAGR change, pp |
|---|---:|---:|---:|
| swing-growth-v3 | 4.66 / 38.72 / -54.78 | 6.98 / 38.79 / -42.20 | +2.32 |
| swing-growth-v4 | 2.93 / 38.77 / -42.24 | 4.62 / 38.76 / -50.97 | +1.69 |
| fast | 9.28 / 44.74 / -47.66 | 9.41 / 44.88 / -34.79 | +0.13 |
| breadth | 11.40 / 51.42 / -22.85 | 10.80 / 51.31 / -26.67 | -0.60 |
| defensive | 6.83 / 52.40 / -14.88 | 8.30 / 49.86 / -14.46 | +1.47 |
| fast_guard | 8.34 / 44.56 / -35.52 | 9.48 / 43.43 / -27.62 | +1.14 |
| breadth_buffer | 11.41 / 51.09 / -23.31 | 10.92 / 50.00 / -26.93 | -0.49 |
| breadth_narrow75 | 12.24 / 51.71 / -26.34 | 11.86 / 51.47 / -30.20 | -0.38 |
| defensive_recovery | 9.13 / 51.20 / -18.65 | 10.32 / 49.72 / -21.43 | +1.19 |
| fast_downside_rank | 7.69 / 43.93 / -50.51 | 7.12 / 43.27 / -28.57 | -0.57 |
| fast_sma_exit | 4.40 / 29.91 / -50.65 | 6.96 / 33.19 / -34.71 | +2.56 |
| breadth_downside_rank | 10.23 / 49.85 / -29.86 | 9.49 / 49.74 / -27.49 | -0.74 |
| breadth_sma_exit | 5.88 / 26.47 / -25.29 | 8.30 / 27.18 / -27.25 | +2.43 |
| defensive_downside_rank | 6.35 / 48.83 / -16.89 | 6.98 / 49.76 / -17.01 | +0.63 |
| defensive_sma_exit | 3.18 / 26.55 / -12.59 | 5.16 / 27.56 / -13.72 | +1.98 |

Instrument win rate uses completed flat-to-flat episodes across sleeves, with fees. Cash and all daily holdings reconcile to modeled NAV within ₹0.01. Exact comparisons treat absolute changes below 1.00 percentage point as practical ties. The absolute 25% drawdown cap and return bands still apply. The reported regimes use the same prior-close Nifty 500 cohort median 20-session return for both portfolios. Rally is above +2%, bear is below −2%, and sideways includes both boundaries. Each strategy continues to use its own cohort data for decisions.

| Universe and model | CAGR at 25 / 50 / 100 bps % | Mean invested % at 25 | Closed episodes at 25 | Fees at 25, ₹ | Worst calendar year at 25 | Completed recovery sessions at 25 |
|---|---:|---:|---:|---:|---:|---:|
| nifty200 / swing-growth-v3 | 4.66 / 1.69 / -1.63 | 68.8 | 860 | 261,799 | 2018 (-20.97%) | 2185 |
| nifty200 / swing-growth-v4 | 2.93 / 1.12 / -2.90 | 61.7 | 748 | 222,758 | 2016 (-14.26%) | 2186 |
| nifty200 / fast | 9.28 / 8.12 / 6.41 | 68.8 | 713 | 160,040 | 2015 (-17.29%) | 1497 |
| nifty200 / breadth | 11.40 / 10.37 / 8.51 | 63.5 | 599 | 184,717 | 2016 (-11.48%) | 695 |
| nifty200 / defensive | 6.83 / 6.28 / 5.19 | 37.0 | 624 | 85,201 | 2016 (-4.03%) | 704 |
| nifty200 / fast_guard | 8.34 / 7.39 / 5.45 | 60.6 | 763 | 158,805 | 2018 (-13.46%) | 1464 |
| nifty200 / breadth_buffer | 11.41 / 10.41 / 8.63 | 64.1 | 599 | 181,413 | 2016 (-11.10%) | 695 |
| nifty200 / breadth_narrow75 | 12.24 / 11.30 / 9.45 | 70.3 | 586 | 192,680 | 2016 (-13.53%) | 693 |
| nifty200 / defensive_recovery | 9.13 / 8.35 / 6.70 | 51.0 | 623 | 143,994 | 2018 (-5.44%) | 704 |
| nifty200 / fast_downside_rank | 7.69 / 6.58 / 4.43 | 65.8 | 815 | 156,800 | 2016 (-19.99%) | 1486 |
| nifty200 / fast_sma_exit | 4.40 / 2.99 / -0.21 | 58.0 | 1130 | 167,152 | 2015 (-23.45%) | 1530 |
| nifty200 / breadth_downside_rank | 10.23 / 9.22 / 7.62 | 62.5 | 646 | 173,470 | 2016 (-11.78%) | 727 |
| nifty200 / breadth_sma_exit | 5.88 / 4.75 / 2.46 | 40.1 | 1054 | 169,035 | 2016 (-11.71%) | 1444 |
| nifty200 / defensive_downside_rank | 6.35 / 5.71 / 4.52 | 36.6 | 684 | 87,767 | 2018 (-5.50%) | 724 |
| nifty200 / defensive_sma_exit | 3.18 / 2.58 / 1.54 | 20.1 | 1047 | 74,501 | 2016 (-5.41%) | 1439 |
| nifty500 / swing-growth-v3 | 6.98 / 5.33 / 0.94 | 69.4 | 861 | 329,957 | 2016 (-17.06%) | 1515 |
| nifty500 / swing-growth-v4 | 4.62 / 2.08 / -1.53 | 61.6 | 774 | 233,347 | 2022 (-18.80%) | 1605 |
| nifty500 / fast | 9.41 / 8.42 / 6.28 | 66.5 | 791 | 201,543 | 2025 (-13.06%) | 1377 |
| nifty500 / breadth | 10.80 / 9.73 / 7.90 | 61.7 | 688 | 200,795 | 2022 (-9.54%) | 503 |
| nifty500 / defensive | 8.30 / 7.69 / 6.47 | 37.4 | 728 | 106,162 | 2022 (-5.48%) | 587 |
| nifty500 / fast_guard | 9.48 / 8.40 / 6.19 | 58.9 | 868 | 195,671 | 2025 (-12.61%) | 660 |
| nifty500 / breadth_buffer | 10.92 / 10.09 / 8.11 | 62.4 | 690 | 197,837 | 2022 (-9.58%) | 539 |
| nifty500 / breadth_narrow75 | 11.86 / 10.77 / 8.87 | 68.9 | 678 | 220,966 | 2016 (-11.03%) | 541 |
| nifty500 / defensive_recovery | 10.32 / 9.45 / 7.74 | 49.8 | 724 | 171,371 | 2022 (-11.94%) | 695 |
| nifty500 / fast_downside_rank | 7.12 / 6.08 / 3.80 | 63.4 | 996 | 189,812 | 2016 (-15.64%) | 1383 |
| nifty500 / fast_sma_exit | 6.96 / 5.45 / 2.70 | 59.1 | 1196 | 229,554 | 2022 (-16.32%) | 1389 |
| nifty500 / breadth_downside_rank | 9.49 / 8.50 / 6.42 | 60.4 | 780 | 189,353 | 2016 (-11.93%) | 730 |
| nifty500 / breadth_sma_exit | 8.30 / 7.05 / 4.79 | 40.7 | 1100 | 221,383 | 2022 (-18.76%) | 645 |
| nifty500 / defensive_downside_rank | 6.98 / 6.38 / 5.09 | 36.7 | 830 | 101,820 | 2018 (-5.06%) | 727 |
| nifty500 / defensive_sma_exit | 5.16 / 4.49 / 3.33 | 21.3 | 1103 | 92,896 | 2022 (-8.95%) | 650 |

The [full JSON](universe_results.json) includes all costs, exact measurements, pairwise one-point decisions, turnover, annual results, downside and recovery, and common regime counts and mean daily returns. The [monthly CSV](universe_monthly.csv) includes fees, holdings, exposure, entries and net returns.

Run `PYTHONPATH=research/rotation_challenger:. .venv/bin/python research/rotation_challenger/portfolio_research.py <retained-data-root> --compare-universes` from the repository root. The adjusted Nifty 200 [practical comparison](PRACTICAL_REPORT.md) is a separate experiment. Scheduled research continues to use Nifty 200 V3.

At 25 bps, switching to the broader sample raised V3 CAGR by 2.32 points and improved its drawdown by 12.58 points. V3 still exceeded the 25% drawdown ceiling. Fast and Breadth had practical CAGR ties between universes. Fast's drawdown improved by 12.87 points, while Breadth's worsened by 3.82 points and crossed the ceiling. Defensive gained 1.47 points of CAGR and lost 2.54 points of win rate. The best CAGR among all profiles was 12.24% for Nifty 200 and 11.86% for Nifty 500. Both came from the higher-exposure Breadth variant and both exceeded the drawdown ceiling. No profile reached the 15% fallback floor at any cost in this raw-panel comparison. See the [within-universe gates](universe_practical_review.json).

## Monthly account behavior at 25 bps

The 144 reported months include partial December 2026. New positions count instrument-level open episodes. A zero-holdings month had no investments on any session.

| Model | Nifty 200 mean / median monthly net return % | Nifty 500 mean / median monthly net return % | Months with one new position 200 / 500 | Months with no holdings 200 / 500 |
|---|---:|---:|---:|---:|
| V3 | 0.49 / −0.19 | 0.69 / −0.15 | 3 / 5 | 2 / 1 |
| V4 | 0.33 / 0.00 | 0.49 / 0.00 | 3 / 2 | 13 / 14 |
| Fast | 0.89 / 0.90 | 0.90 / 1.27 | 1 / 2 | 0 / 0 |
| Breadth | 0.99 / 0.78 | 0.97 / 1.41 | 8 / 2 | 0 / 0 |
| Defensive | 0.58 / 0.40 | 0.70 / 1.02 | 10 / 3 | 0 / 0 |

None of these five core accounts had a month with 20–30 new positions on either universe at 25 bps. [All months and costs](universe_monthly.csv).
