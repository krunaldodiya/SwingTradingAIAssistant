# Nifty 500 portfolio capacity sensitivity

**Evidence window** — 1 January 2015 through 14 December 2026, 2,960 scored sessions. Results are retrospective and use recovered quotes, verified action accounting where supported, official membership notices over a fallback cohort and announced exits. All profiles use the same two base costs and five capital levels.

[Full results CSV](portfolio_capacity.csv) · [Run inputs and results](portfolio_capacity.json) · [Underlying recovered-quote comparison](HISTORICAL_QUOTE_RECOVERY.md)

## Results at every capital level

Each cell shows **net CAGR / closed instrument win rate / drawdown magnitude**, all in percent. The constrained columns include a separate 20 bps round-trip cost surcharge, making the charges 45 and 70 bps respectively. Differences below 1.00 percentage point are practical ties.

### 25 bps base

| Profile | Capital | Whole shares | 1% turnover cap | 0.5% turnover cap |
|---|---|---:|---:|---:|
| V3 | ₹10 lakh | 8.56 / 39.32 / 36.63 | 5.91 / 37.97 / 41.97 | 5.91 / 37.97 / 41.97 |
| V3 | ₹25 lakh | 8.23 / 38.62 / 33.64 | 6.91 / 38.80 / 41.36 | 6.91 / 38.80 / 41.36 |
| V3 | ₹1 crore | 9.21 / 39.16 / 33.33 | 6.94 / 38.52 / 38.08 | 5.18 / 38.11 / 40.14 |
| V3 | ₹5 crore | 9.54 / 38.57 / 32.29 | 2.49 / 38.60 / 45.98 | 3.45 / 39.62 / 26.50 |
| V3 | ₹10 crore | 9.53 / 38.57 / 31.58 | 3.45 / 39.62 / 26.49 | 1.88 / 39.88 / 19.66 |
| V4 | ₹10 lakh | 4.64 / 38.26 / 48.19 | 2.49 / 37.29 / 52.33 | 2.49 / 37.29 / 52.33 |
| V4 | ₹25 lakh | 4.29 / 38.03 / 48.94 | 2.77 / 37.50 / 52.23 | 2.77 / 37.50 / 52.23 |
| V4 | ₹1 crore | 4.22 / 37.82 / 48.86 | 2.68 / 37.52 / 51.83 | 2.77 / 37.53 / 51.46 |
| V4 | ₹5 crore | 4.54 / 38.02 / 48.56 | 0.52 / 37.15 / 47.70 | -0.16 / 37.82 / 39.73 |
| V4 | ₹10 crore | 4.30 / 37.74 / 47.89 | -0.10 / 37.87 / 39.12 | 0.09 / 38.24 / 25.48 |
| Breadth | ₹10 lakh | 15.29 / 51.13 / 24.65 | 14.53 / 50.61 / 25.26 | 14.53 / 50.61 / 25.26 |
| Breadth | ₹25 lakh | 15.33 / 51.14 / 25.47 | 14.46 / 50.33 / 26.44 | 14.46 / 50.33 / 26.44 |
| Breadth | ₹1 crore | 15.25 / 50.93 / 25.76 | 14.41 / 50.33 / 26.59 | 14.41 / 50.40 / 26.59 |
| Breadth | ₹5 crore | 15.23 / 51.13 / 25.87 | 14.39 / 49.93 / 26.59 | 14.14 / 50.40 / 27.59 |
| Breadth | ₹10 crore | 15.23 / 50.93 / 25.89 | 14.13 / 50.46 / 27.63 | 13.19 / 50.66 / 28.71 |
| Buffered Breadth | ₹10 lakh | 15.82 / 51.07 / 24.89 | 15.01 / 50.47 / 25.16 | 15.01 / 50.47 / 25.16 |
| Buffered Breadth | ₹25 lakh | 15.82 / 51.39 / 25.77 | 14.98 / 50.33 / 26.46 | 14.98 / 50.33 / 26.46 |
| Buffered Breadth | ₹1 crore | 15.77 / 51.20 / 26.00 | 14.98 / 50.20 / 26.68 | 14.98 / 50.27 / 26.68 |
| Buffered Breadth | ₹5 crore | 15.75 / 51.33 / 26.07 | 15.00 / 50.00 / 26.75 | 14.74 / 50.99 / 27.66 |
| Buffered Breadth | ₹10 crore | 15.75 / 51.33 / 26.08 | 14.74 / 50.66 / 27.68 | 13.53 / 50.46 / 28.89 |
| Fast | ₹10 lakh | 16.24 / 46.28 / 30.47 | 15.33 / 45.37 / 30.42 | 15.33 / 45.37 / 30.42 |
| Fast | ₹25 lakh | 16.12 / 46.36 / 30.11 | 15.16 / 44.66 / 30.52 | 15.16 / 44.66 / 30.52 |
| Fast | ₹1 crore | 15.96 / 45.80 / 30.13 | 15.03 / 44.91 / 31.05 | 15.03 / 44.81 / 31.05 |
| Fast | ₹5 crore | 15.93 / 46.37 / 30.17 | 14.74 / 44.16 / 31.03 | 14.26 / 42.79 / 30.96 |
| Fast | ₹10 crore | 15.93 / 45.98 / 30.16 | 14.26 / 43.22 / 30.97 | 13.34 / 44.60 / 31.42 |
| Defensive | ₹10 lakh | 10.52 / 51.62 / 14.18 | 9.98 / 51.00 / 14.39 | 9.98 / 51.00 / 14.39 |
| Defensive | ₹25 lakh | 10.57 / 51.30 / 14.55 | 10.03 / 50.43 / 14.83 | 10.03 / 50.43 / 14.83 |
| Defensive | ₹1 crore | 10.59 / 51.30 / 14.73 | 10.07 / 50.56 / 15.16 | 10.07 / 50.56 / 15.16 |
| Defensive | ₹5 crore | 10.60 / 51.30 / 14.78 | 10.08 / 50.56 / 15.21 | 10.09 / 50.43 / 15.19 |
| Defensive | ₹10 crore | 10.60 / 51.30 / 14.79 | 10.09 / 50.43 / 15.20 | 9.86 / 50.19 / 14.91 |

### 50 bps base

| Profile | Capital | Whole shares | 1% turnover cap | 0.5% turnover cap |
|---|---|---:|---:|---:|
| V3 | ₹10 lakh | 6.38 / 38.50 / 41.94 | 4.51 / 38.22 / 47.78 | 4.51 / 38.22 / 47.78 |
| V3 | ₹25 lakh | 6.35 / 38.50 / 41.74 | 4.75 / 38.34 / 46.45 | 4.75 / 38.34 / 46.45 |
| V3 | ₹1 crore | 7.08 / 38.34 / 38.56 | 5.85 / 39.06 / 41.94 | 4.28 / 38.34 / 43.76 |
| V3 | ₹5 crore | 7.04 / 38.41 / 38.75 | 0.46 / 38.29 / 50.97 | 1.69 / 39.38 / 29.54 |
| V3 | ₹10 crore | 7.11 / 38.41 / 38.89 | 1.67 / 39.45 / 29.53 | 0.91 / 39.71 / 23.03 |
| V4 | ₹10 lakh | 2.29 / 37.39 / 52.67 | 0.73 / 37.34 / 55.52 | 0.73 / 37.34 / 55.52 |
| V4 | ₹25 lakh | 2.26 / 37.37 / 52.97 | 0.47 / 37.05 / 56.23 | 0.47 / 37.05 / 56.23 |
| V4 | ₹1 crore | 2.17 / 37.16 / 52.50 | 0.78 / 37.44 / 56.11 | 0.90 / 37.31 / 56.03 |
| V4 | ₹5 crore | 2.16 / 37.11 / 53.01 | -0.92 / 36.76 / 52.94 | -1.03 / 37.83 / 44.57 |
| V4 | ₹10 crore | 2.23 / 37.42 / 52.80 | -1.03 / 37.83 / 44.57 | -0.69 / 38.01 / 28.81 |
| Breadth | ₹10 lakh | 14.30 / 50.47 / 25.65 | 13.52 / 50.47 / 26.55 | 13.52 / 50.47 / 26.55 |
| Breadth | ₹25 lakh | 14.27 / 50.20 / 26.61 | 13.48 / 49.73 / 27.37 | 13.48 / 49.73 / 27.37 |
| Breadth | ₹1 crore | 14.21 / 50.00 / 26.75 | 13.37 / 49.60 / 27.58 | 13.37 / 49.67 / 27.58 |
| Breadth | ₹5 crore | 14.18 / 50.07 / 26.87 | 13.36 / 49.93 / 27.59 | 13.18 / 49.67 / 28.48 |
| Breadth | ₹10 crore | 14.18 / 50.07 / 26.88 | 13.18 / 50.20 / 28.50 | 12.39 / 49.40 / 29.63 |
| Buffered Breadth | ₹10 lakh | 14.78 / 50.27 / 25.28 | 14.14 / 50.67 / 26.15 | 14.14 / 50.67 / 26.15 |
| Buffered Breadth | ₹25 lakh | 14.79 / 50.27 / 26.96 | 14.04 / 50.07 / 27.52 | 14.04 / 50.07 / 27.52 |
| Buffered Breadth | ₹1 crore | 14.75 / 50.40 / 27.02 | 13.94 / 49.80 / 27.66 | 13.94 / 49.87 / 27.66 |
| Buffered Breadth | ₹5 crore | 14.74 / 50.33 / 27.03 | 13.96 / 49.67 / 27.86 | 13.81 / 50.07 / 28.37 |
| Buffered Breadth | ₹10 crore | 14.74 / 50.07 / 27.04 | 13.80 / 50.07 / 28.40 | 12.62 / 49.41 / 29.84 |
| Fast | ₹10 lakh | 14.95 / 44.99 / 30.67 | 14.24 / 44.35 / 32.64 | 14.24 / 44.35 / 32.64 |
| Fast | ₹25 lakh | 14.91 / 45.39 / 31.12 | 14.03 / 44.32 / 33.53 | 14.03 / 44.32 / 33.53 |
| Fast | ₹1 crore | 14.80 / 44.70 / 31.69 | 13.88 / 43.80 / 34.39 | 13.88 / 43.85 / 34.39 |
| Fast | ₹5 crore | 14.78 / 44.76 / 31.78 | 13.63 / 43.92 / 34.30 | 13.20 / 42.65 / 34.26 |
| Fast | ₹10 crore | 14.77 / 44.09 / 31.79 | 13.19 / 42.52 / 34.26 | 12.46 / 42.93 / 34.60 |
| Defensive | ₹10 lakh | 9.88 / 50.81 / 14.55 | 9.37 / 50.31 / 15.15 | 9.37 / 50.31 / 15.15 |
| Defensive | ₹25 lakh | 9.92 / 50.56 / 14.96 | 9.40 / 50.19 / 15.72 | 9.40 / 50.19 / 15.72 |
| Defensive | ₹1 crore | 9.95 / 50.56 / 15.33 | 9.42 / 50.06 / 16.10 | 9.42 / 50.06 / 16.10 |
| Defensive | ₹5 crore | 9.94 / 50.56 / 15.42 | 9.41 / 50.06 / 16.18 | 9.43 / 50.06 / 16.15 |
| Defensive | ₹10 crore | 9.94 / 50.56 / 15.43 | 9.43 / 50.06 / 16.17 | 9.26 / 49.69 / 15.87 |

## Order and cost effects at ₹10 crore

Base cost 25 bps. Sizing uses whole shares. Partial attempts count each attempted order across sleeves. Gross turnover includes both sides. Cost includes the modeled surcharge when used. Recovery is the longest completed peak-to-peak recovery in sessions.

| Profile | Model | Mean exposure | New positions | Gross turnover | Total cost | Partial buys / sells | Longest recovery | Worst 252 sessions |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| V3 | Whole shares | 68.79% | 860 | ₹3,216.43 crore | ₹402.05 lakh | 0 / 0 | 1459 | -25.37% |
| V3 | 1% turnover cap | 46.15% | 846 | ₹1,586.53 crore | ₹356.97 lakh | 644 / 242 | 770 | -19.07% |
| V3 | 0.5% turnover cap | 30.82% | 848 | ₹979.65 crore | ₹220.42 lakh | 771 / 275 | 1098 | -12.81% |
| V4 | Whole shares | 61.11% | 777 | ₹2,060.06 crore | ₹257.51 lakh | 0 / 0 | 1530 | -33.03% |
| V4 | 1% turnover cap | 42.46% | 720 | ₹1,209.37 crore | ₹272.11 lakh | 525 / 188 | 1556 | -21.81% |
| V4 | 0.5% turnover cap | 26.80% | 721 | ₹784.67 crore | ₹176.55 lakh | 642 / 228 | 1550 | -12.64% |
| Breadth | Whole shares | 62.07% | 764 | ₹1,943.87 crore | ₹242.98 lakh | 0 / 0 | 550 | -18.46% |
| Breadth | 1% turnover cap | 61.06% | 769 | ₹1,711.25 crore | ₹385.03 lakh | 404 / 677 | 555 | -18.53% |
| Breadth | 0.5% turnover cap | 58.38% | 770 | ₹1,473.56 crore | ₹331.55 lakh | 1036 / 1370 | 554 | -20.01% |
| Buffered Breadth | Whole shares | 62.49% | 764 | ₹1,975.95 crore | ₹246.99 lakh | 0 / 0 | 553 | -18.66% |
| Buffered Breadth | 1% turnover cap | 61.34% | 768 | ₹1,728.56 crore | ₹388.93 lakh | 447 / 703 | 555 | -18.39% |
| Buffered Breadth | 0.5% turnover cap | 58.46% | 777 | ₹1,465.04 crore | ₹329.63 lakh | 1072 / 1380 | 554 | -20.06% |
| Fast | Whole shares | 66.31% | 833 | ₹2,072.51 crore | ₹259.06 lakh | 0 / 0 | 694 | -25.51% |
| Fast | 1% turnover cap | 65.18% | 847 | ₹1,785.50 crore | ₹401.74 lakh | 384 / 775 | 1388 | -26.17% |
| Fast | 0.5% turnover cap | 62.30% | 857 | ₹1,561.41 crore | ₹351.32 lakh | 1023 / 1513 | 1389 | -26.63% |
| Defensive | Whole shares | 39.51% | 823 | ₹975.77 crore | ₹121.97 lakh | 0 / 0 | 353 | -10.58% |
| Defensive | 1% turnover cap | 39.52% | 823 | ₹943.10 crore | ₹212.20 lakh | 28 / 167 | 651 | -10.92% |
| Defensive | 0.5% turnover cap | 38.84% | 823 | ₹902.60 crore | ₹203.09 lakh | 366 / 682 | 651 | -10.92% |

## Execution and audit

The matching [Nifty 500 price benchmark study](NIFTY500_CURRENT.md#industry-relative-momentum) measures 11.23% annualized on all 2,960 portfolio close dates. The corresponding official gross total-return index earned 12.44% with dividend reinvestment. Capacity accounts use the same 2,960-session portfolio grid.

The available gross rupee limit is the chosen fraction of the preceding 20 exchange sessions’ median raw close × reported share volume. Missing observations within that window contribute zero. The ledger shares one cap per instrument and session across all sleeves and both sides. Prices are observed raw prints. Exchange locks and action-date fill blocks still apply. Partial entries expire. Partial exits leave a residual to attempt at a later eligible opening. Instrument-level flat-to-flat results include fill costs and account for transfers across sleeves.

Across 180 accounts, the runner reconciled daily and terminal NAV to within ₹0.01 and matched aggregated fill notional to portfolio turnover. The 24 whole-share accounts at ₹10 and ₹25 lakh reproduced the saved controls. The constrained results combine participation limits and the extra modeled surcharge. Actual auction depth, order priority, price impact at the margin, circuit queues, liquidity during suspensions and complete corporate-action proceeds remain unobserved. The study measures model sensitivity to starting size and execution assumptions.

Reproduction command from the repository root (existing runner).

```sh
PYTHONPATH=research/rotation_challenger:. .venv/bin/python \
  research/rotation_challenger/portfolio_research.py <retained-data-root> \
  --recover-historical-quotes --announced-exit --capacity-study
```
