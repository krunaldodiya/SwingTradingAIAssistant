# Nifty 500 historical membership evidence audit

16 December 2026 IST · Rank-first industry-ranked Buffered Breadth · 1 January 2015 through 14 December 2026

## March 2021 to February 2022

All 12 reports were recovered from the original PDFs. The exchange put some symbols on a separate line when issuer names wrapped, with the weight above the symbol. The old line parser missed those symbols. Each PDF was checked against the acquisition SHA-256 and parsed again. A separate check counted text by its PDF page and column coordinates. It found 501 unique symbols and 501 printed weights in every report and agreed on every symbol and the total weight for each report. This completeness check used only the PDFs. Bhavcopy was joined separately to identify which securities traded on the report date. The twelve original rejection receipts and original PDFs were preserved. [Per-report dates, counts and digests](nifty500_wrapped_report_verification.json) · [Nifty Indices monthly archive](https://niftyindices.com/reports/monthly-reports)

## What the public records support

- The 144 monthly archives contain 88 full rosters from December 2014 through March 2022. December 2014 supplies the opening reference and 87 fall inside the scored window. The 56 later archives through November 2026 omit the Nifty 500 constituent table. A date printed in a report establishes the date it describes. PDF and ZIP metadata and the origin modification header do not establish when the public could first see it. [March 2022 archive](https://www.niftyindices.com/Indices_-_Market_Capitalisation_and_Weightage/indices_dataMar2022.zip) · [April 2022 archive](https://www.niftyindices.com/Indices_-_Market_Capitalisation_and_Weightage/indices_dataApr2022.zip)
- Adjacent rosters have 539 net ISIN additions and 538 net removals. Retained directional notices explain 395 additions and 390 removals. The unexplained changes can include identity changes. There were 32 same-ISIN ticker changes and 68 same-ticker changes in ISIN between monthly endpoints. Different ISINs were kept separate. The retained notice ledger contains 23 repeated same-direction sequences and two cancellations. Its effective-day identity check found zero adjacent ISIN conflicts where both quotes were available. [Notice archive](https://www.niftyindices.com/press-release) · [Pair and conflict details](nifty500_membership_evidence.json)
- The exchange’s inclusion/exclusion workbook contains 2,495 issuer-name and effective-date rows through 14 September 2020. It records 737 changes in the overlapping study years, including 134 clauses on 31 effective dates for which the retained ledger lacks the corresponding effective-date and direction key. The workbook lacks original release timestamps and ISINs. It identifies gaps but was excluded from decision-time proof. [NSE inclusion/exclusion workbook](https://archives.nseindia.com/content/indices/IndexInclExcl.xls) · [Cross-check counts](nifty500_workbook_notice_crosscheck.json)
- NSE’s daily index-close archive was checked as a potential substitute. Its daily CSV contains index levels with no constituent roster. The remaining external requirement is a date-stamped historical constituent file for every decision session, or a contemporaneously published roster plus a complete, versioned record of effective changes and identity transitions. Nifty Indices advertises a daily constituent dataset. The publicly recovered records do not establish full daily coverage. [NSE daily index-close example](https://nsearchives.nseindia.com/content/indices/ind_close_all_31102024.csv) · [Nifty Indices data subscription](https://www.niftyindices.com/offerings/data-subscription)

## How much of the frozen account is supported

The audit reproduced 592 review dates and counted each security on each review separately. “Selected” counts target slots before fills. Coverage rows overlap across evidence tiers. A retrospective match can include an original October-fallback row.

| Evidence | Eligible security-sessions | Ranked security-reviews | Selected target slots |
| --- | ---: | ---: | ---: |
| Original total | 1,051,500 | 60,086 | 5,916 |
| Original October snapshot fallback | 986,569 | 58,788 | 5,487 |
| Original bounded notice estimate | 64,437 | 1,158 | 419 |
| Original October anchor on its own date | 494 | 140 | 10 |
| Match on official report date | 23,209 | 893 | 156 |
| Match in both adjacent rosters, with no retained intervening change | 445,556 | 22,851 | 3,327 |
| Announced boundary or same-session pre-close official CSV capture | 2,384 | 14 | 5 |

The 87 scored report dates overlap 16 reviews. On those 16 reviews, 893 of 903 ranked rows and 156 of 160 selected slots match the date-specific official rosters by ISIN. Across all 87 dates, 20,219 official EQ ISIN-session observations were outside the original eligible set. For an interior day, the adjacent-roster comparison requires two reports at most 35 calendar days apart and removes names with a retained intervening change. It corroborates 56.24% of selected slots retrospectively. The later roster was unavailable at the earlier decision. [Daily counts](nifty500_membership_evidence_by_session.csv) · [Annual counts and receipts](nifty500_membership_evidence.json)

The audit checked 14 archived versions of the official constituent CSV against the capture index digest and the timestamp returned by the archive. Three were visible by 15:30 IST on their exchange session, on 8 February 2024, 27 February 2024 and 30 September 2026. These establish what the official URL was serving at the capture time. They add 1,173 matching eligible security-session rows and cover none of the scheduled reviews. The five pre-cutoff selected slots (0.08%) are supported by prior-published notices at their effective boundaries. The other 5,911 lack direct decision-time confirmation in these sources. [Example archived official CSV](https://web.archive.org/web/20240207233933id_/https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv)

## Cutoff invariance

For each decision day, the prefix test rebuilds notice estimates using only notices published before that calendar day. It excludes the October anchor. Within the original eligible set, 940 observations relied on the 120-to-220-day extension created by a later opposite notice, after resolving overlapping intervals. All 940 disappear from the prefix estimate. These observations contribute zero ranked rows and zero selection slots. Across all original bounded estimates, 1,633 eligible observations and one ranked row disappear under the publication prefix. Ordinary 120-day carry and all opposite-notice extensions remain estimates and contribute zero to decision-time verified counts.

## Reproduce the audit

Use the existing research runner and integrated NSE Bhavcopy adapter from the repository root. The first two commands acquire source evidence or reuse its retained receipts. The last two use retained inputs. Raw source bytes and original acquisition receipts are under `universe_snapshots/official-nifty500-monthly` and `universe_snapshots/official-nifty500-archive` inside the data root.

```bash
export PYTHONPATH=.:research/rotation_challenger
.venv/bin/python research/rotation_challenger/portfolio_research.py --recover-nifty500-membership-reports "$HOME/SwingTradingAIAssistantData"
.venv/bin/python research/rotation_challenger/portfolio_research.py --recover-nifty500-archived-constituents "$HOME/SwingTradingAIAssistantData"
.venv/bin/python research/rotation_challenger/portfolio_research.py --verify-wrapped-nifty500-membership-reports "$HOME/SwingTradingAIAssistantData"
.venv/bin/python research/rotation_challenger/portfolio_research.py --audit-nifty500-membership-reports "$HOME/SwingTradingAIAssistantData"
.venv/bin/pytest -q --no-cov research/rotation_challenger tests/market_data/test_nse_bhavcopy.py
```

The audit measures membership evidence and deliberately stops before portfolio replay. The archived baseline and scheduled strategy are unchanged.
