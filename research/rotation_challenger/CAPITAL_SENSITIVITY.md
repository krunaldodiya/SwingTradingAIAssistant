# Starting capital sensitivity

Matched Nifty 200 and Nifty 500 survivor-cohort simulations from 1 January 2015 to 14 December 2026. Controls and rotation families use the same raw archives, date grid and rules at ₹10 lakh and ₹25 lakh. All 30 ₹10 lakh accounts reproduce their prior CAGR, win rate and drawdown. Both the independent daily NAV reconstruction and terminal position ledger reconcile within ₹0.01.

| Universe | Strategy | Net CAGR % ₹10L → ₹25L | Win % ₹10L → ₹25L | Drawdown % ₹10L → ₹25L | Mean invested % ₹10L → ₹25L | Closed positions ₹10L → ₹25L |
|---|---|---:|---:|---:|---:|---:|
| nifty200 | swing-growth-v3 | 4.66 → 4.34 | 38.72 → 38.56 | -54.78 → -57.67 | 68.75 → 68.70 | 860 → 861 |
| nifty200 | swing-growth-v4 | 2.93 → 3.14 | 38.77 → 39.14 | -42.24 → -42.44 | 61.65 → 61.61 | 748 → 746 |
| nifty200 | fast | 9.28 → 8.65 | 44.74 → 43.67 | -47.66 → -50.51 | 68.79 → 68.76 | 713 → 719 |
| nifty200 | breadth | 11.40 → 11.34 | 51.42 → 51.25 | -22.85 → -22.69 | 63.51 → 64.07 | 599 → 599 |
| nifty200 | defensive | 6.83 → 6.73 | 52.40 → 52.38 | -14.88 → -15.48 | 36.96 → 38.52 | 624 → 630 |
| nifty500 | swing-growth-v3 | 6.98 → 6.34 | 38.79 → 38.09 | -42.20 → -43.61 | 69.37 → 69.36 | 861 → 869 |
| nifty500 | swing-growth-v4 | 4.62 → 4.79 | 38.76 → 38.74 | -50.97 → -49.80 | 61.62 → 61.76 | 774 → 777 |
| nifty500 | fast | 9.41 → 9.18 | 44.88 → 45.13 | -34.79 → -34.94 | 66.50 → 66.54 | 791 → 791 |
| nifty500 | breadth | 10.80 → 10.72 | 51.31 → 51.01 | -26.67 → -26.68 | 61.75 → 62.26 | 688 → 690 |
| nifty500 | defensive | 8.30 → 8.23 | 49.86 → 49.80 | -14.46 → -14.73 | 37.37 → 38.48 | 728 → 739 |

Largest absolute movement across all three cost settings was 1.84 pp for CAGR, 1.22 pp for win rate, 5.42 pp for drawdown.

V3 and V4 use prior NAV risk and position percentages with cash reserved at the buy limit. Rotation holds one quarter of capital in each sleeve and uses proportional target weights. Fees scale with notional. Whole-share rounding in quantity, reservations and cash availability can change holdings, which can then alter later portfolio choices. The stock price, turnover, sector limits and price gap rules are the same at both balances. The simulation assumes available auction liquidity for the modeled quantity and omits capacity, price impact and fixed or tiered brokerage. The percentage sensitivity here therefore does not measure real execution at either account size.

The [full results](capital_sensitivity.json) include total percent profit, rupee profit, trade counts, exposure, fees, turnover and every matched difference. [Universe and data limitations](UNIVERSE_REPORT.md).

Reproduce with the existing command `portfolio_research.py <retained-data-root> --capital-sensitivity` in the project environment.

Across 30 matched comparisons, 28 CAGR changes and 27 win-rate changes were below one percentage point. Drawdown moved by at least one point in 13 comparisons. For example, at 25 bps, Nifty 200 Breadth gained 263.39% on ₹10 lakh and 261.00% on ₹25 lakh. Net rupee profit increased from ₹26.34 lakh to ₹65.25 lakh. Its drawdown was practically tied at 22.85% and 22.69%. Nifty 200 Fast instead saw win rate fall from 44.74% to 43.67% and drawdown deepen from 47.66% to 50.51%.
