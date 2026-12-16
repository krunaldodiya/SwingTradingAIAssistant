# Current Nifty 200 and Nifty 500 backtest audit

**1 January 2015 through 14 December 2026 · 2,960 scored sessions · Retrospective research**

This is the consolidated reading of the [announced-exit replay](historical_quote_announced_exit.json). It uses the recovered historical quotes, the Hotel Leela identifier correction and the verified Hexaware exit at the 23 October 2020 opening print. It supersedes the older [frozen-cohort corporate-action tables](CURRENT_ACTION_BACKTEST.md) and the [earlier membership overlay](MEMBERSHIP_SENSITIVITY.md) for headline comparisons. V3 remains the only active scheduled Nifty 200 policy.

## Decision

The primary 25–30% net CAGR target remains unmet. At ₹10 lakh and 25 bps, Nifty 500 Breadth and buffered Breadth were the only accounts to clear the 15% fallback floor and 25% drawdown ceiling. Both materially improved CAGR, accuracy and drawdown against both matched controls. Buffered Breadth was a practical tie with unbuffered Breadth on all three metrics under the one-point rule. At 50 bps no account earned 15%, and both qualifying accounts also breached the 25% drawdown ceiling. At ₹25 lakh and 25 bps both Nifty 500 Breadth variants earned more than 15% but exceeded the drawdown ceiling. Neither case passes the current cost and capital robustness checks.

Across 36 matched capital pairs at 25, 50 and 100 bps, moving from ₹10 lakh to ₹25 lakh produced 34 practical ties and 2 material improvements in net CAGR, 34 ties and 2 material regressions in win rate, and 26 ties, 2 improvements and 8 regressions in drawdown. Material means an absolute change of at least 1.00 percentage point. Share rounding and modeled cash reservations can change the positions selected. The replay does not estimate capacity or additional price impact at the larger balance.

## Performance at 25 and 50 bps

Cells show net CAGR / closed-instrument win rate / maximum drawdown, in percent. The CSV also includes the 100 bps cases.

| Universe / profile | ₹10L · 25 bps | ₹10L · 50 bps | ₹25L · 25 bps | ₹25L · 50 bps |
|---|---:|---:|---:|---:|
| Nifty 200 V3 | 6.14 / 39.37 / 42.84 | 3.62 / 38.57 / 49.75 | 7.38 / 39.58 / 42.90 | 3.87 / 39.22 / 50.76 |
| Nifty 200 V4 | 6.48 / 40.05 / 35.90 | 4.36 / 39.30 / 41.76 | 6.68 / 40.46 / 35.35 | 4.14 / 39.46 / 42.86 |
| Nifty 200 Fast | 13.26 / 44.95 / 33.99 | 12.11 / 43.65 / 35.43 | 13.06 / 43.88 / 33.95 | 11.92 / 43.66 / 37.23 |
| Nifty 200 Defensive | 7.55 / 53.53 / 16.19 | 6.99 / 51.99 / 17.19 | 7.52 / 53.39 / 16.94 | 6.93 / 51.43 / 17.91 |
| Nifty 200 Breadth | 11.96 / 53.21 / 25.91 | 11.08 / 51.68 / 27.13 | 11.99 / 52.28 / 25.97 | 11.05 / 51.25 / 27.24 |
| Nifty 200 Buffered Breadth | 11.95 / 53.26 / 26.74 | 11.07 / 51.67 / 27.69 | 11.96 / 51.96 / 26.51 | 11.00 / 50.94 / 27.74 |
| Nifty 500 V3 | 8.56 / 39.32 / 36.63 | 6.38 / 38.50 / 41.94 | 8.23 / 38.62 / 33.64 | 6.35 / 38.50 / 41.74 |
| Nifty 500 V4 | 4.64 / 38.26 / 48.19 | 2.29 / 37.39 / 52.67 | 4.29 / 38.03 / 48.94 | 2.26 / 37.37 / 52.97 |
| Nifty 500 Fast | 16.24 / 46.28 / 30.47 | 14.95 / 44.99 / 30.67 | 16.12 / 46.36 / 30.11 | 14.91 / 45.39 / 31.12 |
| Nifty 500 Defensive | 10.52 / 51.62 / 14.18 | 9.88 / 50.81 / 14.55 | 10.57 / 51.30 / 14.55 | 9.92 / 50.56 / 14.96 |
| Nifty 500 Breadth | 15.29 / 51.13 / 24.65 | 14.30 / 50.47 / 25.65 | 15.33 / 51.14 / 25.47 | 14.27 / 50.20 / 26.61 |
| Nifty 500 Buffered Breadth | 15.82 / 51.07 / 24.89 | 14.78 / 50.27 / 25.28 | 15.82 / 51.39 / 25.77 | 14.79 / 50.27 / 26.96 |

## Utilization and recovery at 25 bps

Cells show new positions / mean invested share of NAV / longest completed recovery / sessions currently underwater. The last two figures are trading sessions.

| Universe / profile | ₹10 lakh | ₹25 lakh |
|---|---:|---:|
| Nifty 200 V3 | 864 / 69.4% / 1606 / 83 | 862 / 69.5% / 1522 / 83 |
| Nifty 200 V4 | 757 / 62.0% / 1506 / 10 | 752 / 62.1% / 1505 / 10 |
| Nifty 200 Fast | 738 / 68.1% / 704 / 3 | 742 / 68.1% / 740 / 3 |
| Nifty 200 Defensive | 665 / 37.1% / 724 / 195 | 677 / 38.6% / 726 / 195 |
| Nifty 200 Breadth | 638 / 62.7% / 704 / 535 | 649 / 63.3% / 704 / 535 |
| Nifty 200 Buffered Breadth | 643 / 63.3% / 705 / 535 | 651 / 63.9% / 704 / 535 |
| Nifty 500 V3 | 854 / 68.5% / 1506 / 3 | 859 / 68.6% / 1482 / 360 |
| Nifty 500 V4 | 778 / 61.2% / 1530 / 551 | 779 / 61.1% / 1527 / 551 |
| Nifty 500 Fast | 832 / 66.2% / 683 / 2 | 837 / 66.3% / 694 / 2 |
| Nifty 500 Defensive | 814 / 37.5% / 503 / 3 | 819 / 38.6% / 503 / 3 |
| Nifty 500 Breadth | 763 / 61.3% / 398 / 3 | 757 / 61.8% / 549 / 3 |
| Nifty 500 Buffered Breadth | 760 / 61.8% / 398 / 3 | 767 / 62.3% / 550 / 3 |

## Breadth annual entries

Each cell shows Nifty 200 → Nifty 500, with the difference in parentheses. All six profiles and three costs are in the CSV.

| Year | ₹10L · 25 bps | ₹10L · 50 bps | ₹25L · 25 bps | ₹25L · 50 bps |
|---|---:|---:|---:|---:|
| 2015 | 52 → 55 (+3) | 52 → 54 (+2) | 52 → 55 (+3) | 53 → 55 (+2) |
| 2016 | 51 → 59 (+8) | 50 → 59 (+9) | 51 → 59 (+8) | 52 → 59 (+7) |
| 2017 | 47 → 56 (+9) | 48 → 56 (+8) | 51 → 57 (+6) | 51 → 58 (+7) |
| 2018 | 48 → 67 (+19) | 48 → 66 (+18) | 50 → 68 (+18) | 50 → 67 (+17) |
| 2019 | 67 → 62 (-5) | 67 → 61 (-6) | 68 → 60 (-8) | 68 → 62 (-6) |
| 2020 | 50 → 64 (+14) | 49 → 63 (+14) | 52 → 62 (+10) | 52 → 62 (+10) |
| 2021 | 54 → 65 (+11) | 53 → 62 (+9) | 53 → 63 (+10) | 54 → 64 (+10) |
| 2022 | 54 → 73 (+19) | 54 → 74 (+20) | 55 → 73 (+18) | 55 → 72 (+17) |
| 2023 | 50 → 69 (+19) | 51 → 68 (+17) | 52 → 69 (+17) | 50 → 71 (+21) |
| 2024 | 42 → 75 (+33) | 42 → 74 (+32) | 42 → 73 (+31) | 43 → 75 (+32) |
| 2025 | 71 → 66 (-5) | 72 → 66 (-6) | 71 → 66 (-5) | 71 → 66 (-5) |
| 2026 through 14 Dec | 52 → 52 (+0) | 53 → 52 (-1) | 52 → 52 (+0) | 53 → 52 (-1) |
| Total | 638 → 763 (+125) | 639 → 755 (+116) | 649 → 757 (+108) | 652 → 763 (+111) |

All 72 full-period results reproduced the saved announced-exit assumptions and metrics. The annual fill-ledger checks agreed for all 864 calendar-year rows. Across the selected research, data adapter, historical engine and daily-path regression suites, 245 tests passed.

## How to read the numbers

- The [audit CSV](current_backtest_summary.csv) contains 72 account summaries and 864 calendar-year rows. Filter **period** to **full** for 2015–2026 metrics, or to 2015 through 2026 for yearly counts and utilization. Each index has the same six fixed profiles, ₹10 lakh and ₹25 lakh starting balances, and 25, 50 and 100 bps modeled round-trip costs. The 2026 calendar-year row is partial through 14 December.
- A **new position** is one instrument moving from flat to long across all sleeves at a modeled fill phase. Adds, partial exits and same-phase sleeve transfers do not create new episodes. An open episode counts in its entry year. Win rate and profit factor use only completed episodes, assigned to their exit year in the annual rows.
- Mean and median invested value and cash use daily closing NAV after modeled costs. Idle means less than ₹0.01 invested. Fully deployed means at most 1% cash and a positive holding. Closing drawdown is shown as a positive loss magnitude. Calendar-year drawdown starts from that year's opening NAV. A full-account recovery is a completed return to the preceding closing NAV peak. The report distinguishes the longest completed recovery from the current time below peak and the worst rolling 252-session return.
- The replay checks annual entries independently using the start dates of both closed and still-open instrument episodes against daily flat-to-long transitions. It reconciles daily NAV with the simulator and checks ending NAV, fees, turnover, exposure, completed counts, win rate, net CAGR, drawdown and recovery against the saved announced-exit comparison. Each CSV row carries the digest of its full-account fill sequence.

## Acceptance and external evidence

| Requirement | Current evidence and limit |
|---|---|
| Reproduce equivalent strategy accounts | Same Bhavcopy inputs, scored calendar, fixed strategy rules, balances and round-trip costs. The results cover a known retrospective horizon. Walk-forward remains deferred. |
| Point-in-time membership and sector inputs | We recovered 1,726 official notice clauses and one full official October anchor per index. The replay still falls back to the October cohort when dated membership is unknown. The 14 retained third-party Nifty 200 lists agreed on both sides of only 16 of 208 checkable official changes and were excluded from these headline results. To close this gate, obtain dated official constituent files or an authenticated anchor plus a complete effective-date change chain, and dated industry mappings for any portfolio rules that use them. NSE Indices lists a constituent data subscription. The public historical index-value page does not establish historical constituents. [Official press release archive](https://www.niftyindices.com/press-release) · [Public historical index data](https://www.niftyindices.com/reports/historical-data) · [Official constituent data subscription](https://www.niftyindices.com/offerings/data-subscription) |
| Tradeable histories and identity | Actual EQ quotes were recovered for 82 of 82 formerly excluded Nifty 200 tickers and 323 of 328 in Nifty 500. The remaining five in Nifty 500 are three RR-series REITs and two BE-only names in the applicable windows. They require an explicit eligible-series decision if scope expands. For ambiguous ticker and ISIN transitions, use the dated security master, series and suspension notices to resolve that exact identity. The pinned replay still excludes the previously unparseable 13 July 2020 record. [Security-level recovery evidence](historical_quote_announced_exit_coverage.csv) · [NSE historical market-data specification](https://nsearchives.nseindia.com/web/sites/default/files/inline-files/Data_details_CM_1.pdf) |
| Corporate-action wealth and executable fills | Five verified bonus identity exceptions, traceable in-kind claims and the modeled Hexaware exit have supporting evidence. Some demerger claims lack prices around their effective dates, and the Bhavcopy does not establish complete dividend pay dates, rights exercise, fractional cash-in-lieu or security conversion. Obtain dated terms, actual tradability and entitlement evidence for the affected held positions first. A genuinely untraded session has no executable exchange price. A model cannot verify a historical fill, capacity or market impact for orders it never sent. [Dated entitlement audit](RESOLVED_ENTITLEMENTS.md) · [Hexaware exchange filing](https://nsearchives.nseindia.com/corporate/HEXAWARE_21102020193702_Newspaperclipping.pdf) |
| Independent validation and live changes | All variants and outcomes have been inspected historically. Recovering more same-period data cannot recreate an unseen holdout. Full strategy and fill parity, extra-session delay, independent validation and promotion remain outside this completed retrospective audit. |

## Reproduce

```sh
PYTHONPATH=research/rotation_challenger:. .venv/bin/python \
  research/rotation_challenger/portfolio_research.py <retained-data-root> \
  --recover-historical-quotes --announced-exit --annual-audit
```

The command reconciles annual counts against the fill episodes, verifies the full-account results against the saved announced-exit replay and writes the [audit CSV](current_backtest_summary.csv). It uses the integrated provider's validated raw cache.
