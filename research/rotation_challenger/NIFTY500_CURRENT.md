# Nifty 500 daily default and long-horizon factor study

**16 December 2026.** The installed V3 research timers now default to Nifty 500. The capacity and factor tests use the recovered-quote Nifty 500 panel from 1 January 2015 to 14 December 2026. Daily strategy selection remains V3.

[PRD](../../docs/prd/2026-12-15-long-horizon-swing-research-prd.md) · [Capacity results](PORTFOLIO_CAPACITY_REPORT.md) · [Factor results and regime breakdowns](nifty500_industry_factor.json) · [Filing coverage probe](nifty500_quality_probe.json)

## Installed research workflow

- The 16:45 IST job captures same-session NSE membership, warms the raw Bhavcopy cache, refreshes the exact adjusted cohort, then runs one decision scan. The scan, raw receipt and adjusted receipt must agree on the constituent CSV digest. The 08:30 IST job projects the previous completed session’s retained V3 research decision. The desktop projection uses the same decision. Prior Nifty 200 pages remain readable and cannot supply the default Nifty 500 watch.
- The official 16 December file held 500 identities, including 496 EQ, three RR and one BE. The October archive had 501 identities, including an EQ exchange placeholder. Unsupported series and placeholders stay in coverage counts and carry a reason. A live result requires fresh official universe evidence. Matching uses exact symbol and ISIN.
- The independent reviewers found only 200 of the 496 current supported names had the 120-session aligned adjusted history in the retained live store through 15 December. The remaining 296 had no exact adjusted observations in that coverage audit. The 39-calendar-day scheduled refresh covers recent data. The verified calendar covers 92 sessions from 1 August through 15 December and has gaps before August. The evening report records the supported, fresh and warm-history denominators. On an isolated copy, the existing downloader produced exact ISIN-bound adjusted bars for all 496 supported constituents across the 120 retained exchange sessions from 23 June through 14 December. Four newly admitted names needed the exact 120-session request after the broader 130-session request proved incomplete. After isolation and official-date checks, the existing downloader appended 35,520 bars for the 296 missing members to the installed store. Readback now confirms aligned history for all 496 supported constituents through 14 December. The regular evening capture still needs the later terminal sessions. A completed scheduled pass remains to be verified. [Source and coverage receipt](nifty500_daily_verification.json) · [NSE split identity notice](https://nsearchives.nseindia.com/content/circulars/CML75855.pdf).
- Both installed units point to the main checkout. The evening timeout is 11,400 seconds. The schedules and morning timeout remain 16:45 IST, 08:30 IST and 2,100 seconds respectively. The official constituent fetch, mocked scanner and runner dry runs used isolated copies. No production job was manually started. Further operational details and the explicit rollback are in the [workflow runbook](../../docs/workflows/automated-nifty100-scan.md).

## Industry-relative momentum

The tested ranking averages absolute momentum percentile and same-industry momentum percentile in groups with at least three eligible candidates including the stock. Smaller groups and the literal `Unknown` label retain absolute rank. The retained legacy code admits the distinct `Unclassified` label into peer scoring when at least three such names qualify, even though these securities have no common industry label. Entry eligibility, risk, next-open execution, sector caps, corporate-action support, sizing and exit rules are held fixed. Fast uses its original momentum inputs. Breadth, buffered Breadth and Defensive keep the slower score. Most known labels come from the October 2026 snapshots, so the result remains exploratory. Changes in selection occurred on 492 Fast rotation signal dates and 504 dates for the other three families. [Missing-label sensitivity and dated evidence](NIFTY500_INDUSTRY_COVERAGE_STUDY.md)

The [official price index](official_nifty500_price.json) and [official gross total-return index](official_nifty500_tri.json) are aligned to all 2,960 portfolio closes. The [daily exchange report](official_nifty500_special_session.json) supplies the 2 March 2024 special-session price close missing from the historical price API. Both index histories contain 13 July 2020, which is outside the replay. The price index earned **11.23% CAGR** with **38.30% drawdown**. Gross TRI earned **12.44% CAGR** with **38.11% drawdown**. Portfolio comparisons use net trading costs. The gross TRI reinvests dividends, and some portfolio cash entitlements remain unresolved. The 2,217 rolling three-year observations use the last available close on or before each anniversary and overlap. [NSE Indices historical data](https://www.niftyindices.com/reports/historical-data).

| Profile | Rank | Cost (bps) | Net CAGR | Instrument win | Drawdown | Mean invested | New positions | Longest recovery (sessions) | Worst 252-session return | Three-year windows ahead of price / gross TRI |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| V3 | Fixed control | 25 | 8.56% | 39.32% | 36.63% | 68.53% | 854 | 1506 | -25.94% | 43.39% / 36.72% |
| V3 | Fixed control | 50 | 6.38% | 38.50% | 41.94% | 68.58% | 859 | 1518 | -27.11% | 32.25% / 24.76% |
| V3 | Fixed control | 100 | 1.99% | 38.62% | 52.29% | 68.78% | 859 | 2244 | -29.08% | 3.74% / 0.90% |
| V4 | Fixed control | 25 | 4.64% | 38.26% | 48.19% | 61.15% | 778 | 1530 | -33.12% | 21.29% / 13.17% |
| V4 | Fixed control | 50 | 2.29% | 37.39% | 52.67% | 61.06% | 779 | 1594 | -34.15% | 5.64% / 3.11% |
| V4 | Fixed control | 100 | -1.63% | 37.47% | 60.29% | 61.51% | 780 | 22 | -36.13% | 0.14% / 0.00% |
| Fast | Absolute | 25 | 16.24% | 46.28% | 30.47% | 66.23% | 832 | 683 | -24.53% | 69.51% / 66.17% |
| Fast | Industry relative | 25 | 15.67% | 46.12% | 32.12% | 65.10% | 904 | 693 | -22.32% | 66.49% / 65.27% |
| Fast | Absolute | 50 | 14.95% | 44.99% | 30.67% | 66.27% | 831 | 694 | -25.26% | 65.90% / 62.61% |
| Fast | Industry relative | 50 | 14.27% | 45.04% | 34.12% | 65.13% | 892 | 699 | -23.40% | 65.09% / 64.23% |
| Fast | Absolute | 100 | 12.81% | 43.22% | 36.03% | 66.39% | 839 | 1421 | -26.54% | 59.59% / 56.34% |
| Fast | Industry relative | 100 | 11.98% | 43.07% | 36.96% | 65.20% | 893 | 1421 | -24.81% | 62.97% / 60.62% |
| Defensive | Absolute | 25 | 10.52% | 51.62% | 14.18% | 37.53% | 814 | 503 | -9.42% | 22.96% / 15.34% |
| Defensive | Industry relative | 25 | 10.27% | 50.89% | 13.86% | 37.49% | 855 | 491 | -7.71% | 19.94% / 16.15% |
| Defensive | Absolute | 50 | 9.88% | 50.81% | 14.55% | 37.48% | 815 | 651 | -9.86% | 19.40% / 11.95% |
| Defensive | Industry relative | 50 | 9.63% | 50.18% | 13.85% | 37.43% | 857 | 502 | -8.06% | 16.78% / 14.61% |
| Defensive | Absolute | 100 | 8.56% | 49.31% | 16.20% | 37.33% | 815 | 705 | -10.70% | 11.37% / 7.31% |
| Defensive | Industry relative | 100 | 8.26% | 48.04% | 14.94% | 37.33% | 857 | 699 | -9.05% | 13.76% / 8.12% |
| Breadth | Absolute | 25 | 15.29% | 51.13% | 24.65% | 61.33% | 763 | 398 | -17.90% | 64.50% / 52.10% |
| Breadth | Industry relative | 25 | 15.68% | 52.24% | 24.13% | 60.67% | 816 | 424 | -14.87% | 65.13% / 55.25% |
| Breadth | Absolute | 50 | 14.30% | 50.47% | 25.65% | 61.32% | 755 | 704 | -18.44% | 53.68% / 44.70% |
| Breadth | Industry relative | 50 | 14.63% | 51.69% | 24.05% | 60.68% | 815 | 542 | -15.47% | 56.38% / 49.93% |
| Breadth | Absolute | 100 | 12.27% | 48.93% | 28.30% | 61.34% | 764 | 730 | -19.96% | 40.37% / 33.78% |
| Breadth | Industry relative | 100 | 12.54% | 48.93% | 25.99% | 60.68% | 807 | 705 | -17.02% | 45.02% / 34.06% |
| Buffered Breadth | Absolute | 25 | 15.82% | 51.07% | 24.89% | 61.81% | 760 | 398 | -17.85% | 68.38% / 56.29% |
| Buffered Breadth | Industry relative | 25 | 16.03% | 52.20% | 24.29% | 61.17% | 809 | 423 | -15.12% | 67.34% / 57.42% |
| Buffered Breadth | Absolute | 50 | 14.78% | 50.27% | 25.28% | 61.86% | 760 | 553 | -18.50% | 58.28% / 47.99% |
| Buffered Breadth | Industry relative | 50 | 14.85% | 51.26% | 24.25% | 61.17% | 809 | 426 | -15.62% | 59.00% / 50.70% |
| Buffered Breadth | Absolute | 100 | 12.86% | 48.92% | 27.83% | 61.89% | 756 | 727 | -20.13% | 44.88% / 38.66% |
| Buffered Breadth | Industry relative | 100 | 12.79% | 48.99% | 25.92% | 61.19% | 806 | 579 | -17.25% | 45.96% / 35.14% |

Buffered Breadth led the two lower-cost industry-ranked accounts. At 25 bps it earned 16.03% net CAGR, 52.20% instrument win and 24.29% drawdown. Its CAGR improvement over its own baseline was 0.22 points, a practical tie under the owner’s 1.00-point rule. Win rate improved by 1.13 points. At 50 bps it earned 14.85% CAGR, below the 15% fallback, with 24.25% drawdown. It exceeded gross TRI in 57.42% of rolling three-year observations at 25 bps and 50.70% at 50 bps. At 50 bps plain Breadth earned 14.63% and stayed under the drawdown cap, improving material accuracy and drawdown versus the plain family. Fast remained above the 25% loss ceiling, while Defensive remained below the return floor. None met the primary target. The results cannot support strategy promotion.

## Fundamental quality coverage

The [980-ticker filing inventory and matched replay](NIFTY500_FILING_COVERAGE.md) supersede the earlier five-issuer coverage estimate. A filing consistency check and a 20-fact PDF supplement left 847 vetted annual sets across 490 tickers. The replay verified **302 of 123,930** stock-at-rank observations with three-year inputs. All **1,184** ranking events still fell below the 10-name and 80% requirement. The separate single-year ROE overlay cleared its coverage check in 2023–25 only. The study ran no accounts for either fundamental model.

The scorer uses the filing's exact historical ISIN and the later of the NSE broadcast and dissemination times. Only information published by 15:30 IST on the decision date is eligible. The quality arm averages cross-sectional ranks for ROE, three-year earnings stability and inverse debt/equity. Financial issuers receive a neutral debt component. The combined arm gives equal weight to quality and industry-relative momentum. Both use the same restricted momentum comparator. Industry classification remains a research limitation.

The legacy structured feed has no attachments for FY2012–16 in the audited roster. Older dated annual-report PDFs are the practical path for recovering the initial FY2012–14 inputs. Recent integrated XML and annual-report XBRL can help with FY2025–26 once their source-specific verification is in place. [Annual coverage and source tests](NIFTY500_FILING_COVERAGE.md).

## Profitable and losing calendar months

Corrected historical Nifty 500 accounts, ₹10 lakh initial capital and 25 bps modeled round-trip trading cost. Monthly return is ending net NAV divided by the prior month's last net NAV, with initial capital as the January 2015 denominator. The 143 complete months end in November 2026. Each account's final NAV reproduces its saved full-window net CAGR. December 2026 is partial through the 14th. [Month-end NAV and return CSV](nifty500_corrected_monthly_nav.csv)

| Profile | Profitable | Losing | Flat | Profitable share | Dec 2026 partial |
| --- | ---: | ---: | ---: | ---: | ---: |
| Breadth | 91 | 52 | 0 | 63.64% | +3.39% |
| Buffered Breadth | 91 | 52 | 0 | 63.64% | +3.37% |
| Industry-ranked Buffered Breadth | 91 | 52 | 0 | 63.64% | +2.89% |
| Fast | 94 | 49 | 0 | 65.73% | +2.10% |
| Defensive | 93 | 50 | 0 | 65.03% | +1.57% |
| V3 | 69 | 70 | 4 | 48.25% | +2.05% |
| V4 | 63 | 64 | 16 | 44.06% | +3.92% |

## Isolated evening-to-morning replay

An isolated fixture supplied 500 official-format constituent rows and 496 supported EQ histories. The test wrote actual scanner evidence, ran the evening V3 report path, then projected the prior close through the strict morning path with the universe environment unset. The morning reused the digest and identical ordered signals, watch and shortlist. It rejected another universe and a tampered scan. Market observations and bars were fixtures. The installed wrappers separately returned their dry-run dispositions. There was no production job, order or outbound message.

## Reproduction and acceptance

- Functional and provenance reviewers independently examined the local migration. Their findings led to source-digest binding across capture and scan, ISIN-specific adjusted bars, explicit warm-up coverage, launch and morning guards, and corrected snapshot evidence for historical Nifty 500. Review was advisory because the checkout contains uncommitted changes.
- All 30 factor accounts reconcile NAV using fills and reproduce the saved absolute-ranked controls. Exact CAGR, instrument win rate and drawdown are separate gates at every cost. Complete historical index membership, dated industry classifications, quality coverage and action reconciliation remain outstanding. Both official benchmarks now cover the full shared session grid. Walk-forward remains deferred.
- Re-run using the existing portfolio runner from the repository root. A root-only invocation defaults to this Nifty 500 analysis. Select `--nifty200-legacy` to reproduce the older standalone Nifty 200 run.

```sh
PYTHONPATH=research/rotation_challenger:. .venv/bin/python \
  research/rotation_challenger/portfolio_research.py <retained-data-root> \
  --recover-historical-quotes --announced-exit --factor-study \
  --fundamentals-root ~/.cache/swing-trading-ai-assistant/nifty500-fundamentals-2026-12-16
```
