# Nifty 500 historical fundamental coverage

16 December 2026 · 1 January 2015 through 14 December 2026

The [rank-frequency recovery and ROE study](NIFTY500_FILING_RECOVERY_STUDY.md) extends this six-issuer PDF pilot and records the first admitted single-year portfolio comparison.

The expanded inventory recovered **948 verified annual profit and equity fact sets from 561 tickers**. Across the matched historical replay, **zero of 123,930 eligible stock-at-rank observations** had the three consecutive, timely and admissible annual statements needed for the quality score. All **1,184** nonempty Fast/Breadth ranking events failed the predeclared minimum of 10 names and 80% coverage. Quality-only, combined and restricted momentum accounts were therefore gated out. This is a coverage result. Alpha, accuracy and drawdown for those arms remain unmeasured. [Filing inventory](nifty500_filing_inventory.json) · [Rank opportunity audit](nifty500_quality_opportunity_audit.json)

## Sources and eligibility

The request roster is the union of 494 EQ ticker labels in the retained official October 2026 Nifty 500 snapshot and 743 historical notice tickers with observed EQ quotes. There are 257 shared labels and 980 distinct request labels. A ticker can represent an alias and does not imply membership on every day. The replay joins by contemporaneous ISIN and uses the same official announced-exit membership overlay as the retained price study. Completeness of that overlay and point-in-time industry classification remain open.

| Official source | Requested tickers | Nonempty | Empty | Unavailable | Truncated |
| --- | ---: | ---: | ---: | ---: | ---: |
| NSE legacy annual financial results | 980 | 841 | 139 | 0 | 0 |
| NSE annual-report documents | 980 | 902 | 78 | 0 | 0 |
| NSE annual-report XBRL | 980 | 685 | 295 | 0 | 0 |
| NSE integrated financial filings | 980 | 840 | 139 | 1 | 1 |

An empty response is an observation about this endpoint and ticker. It does not prove that an issuer failed to file. The integrated results request returned HTTP 502 once and returned a bounded first page once. Its annual column below counts audited consolidated 31 March XML links. Alternate fiscal year ends on that endpoint require independent verification. [NSE legacy financial results](https://www.nseindia.com/companies-listing/corporate-filings-financial-results) · [NSE annual reports](https://www.nseindia.com/companies-listing/corporate-filings-annual-reports) · [NSE integrated financial filings](https://www.nseindia.com/companies-listing/corporate-integrated-filing)

## Fiscal-year inventory

Each column counts distinct ticker labels for the fiscal year ending in the named calendar year. A link or a pair of publication timestamps does not establish the accounting fields. “Complete” means parent profit, positive parent equity and borrowing fields for nonbanks, or the supported bank facts. The rank audit separately applies the three-year, historical identity, classification and 15:30 IST rules.

| FY end | Legacy XML links | Verified profit and equity | Complete facts | Annual-report links | With both source times | Consolidated annual-report XML links | Integrated March XML links |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2012 | 0 | 0 | 0 | 570 | 31 | 0 | 0 |
| 2013 | 0 | 0 | 0 | 584 | 564 | 0 | 0 |
| 2014 | 0 | 0 | 0 | 586 | 521 | 0 | 0 |
| 2015 | 0 | 0 | 0 | 607 | 479 | 0 | 0 |
| 2016 | 0 | 0 | 0 | 629 | 584 | 0 | 0 |
| 2017 | 77 | 0 | 0 | 656 | 655 | 0 | 0 |
| 2018 | 439 | 0 | 0 | 682 | 666 | 0 | 0 |
| 2019 | 447 | 0 | 0 | 689 | 94 | 0 | 0 |
| 2020 | 584 | 0 | 0 | 692 | 80 | 1 | 0 |
| 2021 | 570 | 0 | 0 | 715 | 31 | 1 | 0 |
| 2022 | 624 | 5 | 5 | 741 | 105 | 1 | 0 |
| 2023 | 646 | 461 | 457 | 744 | 110 | 4 | 0 |
| 2024 | 671 | 471 | 467 | 777 | 434 | 44 | 0 |
| 2025 | 0 | 0 | 0 | 794 | 794 | 533 | 585 |
| 2026 | 0 | 0 | 0 | 802 | 802 | 483 | 597 |

The two recent structured columns inventory advertised attachments. The admitted-facts columns use the legacy adapter's captured documents. Read the [calendar-year replay table](nifty500_quality_opportunity_audit.json) for the opportunity denominator in every year. It ranges from 3,950 in 2015 to 24,104 in 2024. The 2026 denominator is 14,167 through 14 December.

## What the adapter recovered

- In the NSE-filed legacy taxonomy, exact audit, consolidation and financial-year tags identify the annual flow even when the generic XML period reports only the fourth-quarter start. The parser still requires the same issuer, year end, unique annual context, corresponding year-end stock contexts, exact owner-level tags, and verified source payloads. It calculates nonbank debt/equity from reported current and noncurrent borrowings and positive parent equity. The bank template uses its published after-minority income and capital plus reserves where present, then applies the financial-sector neutral debt component.
- Reprocessing the original five-issuer sample admitted nine fact sets. FY2024 examples in ₹ crore include Reliance parent profit of 69,621 and parent equity of 793,481, Bharti Airtel owner profit of 7,467 and parent equity of 82,018.8, and HDFC Bank owner profit of 64,062.04 and parent equity of 453,742.53. The figures were cross-checked against official statements. [Reliance FY2024 filing](https://nsearchives.nseindia.com/corporate/RELIANCE_07082024143850_SE_IAR.pdf#page=133) · [Bharti Airtel FY2024 financial statements](https://www.airtel.in/airtel-annual-report-2023-24/pdf/Bharti%20Airtel%20IR%2023-24%20financial%20statements.pdf#page=98) · [HDFC Bank FY2024 annual report](https://www.hdfc.bank.in/content/dam/hdfcbankpws/in/en/pdf/annual-reports/2023-24/integrated-annual-report-2023-24.pdf#page=412)
- The broad attachment capture stored 4,021 files and reused one. It found 3,229 missing-attachment placeholders and 61 HTTP 404 records carrying a real attachment URL. All 60 distinct real URLs retried on the other official NSE archive host also returned 404. Among retrieved FY2017–22 XML, many older documents have annual profit facts referring to undefined contexts and lack the matching verified annual balance sheet. The parser leaves these out. In FY2023, 75 document rows lacked parent profit, 73 lacked positive parent equity, and 78 lacked a supported debt input. The corresponding FY2024 counts were 74, 71 and 75, alongside 50 rows with missing or unusable filing metadata. Missing-field counts can overlap.
- The cutoff is the later of the official broadcast and dissemination timestamps. A later revision enters at its own publication time. Conflicting versions with the same latest timestamp block that period until a later, unique revision is observed. Absence of an archived version cannot establish that the observed version history is complete.

## Alternate filings and remaining evidence

- The public BSE annual-report and results API routes returned HTTP 403 for all ten requests across Reliance, HDFC Bank, Infosys, Bharti Airtel and Larsen & Toubro. This records access from this environment. It leaves BSE's historical coverage unknown. [BSE corporate results](https://www.bseindia.com/corporates/Comp_Resultsnew.aspx)
- All five NSE FY2014–15 annual-report bundles downloaded and yielded searchable issuer PDFs. The report layouts differ, and stock and annual profit fields require exact consolidated statements, column years, units and bank-specific treatment. Publication-dated PDFs are a credible early bridge. For FY2012, only 31 ticker labels in this inventory had both listed exchange timestamps, so that initial lookback also requires original publication records from issuer or exchange archives or another verified source. [Infosys FY2014–15 NSE bundle](https://nsearchives.nseindia.in/annual_reports/AR_6038_INFY_2014_2015_25052015182909.zip) · [Reliance FY2014–15 NSE bundle](https://nsearchives.nseindia.in/annual_reports/AR_6032_RELIANCE_2014_2015_25052015103822.zip)
- Four FY2025 integrated XML samples published by NSE contain their own ISIN and audited annual flow contexts. Three other official FY2025 annual-report XBRL samples contain both current and prior-year consolidated financial facts. These alternate samples were verified for structure and excluded from strategy eligibility. Their source-specific timestamps, fiscal and issuer binding, revision policy and coverage need verification at scale. A previous-year comparative first published in a later report can only be used from that report's publication time. [NSE integrated financial filings](https://www.nseindia.com/companies-listing/corporate-integrated-filing)

The next engineering pass should prioritize the actual early rank candidates. Recover the original annual publication receipts for FY2012–14, build validated PDF extraction for recurring report layouts with independent checks of owner profit, positive owner equity, borrowings and bank fields, then replay coverage before expanding extraction. Complete modern structured coverage in parallel through typed Integrated Filing and annual-report XBRL support. Report unavailable identities and revisions explicitly. The full-window study stays gated until every nonempty rank has at least 80% verified coverage and 10 names.

## Reproduce from retained evidence

Run from the project root. The cache contains the original request receipts, response bodies and hashes. The report JSON contains aggregate counts, source receipt hashes and alternate probe results. Both commands run offline against retained inputs and leave the scheduled Nifty 500 V3 workflow untouched.

```sh
filings="$HOME/.cache/swing-trading-ai-assistant/nifty500-filing-inventory-2026-12-16"
.venv/bin/python -m swing_trading_ai_assistant.fundamentals.cli inventory-audit \
  --inventory-dir "$filings"

PYTHONPATH=.:research/rotation_challenger .venv/bin/python \
  research/rotation_challenger/portfolio_research.py "$HOME/SwingTradingAIAssistantData" \
  --recover-historical-quotes --announced-exit --factor-study --quality-coverage-only \
  --fundamentals-root "$filings/verified-filings"
```

## Follow-up · Consecutive filings and verified PDF bridge

### Why the original structured audit yielded zero ranked triples

Before the source-period and trading-identity joins, 188 filing ISINs had one distinct fiscal year, 370 had two, and only VBL, Crisil and Rain Industries had three. The three files for each of those issuers covered the calendar years ending December 2022, 2023 and 2024. The original filing metadata retained VBL's INE200M01013 after the June 2023 change to INE200M01021 and September 2024 change to INE200M01039. Crisil's filings retained INE007A01017 while historical Bhavcopy shows INE007A01025. Their exact filing ISINs never reached the eligible Nifty 500 ranks. Rain's ISIN matched four ranking observations, all blocked by unknown industry classification. [Rank-level trace and archive-priority lists](nifty500_quality_triple_trace.json) · [MSE VBL June 2023 identifier change](https://www.msei.in/SX-Content/Circulars/2023/June/Circular-13622.pdf) · [NSE VBL September 2024 identifier change](https://nsearchives.nseindia.com/content/circulars/CML63833.pdf) · [NSE Crisil listing identity](https://www.nseindia.in/get-quote/equity/CRISIL/Crisil-Limited)

A separate accounting check found both of Crisil's 2022 and 2024 annual owner/minority allocation fields marked zero despite reported positive consolidated profit. The 2024 company report independently confirms ₹684.07 crore in total consolidated profit. The adapter quarantines the contradictory allocations, reducing the admitted legacy sample by 121 annual sets, from 948 to 827. The relaxed publication-field policy recovered no additional legacy XML facts in this cache. [Crisil FY2024 annual report, p. 43](https://www.crisil.com/content/dam/crisil/investors/annual-reports/2024/annual-report/crisil-annual-report-2024.pdf#page=43)

The stage counts use the historical ISIN and exact rank opportunity. The priority list places Asian Paints, Reliance and Hindustan Unilever at 368, 364 and 358 blocked rank observations in 2015–19. TVS Motor, Sun Pharma and Torrent Pharma lead 2020–26 at 550, 542 and 535. Counts repeat across Fast and Breadth decisions.

### Publication and source binding

One independently verified public dissemination date is sufficient. A second valid timestamp is used when available and later. Date-only evidence becomes eligible from the next calendar day at midnight IST, so it cannot enter the stated day's prior-close ranks. Receipt time, audit signature or the file-name date alone cannot stand in for public availability. A prior-year comparative is dated to the report that contained it when that is the available source.

The reviewed PDF ledger captures the original NSE listing digest, URL, PDF digest, report year, pages of the audit, income and balance-sheet statements, units and the exact historical EQ ISIN with a Bhavcopy digest. The adapter verifies those bindings offline and admits the reviewed amounts with the later of the publication time and the conservative end of the identity-confirmation date. The pilot uses manually reviewed page-level facts. It establishes a path for targeted recovery while keeping PDF layout automation and unresolved identities out of the admitted evidence. [Reviewed debt and owner-level statement values](nifty500_pdf_filing_bridge.json)

| Issuer | Annual report | NSE public dissemination (IST) | PDF pages (audit, equity, profit) |
| --- | ---: | --- | --- |
| Reliance | FY2013 | 8 May 2013 18:05:01 | 163, 164, 165 |
| Reliance | FY2014 | 22 May 2014 12:05:02 | 221, 222, 223 |
| HDFC Bank | FY2013 | 18 Jun 2013 18:05:02 | 115, 116, 117 |
| HDFC Bank | FY2014 | 12 Jun 2014 13:05:02 | 129, 130, 131 |
| Hindustan Unilever | FY2013 | 16 Jul 2013 12:05:02 | 112, 116, 117 |
| Hindustan Unilever | FY2014 | 19 Jun 2014 12:05:03 | 126, 130, 131 |
| Asian Paints | FY2013 | 8 Jun 2013 15:05:02 | 87, 90, 91 |
| Asian Paints | FY2014 | 5 Jun 2014 12:05:03 | 81, 84, 85 |
| Sun Pharma | FY2023 | 27 Jul 2023 20:05:01 | 195, 206, 207 |
| Sun Pharma | FY2025 | 4 Jul 2025 17:51:00 | 215, 226, 227 |
| TVS Motor | FY2023 | 26 Jun 2023 21:05:02 | 98, 102, 102 |
| TVS Motor | FY2025 | 26 Jul 2025 14:44:36 | 146, 150, 150 |

### Separate single-year ROE coverage gate

The overlay adds 0.20 times the centered cross-sectional percentile of the latest verified annual owner profit over ending parent equity to the baseline momentum percentile. Missing facts contribute exactly zero adjustment. All baseline candidates, position sizing and downstream trading rules remain in place. A rank needs at least 10 verified issuers and 20% coverage to apply any adjustment. To run a full-window comparison, predeclared coverage requires that at least half of nonempty ranks meet that condition in four calendar years, including at least one before 2020. This exploratory hurdle checks availability across the long window. The original three-year model retains its 80%-and-10-per-rank gate.

### Verified replay outcome

The expanded PDF ledger added 20 annual fact sets across six issuers. Together with 827 retained structured filings, the replay evaluated 847 fact sets across 490 tickers. It recovered 302 of 123,930 three-year observations (0.24%), up from zero. Availability came from Asian Paints (64), Hindustan Unilever (60), Reliance (14), Sun Pharma (68) and TVS Motor (96). HDFC Bank's reviewed statements bound to its historical ISIN, which never produced an eligible rank in this replay. All 1,184 nonempty ranks still failed the original coverage gate.

| Decision year | Three-year observations | Single-year ROE observations | Single-year ranks meeting coverage |
| --- | ---: | ---: | ---: |
| 2015 | 138 | 138 | 0 of 100 |
| 2016–2022 | 0 | 0 | 0 of 694 |
| 2023 | 0 | 5,761 | 64 of 98 |
| 2024 | 0 | 11,708 | 100 of 100 |
| 2025 | 53 | 3,671 | 74 of 98 |
| 2026 through 14 Dec | 111 | 121 | 0 of 94 |
| Total | 302 | 21,399 | 238 of 1,184 |

Only 2023, 2024 and 2025 met the overlay's calendar-year condition. The rank preview changed the selected targets in 223 covered ranks. Both coverage gates blocked portfolio tests, so there are no corresponding profitability, accuracy or drawdown results. The priority backlog is to expand publication-dated, page-verified filings for the 2015–22 ranks and validate more FY2025–26 structured sources. Complete VBL's filing-to-trading split lineage only with exchange evidence and exact effective sessions, resolve Crisil's legacy owner allocation and identity independently, and recover a contemporaneous industry classification for Rain in its four eligible observations. [PDF-augmented opportunity audit](nifty500_quality_pdf_replay.json)

Reproduce the PDF-augmented audit with the same retained archive and reviewed ledger.

```sh
filings="$HOME/.cache/swing-trading-ai-assistant/nifty500-filing-inventory-2026-12-16"
PYTHONPATH=.:research/rotation_challenger .venv/bin/python \
  research/rotation_challenger/portfolio_research.py "$HOME/SwingTradingAIAssistantData" \
  --recover-historical-quotes --announced-exit --factor-study --quality-coverage-only \
  --fundamentals-root "$filings/verified-filings" \
  --quality-pdf-ledger research/rotation_challenger/nifty500_pdf_filing_bridge.json
```
