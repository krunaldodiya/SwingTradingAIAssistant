# Nifty 500 filing recovery and single-year ROE study

16 December 2026 · Corrected replay from 1 January 2015 through 14 December 2026

The filing recovery used actual pre-allocation Fast and Breadth ranking events. Selection for recovery was based on frequency in those ranks, with ticker-order ties. It used neither trade outcomes nor net returns. The dated early reports brought 2015 above the existing single-year ROE coverage threshold. The separate three-year quality model still failed its stricter threshold. [Coverage replay](nifty500_filing_recovery_recheck.json)

## Coverage ceiling before retrieval

The census reproduced 123,930 stock-at-rank observations in 1,184 rank events. The table covers the backlog years. “Dated attachment” grants every eligible listing with a public availability timestamp and hosted PDF, ZIP or XML a best-case extraction outcome, including a possible prior-year comparative for annual reports. It ignores failures to download and assumes readable, complete financial fields and successful identity matching. The metadata ceiling additionally counts dated audited consolidated results with no eligible attachment. Both preserve the strategy's close cutoff. Neither certifies that a period was present in a document. They bound this inventory and source model. New public filing evidence can extend them.

| Calendar year | Rank events | Dated attachments could pass single year | Dated attachments could pass three years | Dated metadata could pass three years |
| --- | ---: | ---: | ---: | ---: |
| 2015 | 100 | 100 | 87 | 95 |
| 2016 | 98 | 95 | 54 | 97 |
| 2017 | 100 | 100 | 40 | 100 |
| 2018 | 98 | 98 | 98 | 98 |
| 2019 | 98 | 98 | 90 | 90 |
| 2020 | 100 | 100 | 36 | 81 |
| 2021 | 100 | 100 | 0 | 40 |
| 2022 | 100 | 100 | 2 | 6 |

On 1 January 2015, the dated-attachment ceiling offered 47 possible three-year histories among 59 Breadth candidates. The gate required 48. Even granting dated records with missing attachments, 12 June 2015 Breadth could only reach 22 of the required 23. Across 2021, dated attachments alone could satisfy zero of 100 three-year ranks. The downloadable statements in this inventory cannot clear the original requirement on every rank, even with perfect extraction. [Ceilings, first failures, rank frequencies and review shortfalls](nifty500_filing_recovery_ceiling.json)

## Verified recovery

The staged requests covered 164 issuer-years. The early batch used the 40 most frequent 2015 names and targeted FY2013–FY2015 to recover contemporary statements and earlier comparative figures. Later batches used the six most frequent names per decision year for 2019–2022, targeting the corresponding annual report and its preceding year. The same issuer-year was requested only once. The official NSE route yielded 102 retained PDFs. The remaining 62 requests stopped at missing public publication dates (39), a missing ticker list (9), a missing annual entry (7), an ambiguous ZIP (5) or the document size limit (2).

The expanded ledger admits 88 page-reviewed fiscal-period observations across 32 issuers and 54 source documents. It adds 68 observations and 42 documents to the earlier six-issuer pilot. Continuity of traded equity identity is checked with digest-verified Bhavcopy, and the annual-report copy and listing hashes are verified. Source times, file URLs, exact audit, balance sheet and income statement pages, and INR amounts are inspectable in the ledger. [Reviewed filing ledger](nifty500_pdf_rank_frequency_extended.json) · [Per-issuer retrieval and exclusion receipt](nifty500_filing_capture_receipt.json)

Extraction resolved several difficult layouts directly from the audited statements. Wockhardt FY2015 shows both INR crore and USD million for each year. The ledger uses the INR crore column and the owner profit below the minority allocation. Glenmark FY2014 uses the owner capital subtotal above non-controlling interest and the explicitly allocated owner profit. Apollo Hospitals FY2020 and Indian Hotels FY2022 print the audited balance sheet and income statement side by side on the cited PDF page. Borrowings remain missing when the audited amount could not be verified confidently. Publication dates shown in filenames or auditor signatures do not qualify.

| Cross-check | Owner profit | Owner equity | Source PDF pages |
| --- | ---: | ---: | --- |
| Wockhardt FY2015 | ₹404.91 crore | ₹3,715.35 crore | 35 and 34 |
| Glenmark FY2014 | ₹5,422.75 million | ₹29,832.80 million | 95 and 94 |
| Apollo Hospitals FY2020 | ₹4,548 million | ₹33,391 million | 155 |
| Indian Hotels FY2022 | −₹247.72 crore | ₹7,062.25 crore | 136 |

| Calendar year | One-year verified observations | One-year ranks passing | Three-year verified observations | Three-year ranks passing |
| --- | ---: | ---: | ---: | ---: |
| 2015 | 1,553 | 80 of 100 | 311 | 0 |
| 2016 | 437 | 0 of 98 | 236 | 0 |
| 2017 | 0 | 0 of 100 | 0 | 0 |
| 2018 | 84 | 0 of 98 | 0 | 0 |
| 2019 | 256 | 0 of 98 | 0 | 0 |
| 2020 | 177 | 0 of 100 | 0 | 0 |
| 2021 | 76 | 0 of 100 | 0 | 0 |
| 2022 | 96 | 0 of 100 | 0 | 0 |
| 2023 | 5,832 | 64 of 98 | 109 | 0 |
| 2024 | 11,708 | 100 of 100 | 174 | 0 |
| 2025 | 3,671 | 74 of 98 | 96 | 0 |
| 2026 through 14 Dec | 121 | 0 of 94 | 111 | 0 |

The single-year gate admitted 2015, 2023, 2024 and 2025. It requires 10 issuers and 20% coverage on at least half the nonempty ranks in four years, including one before 2020. The three-year gate still needs 10 issuers and 80% coverage in every nonempty rank. The single-year overlay's adjustment activates only on the 318 covered rank events. In 2016–2022 and 2026, decisions keep their baseline ranks, although positions opened in earlier periods can affect returns after the active dates. Results from the full continuous account remain exploratory because source recovery was targeted at observed ranking frequency and the underlying historical membership and sector evidence is incomplete.

The three-year model needs dated restatements or original filings for the ranked ISINs identified by the ceiling. For example, IBULHSGFIN occurred in 97 ranks in 2015, but the retained source has no list under that historical ticker. Resolving it requires an authoritative effective-date identity bridge and public timestamps for the reporting documents. The 39 reports with unavailable public times require an exchange or issuer publication record tied to the exact copy. Downloading additional copies, transcribing figures and broadening PDF layout support can improve verifiable coverage within the inventory. They cannot establish the missing dates or make a limited source ceiling pass on their own.

## Matched after-cost results

The previously specified ROE overlay added 0.20 times the centered verified ROE percentile to the momentum percentile. Missing ROE retained its baseline score. The continuous ₹10 lakh accounts shared the same action-aware fills, precommitted sizing, exits, risk limits and cost assumptions as the corrected momentum accounts. Benchmark comparisons use all 2,960 matching closes of the official Nifty 500 price and gross total-return indices. [Complete matched accounts, recovery, annual returns, regimes and benchmarks](nifty500_single_year_roe_results.json)

| Profile | Cost | Net CAGR baseline → overlay | Instrument win rate baseline → overlay | Max drawdown baseline → overlay | Overlay median 3-year CAGR excess vs gross TRI |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fast | 25 bps | 16.24% → 16.03% | 46.28% → 47.02% | 30.47% → 30.46% | +6.43 pp |
| Fast | 50 bps | 14.95% → 14.84% | 44.99% → 45.48% | 30.67% → 31.21% | +5.12 pp |
| Defensive | 25 bps | 10.52% → 9.90% | 51.62% → 51.64% | 14.18% → 14.20% | −4.66 pp |
| Defensive | 50 bps | 9.88% → 9.23% | 50.81% → 50.85% | 14.55% → 14.40% | −5.32 pp |
| Breadth | 25 bps | 15.29% → 14.58% | 51.13% → 51.45% | 24.65% → 24.50% | −0.30 pp |
| Breadth | 50 bps | 14.30% → 13.46% | 50.47% → 50.33% | 25.65% → 25.75% | −1.36 pp |
| Buffered Breadth | 25 bps | 15.82% → 15.03% | 51.07% → 50.85% | 24.89% → 24.77% | +0.20 pp |
| Buffered Breadth | 50 bps | 14.78% → 13.99% | 50.27% → 49.80% | 25.28% → 25.07% | −0.76 pp |

All eight overlay accounts had lower net CAGR, by 0.11 to 0.83 percentage points. Every pairwise change in CAGR, closed-instrument win rate and drawdown versus its own momentum account was below 1.00 point. Fast exceeded the 25% drawdown ceiling at both costs. Breadth and Buffered Breadth exceeded it at 50 bps. Buffered Breadth was the only overlay to satisfy the 15% fallback and 25% drawdown cap at 25 bps. Its drawdown was 24.77%, its worst calendar year was 2018 at −3.61%, and its longest completed recovery was 469 sessions. Its 50 bps result missed both absolute thresholds. The study supplies no basis for promoting the overlay.

The official indices earned 11.23% price CAGR and 12.44% gross TRI CAGR on the matched closes. Fast and both Breadth overlays exceeded both benchmarks on full-window CAGR at both costs. Defensive fell below both. Gross TRI assumes dividend reinvestment and bears no account trading costs. The account may omit unresolved distributions, so benchmark excess remains conditional on the documented corporate-action coverage.

## Reproduce

Use the same retained archive and known filing snapshots. The 123,930-row intermediate rank export and source files live in the retained filing cache. These commands use the existing runner and have no production side effects.

```sh
filings="$HOME/.cache/swing-trading-ai-assistant/nifty500-filing-inventory-2026-12-16"
runner=research/rotation_challenger/portfolio_research.py
ledger=research/rotation_challenger/nifty500_pdf_rank_frequency_extended.json
export PYTHONPATH=.:research/rotation_challenger
.venv/bin/python "$runner" "$HOME/SwingTradingAIAssistantData" \
  --recover-historical-quotes --announced-exit --factor-study \
  --filing-rank-export "$filings/rank-opportunities.csv"
.venv/bin/python "$runner" --filing-ceiling "$filings/rank-opportunities.csv" "$filings" \
  research/rotation_challenger/nifty500_filing_recovery_ceiling.json
.venv/bin/python "$runner" --filing-recheck "$filings/rank-opportunities.csv" "$filings" \
  "$ledger" "$HOME/SwingTradingAIAssistantData" \
  research/rotation_challenger/nifty500_filing_recovery_recheck.json
.venv/bin/python "$runner" "$HOME/SwingTradingAIAssistantData" \
  --recover-historical-quotes --announced-exit --factor-study --quality-only \
  --fundamentals-root "$filings/verified-filings" --quality-pdf-ledger "$ledger"
```
