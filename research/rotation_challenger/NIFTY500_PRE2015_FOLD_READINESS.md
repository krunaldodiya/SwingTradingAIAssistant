# Nifty 500 pre-2015 fold readiness

17 December 2026, IST

**2021 remains the earliest supported retrospective fixed-policy score, with five complete years and partial 2026. Zero genuinely unseen years are established.** The next candidate, 2020, requires full 2014–2018 development, 2019 validation and 252 earlier feature sessions. The retained index and stock files supply the underlying dates for that extension. The archive does not establish when the 2014 constituent rosters became public or cover all effective membership changes. No earlier score was produced. [Frozen 2021 chronology](NIFTY500_FIXED_CHRONOLOGY_EQ_SCALE_2021.md) · [Readiness audit with dates and hashes](nifty500_pre2015_fold_readiness_v1.json)

## What the archive supports

| Year | Digest- and session-verified Bhavcopies | Matched Nifty 500 index and positive-volume EQ dates | Universe evidence |
|---|---:|---:|---|
| 2011 | 130, beginning 22 June | 130 matched dates through 30 December | Incomplete, including earlier legacy files without ISIN |
| 2012 | 252 | 251 | No complete dated roster in the retained probe |
| 2013 | 250 | 250 | Nine dated 500-name snapshots including the April CSV. No full-year, verified publication and transition sequence |
| 2014 | 244 | 244 | Twelve dated 500-name snapshots including the recovered February PDF. No verified publication and transition sequence |

The index receipt contains 12 digest-verified, date-bounded NSE responses. Each of its 745 dates joined to an exact-date Bhavcopy with valid positive-volume EQ identities. On 11 November 2012 the archive has 14 ETF rows coded `EQ` and no matched Nifty 500 index observation. That date is excluded from fold inputs. The 252 stock-and-index dates immediately before 2014 are 28 and 31 December 2012 plus all 250 matched 2013 dates. They establish the available price calendar. The 2021 freeze admitted only eight before 2014 as matched feature sessions. The remaining 244 still need a causal feature panel with verified security identities and corporate-action treatment. The raw availability count applies no future-survival filter. [Prior archive acquisition and identity audit](NIFTY500_HISTORICAL_INPUT_READINESS.md#training-inputs) · [Session counts and exact warm-up dates](nifty500_pre2015_fold_readiness_v1.json)

### Roster recovery and limits

- The original February 2014 receipt missed a nested PDF because the member matcher used the whole ZIP path. The research runner now matches on the filename, reads the member in memory and rejects ambiguous PDF matches through the existing single-member check. The recheck wrote a separate receipt. The printed date is 28 February 2014. Independent PDF column positions confirmed 500 names and 500 weights totaling 100.09%, and all 500 symbols bound to distinct same-session ISINs. The PDF metadata is dated 3 March 2014 and the archive's retained HTTP `Last-Modified` is 20 May 2017. Neither establishes the contemporaneous public availability date. [Nifty Indices February ZIP](https://www.niftyindices.com/Indices_-_Market_Capitalisation_and_Weightage/indices_dataFeb2014.zip)
- April 2013 contains a nested CSV instead of a PDF. The bounded probe verified the index label and printed date of 18 April, 500 unique symbols, weights totaling 100.000003%, and same-session ISIN binding for all 500. It retained the CSV under its digest in the existing market data root and left the original receipt intact. The archive member timestamp of 29 April does not establish when the file became public. [Nifty Indices April ZIP](https://www.niftyindices.com/Indices_-_Market_Capitalisation_and_Weightage/indices_dataApr2013.zip)
- Using the existing **assumed** activation rule of 35 calendar days after the printed date or one day after the latest archive/PDF metadata, whichever is later, and a 35-day carry, February fills the gap from 232 to 244 covered 2014 dates. That estimate has 473–500 same-day positive-volume EQ identity matches and 433–473 members with 241 consecutive positive-volume raw EQ closes up to the date. Those are raw-data diagnostics before action adjustment or strategy eligibility. PDFs alone cover 121 of 250 dates in 2013 under the same assumption. The April CSV could add 25, bringing the estimate to 146 of 250. The retained notice ledger starts 20 February 2015 for Nifty 500, and the retained timestamped constituent-web archive starts in May 2022. The pre-2015 evidence verifies dated snapshots and zero sessions with a complete, publication-verified universe. [Monthly and daily coverage](nifty500_pre2015_fold_readiness_v1.json) · [Notice ledger](historical_membership_notices.csv)

### Earlier folds under the same rule

| First scored year | Required development | Validation | What prevents a scored run |
|---|---|---:|---|
| 2021 | 2015–2019 | 2020 | Retrospective score already available with 252 feature sessions. This is an inspected period. |
| 2020 | 2014–2018 | 2019 | Full 2014 development remains unadmitted. All 252 earlier price dates are available, with eight admitted to the frozen feature panel. |
| 2019 | 2013–2017 | 2018 | 2013 and 2014 remain unadmitted. 30 December 2011 plus 251 matched 2012 sessions complete the raw 252-session warm-up. Dated membership and feature admission are still required. |
| 2018 | 2012–2016 | 2017 | 2012–2014 remain unadmitted. 130 retained pre-2012 dates match the benchmark and EQ archives, leaving at least 122 missing before feature admission. |
| 2017 or earlier | Starts in 2011 or earlier | 2016 or earlier | The available ISIN-bearing data do not cover the earliest full development year, and the required preceding warm-up extends further into legacy files without ISIN. |

## Smallest path to a 2020 score

Obtain one authenticated opening-2014 CNX 500 roster known by the first 2014 decision, plus a complete sequence of timestamped additions, removals and corrections effective through year-end. Dated daily constituent files with reliable publication evidence would also cover the gap. The December 2013 and 2014 month-end snapshots can then reconcile the resulting sequence. Admit the 252 actual feature dates by ISIN, verifying action and successor handling for the instruments used. If the required features need earlier daily membership, obtain that history for the affected calculations before admission. This is a smaller task than a broad price download. The check did not certify early action coverage or industry labels.

Version the support calendar independently of the account grid. Admit 2014 only as a full matched development year, and keep the original January 2015 sleeve phase anchor and existing cost and V3/V4 controls. Preserve the 2021 results as a separate flat-start reference. Five complete inspected years remain below the 10-year requirement. The June 2022 VBL accounting exception still leaves the retained V3 and V4 results diagnostic. [2021 scope, controls, and accounting exception](NIFTY500_FIXED_CHRONOLOGY_EQ_SCALE_2021.md)

## Verification

The evidence JSON records the verified NSE index receipt hash, monthly receipt and content hashes, exact per-session roster counts, and the April CSV and February PDF audit. To reproduce the date intersection, read `backfill/nifty500-index-price-2012-2014-verified.json` from the dedicated data root, verify each `raw_response` hash, and read the dates through `NseBhavcopyProvider._read_cached_session`. For snapshots, use `monthly_report_identity` for same-day binding, the report date and metadata for the assumed activation, and the last assumed roster within its 35-day carry. Use only stock date and ISIN evidence up to the date being counted. The February receipt `universe_snapshots/official-nifty500-monthly/2014-02.nested-member-v1.json` and April digest-named CSV are separate from the frozen loader inputs. The existing frozen replay uses its archived runner.

The full research test directory passed **189 tests** with the project-wide coverage plugin disabled for this targeted run. Ruff passed on the two edited Python files. [Research runner](portfolio_research.py) · [Regression tests](test_practical_gates.py)

## 17 December evening extension

[Date-level intersection](nifty500_pre2015_raw_warmup_dates_2026-12-17.csv) covers 875 verified price-index closes and exact-date NSE archives. Each count is distinct positive-volume EQ ISINs after excluding invalid symbol and ISIN keys, across the exchange before Nifty 500 membership filtering. No roster or trade eligibility is inferred from that count.

Using the existing bounded NSE transport, retain three official historical index responses from 22 June through 30 December 2011 under the dedicated data root. Verify exact request bounds, reported row counts, response digests, benchmark names and unique positive closes with `official_nifty500_price_responses(..., warmup=True)`. Read each Bhavcopy via the existing cached-session reader. No additional downloader or changes to the account calendar.

| Receipt under backfill | SHA-256 | Sessions |
|---|---|---:|
| nifty500-index-price-2011-h2-verified.json | 0ca5c7495fc510fc65c17cd135fdb348e0516c12e564c8ea09c53fd47b8408fc | 130 |
| nifty500-index-price-2012-2014-verified.json | d6d0c2ad93c26368e012474abb761515fa701213bba570818a56c071a04ac58a | 745 |

The last 252 raw dates before 2013 begin on 30 December 2011. Before 2014 they begin on 28 December 2012, and before 2015 on 19 December 2013. Earlier folds still need historical constituent identities and timely evidence. No scored window changed.
