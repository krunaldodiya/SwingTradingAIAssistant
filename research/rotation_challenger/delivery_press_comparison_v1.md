# Can the preceding NSE press issue identify equity events?

19 December 2026 IST · Retrospective comparison · No calendar authorization or trading change

The 10 dated [NSE daily reports](https://www.nseindia.in/all-reports) for 7–11 and 14–18 December 2026 provided 9 adjacent issue pairs. For each pair compare EQ rows with ex-date equal to the later issue date. Count symbols and exact trimmed symbol–purpose pairs separately, preserving repeated terms. The session is fixed within each pair. No ticker translation or inference from the record date. The denominator counts observations in these files only.

| Later issue in December | Earlier issue | Shared EQ symbol observations | Shared purpose observations |
|---|---|---:|---:|
| 8, 9, 10, 11 | 7, 8, 9, 10 respectively | 7 | 7 |
| 14, 15, 16, 17 | 11, 14, 15, 16 respectively | 0 | 0 |
| 18 | 17 | 2 | 2 |

Neither side had an unmatched dated EQ entry. 6 EQ row appearances across the 10 files lacked an ex-date and are excluded from dated matching. An archive can repeat an undated entry. This comparison cannot detect an event missing from both reports. The files were retrieved retrospectively, without proof of their earlier publication times or subsequent revisions. They cannot support walk-forward or pre-open clearance.

The [18 December archive](https://nsearchives.nseindia.com/archives/equities/bhavcopy/pr/PR181226.zip) contained 97 corporate-action rows. 16 listed 21 December as the ex-date and 0 were EQ. None of those 16 or the 20 undated rows matched any of the 10 verified evening shortlist symbols. The BC table lacks ISIN, so even a positive symbol match would need verification. No holdings or candidate lists were sent to the exchange.

[NSE member report description](https://www.nseindia.in/static/products-services/equity-market-data-reports-download) and the [earlier source audit](NIFTY500_PAPER_CORPORATE_ACTION_COVERAGE.md) distinguish the clearing-member report from the BC file. A current authorized release, scope and amendment evidence remain unavailable. Keep eligibility unknown when a notice is absent. No changes to the scheduled jobs or the private account.

[Run the comparison](delivery_press_comparison.py) with the original sealed ranking and its scheduled projection available. First use retrieves missing archives through the existing bounded transport under the dedicated research data root. Later runs compare with [the original digests and counts](delivery_press_comparison_v1.json) and reject drift. [Tests](test_delivery_press_comparison.py) cover series, dates, revised and duplicate terms, malformed or conflicting members, response binding, cache reuse and absence of clearance.
