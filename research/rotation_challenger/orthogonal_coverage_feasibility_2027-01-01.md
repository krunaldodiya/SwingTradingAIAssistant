# Orthogonal free-source coverage and feasibility report

- Report date (IST): `2027-01-01`
- Generated at (IST): `2027-01-01T18:00:00+05:30`
- Requested decision cutoff (IST): `None`
- Schema: `orthogonal-coverage-feasibility@v1`
- Issue #636 disposition: `CLOSE_ON_PR_MERGE_ENGINEERING_AND_COVERAGE_REPORT_COMPLETE_DELIVERY_01_TRACKED_IN_654`
- Strategy pre-registration allowed: `false`
- Storage root label: `APPROVED_DATA_ROOT_NO_ORTHOGONAL_STORE`

## Readiness separation

- Engineering status: `IMPLEMENTED_OFFLINE_VERIFIED`
- Data readiness: `INSUFFICIENT_PROSPECTIVE_HISTORY` (`data_ready=false`)
- Persisted verified sessions: `0`
- Published public-receipt sessions (not hash-verified): `1`
- Delivery-01 gate: `NOT_MET` (`INSUFFICIENT_PERSISTED_PROSPECTIVE_HISTORY`)

## Persisted verified store

- Coverage manifests: `0`
- Verified source artifacts: `0`
- Session range: `None` .. `None`
- Duplicate same-session snapshots: `0`

## All eight inputs

| Source | Persisted receipts | Persisted statuses | Published summary status | Historical depth | Key limitations |
|---|---:|---|---|---|---|
| `nse-sec-bhavdata-full` | 0 | COLLECTED=0, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0 | COLLECTED=1, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0 | `PARTIAL_ARCHIVE_DEPTH_DEFERRED_DATA_GAP_PRE_BOUNDARY` (AVAILABLE_PARSED=5, NOT_FOUND=4) | Delivery % is distinct from raw volume and must not be inferred from OHLCV or Bhavcopy.; Historical 2015-2026 archive depth and layout changes must be checked against a bounded official probe before any backtest claim.; Bounded official archive probe sampled NOT_FOUND before first AVAILABLE_PARSED sec_bhavdata_full sample; full 2015-2026 historical backtest is blocked (PARTIAL_ARCHIVE_DEPTH_DEFERRED_DATA_GAP_PRE_BOUNDARY); boundary is between_last_404_sample_and_first_200_sample(last_not_found=2019-09-02, first_available=2019-10-01) rather than an exact date; cross-check only where both layouts exist; sparse samples are SPARSE_SAMPLES_NOT_CONTINUOUS_COVERAGE_PROOF. |
| `nse-mto-delivery` | 0 | COLLECTED=0, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0 | COLLECTED=1, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0 | `ARCHIVE_AVAILABLE_SAMPLED_PROSPECTIVE_CUTOFF_CAVEATS` (AVAILABLE_PARSED=5, NOT_FOUND=0) | Cross-check EQ delivery quantity and traded quantity against sec_bhavdata_full while noting the common exchange origin.; Historical archive depth must be checked against a bounded official probe and is not contemporaneous prospective capture.; Historical depth is archive availability, NOT contemporaneous capture receipts.; Required cross-check against sec_bhavdata_full on the overlapping layout; the common exchange origin is noted.; MTO publication time after close means an intraday-close t signal cannot use day t MTO; the late-feed rule uses t-1 uniformly and no publication proof exists (descriptive only).; Bounded official MTO probe outcomes: AVAILABLE_PARSED=5, NOT_FOUND=0, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0, TRANSPORT_ERROR=0; sparse samples are SPARSE_SAMPLES_NOT_CONTINUOUS_COVERAGE_PROOF. |
| `nse-announcements` | 0 | COLLECTED=0, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0 | COLLECTED=1, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0 | `PROSPECTIVE_SNAPSHOT_ONLY_DEFERRED_DATA_GAP` | Missing or date-only broadcast timestamps remain explicit unavailable records.; Snapshots are first-observed evidence and cannot provide historical as-published coverage. |
| `nse-board-meetings` | 0 | COLLECTED=0, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0 | COLLECTED=0, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=1 | `PROSPECTIVE_SNAPSHOT_ONLY_DEFERRED_DATA_GAP` | Scheduled meeting notices are separate from outcomes; missing broadcast timestamps stay explicit.; Snapshots are first-observed evidence and cannot provide historical as-published coverage. |
| `nse-india-vix` | 0 | COLLECTED=0, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0 | COLLECTED=1, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0 | `ARCHIVE_AVAILABLE_SAMPLED_SESSION_ALIGNMENT_REQUIRED` (AVAILABLE_PARSED=3, NOT_FOUND=0) | Session and holiday alignment must be verified before any causal use.; Historical archive depth and revision policy require bounded official probe evidence and session alignment.; India VIX archive availability was sampled with the collector parser; index-row presence, session/holiday calendar alignment and retrospective archive caveats must be verified before any causal use.; Bounded official India VIX probe outcomes: AVAILABLE_PARSED=3, NOT_FOUND=0, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0, TRANSPORT_ERROR=0; sparse samples are SPARSE_SAMPLES_NOT_CONTINUOUS_COVERAGE_PROOF. |
| `usd-inr-reference` | 0 | COLLECTED=0, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0 | COLLECTED=0, UNAVAILABLE=1, BLOCKED_UPSTREAM=0, MALFORMED=0 | `ARCHIVE_ROWS_AVAILABLE_LATEST_VINTAGE_ONLY_NO_ALFRED` (AVAILABLE_PARSED=2, NOT_FOUND=0) | Public FRED CSV receipt for session 2026-12-29 shows only that the observation date was missing; it does not establish when or whether that value was published afterward.; FRED CSV exports expose the latest revised series without ALFRED real-time vintage history; source_published_at is absent unless the CSV explicitly provides it.; Do not treat later-acquired revisions as historically known at an earlier cutoff.; Bounded official FRED probe parsed historical-window rows (2015-01-01..2015-01-16); latest vintage only, no ALFRED real-time vintages, source_published_at absent, and causal historical backtests remain DEFERRED_DATA_GAP/prospective-only.; Bounded official FRED probe recent window 2026-12-20..2026-12-31 at probe time returned AVAILABLE_PARSED with 4 parsed row(s) (available_at_probe_time=true); missing observation dates are recorded only as missing observation dates and never infer when or whether a later publication occurred. |
| `brent-crude` | 0 | COLLECTED=0, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0 | COLLECTED=0, UNAVAILABLE=1, BLOCKED_UPSTREAM=0, MALFORMED=0 | `ARCHIVE_ROWS_AVAILABLE_LATEST_VINTAGE_ONLY_NO_ALFRED` (AVAILABLE_PARSED=2, NOT_FOUND=0) | Public FRED CSV receipt for session 2026-12-29 shows only that the observation date was missing; it does not establish when or whether that value was published afterward.; FRED CSV exports expose the latest revised series without ALFRED real-time vintage history; source_published_at is absent unless the CSV explicitly provides it.; Spot benchmark identity is not a continuous futures roll series.; Bounded official FRED probe parsed historical-window rows (2015-01-01..2015-01-16); latest vintage only, no ALFRED real-time vintages, source_published_at absent, and causal historical backtests remain DEFERRED_DATA_GAP/prospective-only.; Bounded official FRED probe recent window 2026-12-20..2026-12-31 at probe time returned AVAILABLE_PARSED with 5 parsed row(s) (available_at_probe_time=true); missing observation dates are recorded only as missing observation dates and never infer when or whether a later publication occurred. |
| `nse-fii-dii-flows` | 0 | COLLECTED=0, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0 | COLLECTED=0, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=1 | `PROSPECTIVE_SNAPSHOT_ONLY_DEFERRED_DATA_GAP` | Untagged upstream rows preserve explicit UNKNOWN vintage; PROVISIONAL versus FINAL must not be guessed.; Snapshots are first-observed evidence; historical revision chains remain unavailable. |

## Archive depth probe

- Present: `true`
- Verification: `PROBE_RECEIPT_SCHEMA_VALIDATED_NO_RAW_BODIES`
- Input SHA-256: `9f96ba3f98bfc64b99c78c79f0ef5e4b0624295a991d38c792962d9163655de9`
- Probed at (IST): `2027-01-01T16:19:01.450267+05:30`
- Requests: `21` / max `24`
- Samples skipped due to request budget: `0`
- Caution: `SPARSE_SAMPLES_NOT_CONTINUOUS_COVERAGE_PROOF`

| Source | Sample | Outcome | HTTP status | Rows | Reason |
|---|---|---|---:|---:|---|
| `brent-crude` | `2015-01-01..2015-01-16` | `AVAILABLE_PARSED` | `200` | 11 | `PARSED` |
| `brent-crude` | `2026-12-20..2026-12-31` | `AVAILABLE_PARSED` | `200` | 5 | `PARSED` |
| `nse-india-vix` | `2015-07-01` | `AVAILABLE_PARSED` | `200` | 1 | `PARSED` |
| `nse-india-vix` | `2020-03-02` | `AVAILABLE_PARSED` | `200` | 1 | `PARSED` |
| `nse-india-vix` | `2026-12-29` | `AVAILABLE_PARSED` | `200` | 1 | `PARSED` |
| `nse-mto-delivery` | `2015-01-05` | `AVAILABLE_PARSED` | `200` | 1524 | `PARSED` |
| `nse-mto-delivery` | `2015-07-01` | `AVAILABLE_PARSED` | `200` | 1535 | `PARSED` |
| `nse-mto-delivery` | `2018-01-02` | `AVAILABLE_PARSED` | `200` | 1641 | `PARSED` |
| `nse-mto-delivery` | `2020-03-02` | `AVAILABLE_PARSED` | `200` | 1774 | `PARSED` |
| `nse-mto-delivery` | `2026-12-29` | `AVAILABLE_PARSED` | `200` | 3593 | `PARSED` |
| `nse-sec-bhavdata-full` | `2015-07-01` | `NOT_FOUND` | `404` | 0 | `HTTP_404` |
| `nse-sec-bhavdata-full` | `2018-01-02` | `NOT_FOUND` | `404` | 0 | `HTTP_404` |
| `nse-sec-bhavdata-full` | `2019-06-03` | `NOT_FOUND` | `404` | 0 | `HTTP_404` |
| `nse-sec-bhavdata-full` | `2019-09-02` | `NOT_FOUND` | `404` | 0 | `HTTP_404` |
| `nse-sec-bhavdata-full` | `2019-10-01` | `AVAILABLE_PARSED` | `200` | 1484 | `PARSED` |
| `nse-sec-bhavdata-full` | `2019-11-01` | `AVAILABLE_PARSED` | `200` | 1486 | `PARSED` |
| `nse-sec-bhavdata-full` | `2019-12-02` | `AVAILABLE_PARSED` | `200` | 1460 | `PARSED` |
| `nse-sec-bhavdata-full` | `2020-03-02` | `AVAILABLE_PARSED` | `200` | 1467 | `PARSED` |
| `nse-sec-bhavdata-full` | `2026-12-29` | `AVAILABLE_PARSED` | `200` | 2833 | `PARSED` |
| `usd-inr-reference` | `2015-01-01..2015-01-16` | `AVAILABLE_PARSED` | `200` | 11 | `PARSED` |
| `usd-inr-reference` | `2026-12-20..2026-12-31` | `AVAILABLE_PARSED` | `200` | 4 | `PARSED` |

Derived sampled depth (sparse samples; not continuous coverage proof):

- `brent-crude`: samples=2; AVAILABLE_PARSED=2, NOT_FOUND=0, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0, TRANSPORT_ERROR=0; earliest_available=`2015-01-01..2015-01-16`; latest_available=`2026-12-20..2026-12-31`; boundary=None; caution=`SPARSE_SAMPLES_NOT_CONTINUOUS_COVERAGE_PROOF`
- `nse-india-vix`: samples=3; AVAILABLE_PARSED=3, NOT_FOUND=0, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0, TRANSPORT_ERROR=0; earliest_available=`2015-07-01`; latest_available=`2026-12-29`; boundary=None; caution=`SPARSE_SAMPLES_NOT_CONTINUOUS_COVERAGE_PROOF`
- `nse-mto-delivery`: samples=5; AVAILABLE_PARSED=5, NOT_FOUND=0, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0, TRANSPORT_ERROR=0; earliest_available=`2015-01-05`; latest_available=`2026-12-29`; boundary=None; caution=`SPARSE_SAMPLES_NOT_CONTINUOUS_COVERAGE_PROOF`
- `nse-sec-bhavdata-full`: samples=9; AVAILABLE_PARSED=5, NOT_FOUND=4, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0, TRANSPORT_ERROR=0; earliest_available=`2019-10-01`; latest_available=`2026-12-29`; boundary={"first_available_sample": "2019-10-01", "kind": "between_last_404_sample_and_first_200_sample", "last_not_found_sample": "2019-09-02"}; caution=`SPARSE_SAMPLES_NOT_CONTINUOUS_COVERAGE_PROOF`
- `usd-inr-reference`: samples=2; AVAILABLE_PARSED=2, NOT_FOUND=0, UNAVAILABLE=0, BLOCKED_UPSTREAM=0, MALFORMED=0, TRANSPORT_ERROR=0; earliest_available=`2015-01-01..2015-01-16`; latest_available=`2026-12-20..2026-12-31`; boundary=None; caution=`SPARSE_SAMPLES_NOT_CONTINUOUS_COVERAGE_PROOF`

## Source terms notes

| Source | Terms URL | Note |
|---|---|---|
| `nse-sec-bhavdata-full` | https://www.nseindia.com/terms-of-use | Official free NSE sec_bhavdata_full dated archive CSV; public NSE website terms apply; no credentials, paid API, CAPTCHA/proxy/anti-bot bypass, or retry of blocked/rate-limited responses. |
| `nse-mto-delivery` | https://www.nseindia.com/terms-of-use | Official free NSE MTO dated archive DAT file; public NSE website terms apply; no credentials, paid API, CAPTCHA/proxy/anti-bot bypass, or retry of blocked/rate-limited responses. |
| `nse-announcements` | https://www.nseindia.com/terms-of-use | Official free NSE current corporate-announcements JSON endpoint; public NSE website terms apply; prospective snapshot only and no credentials, paid API or bypass. |
| `nse-board-meetings` | https://www.nseindia.com/terms-of-use | Official free NSE current corporate-board-meetings JSON endpoint; public NSE website terms apply; prospective snapshot only and no credentials, paid API or bypass. |
| `nse-india-vix` | https://www.nseindia.com/terms-of-use | Official free NSE ind_close_all dated archive CSV; public NSE website terms apply; no credentials, paid API, CAPTCHA/proxy/anti-bot bypass, or retry of blocked/rate-limited responses. |
| `usd-inr-reference` | https://fred.stlouisfed.org/docs/api/terms_of_use.html | Official free FRED graph CSV export for DEXINUS; FRED/St. Louis Fed terms apply; latest-vintage series only with no ALFRED real-time vintages and no credentials or paid API. |
| `brent-crude` | https://fred.stlouisfed.org/docs/api/terms_of_use.html | Official free FRED graph CSV export for DCOILBRENTEU; FRED/St. Louis Fed terms apply; latest-vintage series only with no ALFRED real-time vintages and no credentials or paid API. |
| `nse-fii-dii-flows` | https://www.nseindia.com/terms-of-use | Official free NSE current FII/FPI and DII flows JSON endpoint; public NSE website terms apply; prospective snapshot only and no credentials, paid API or bypass. |

## Delivery-01 gate detail

- Required: `95%` usable candidate-day coverage in each half and at least `100` matched evenings per half.
- Persisted delivery-pair collected sessions: `0`
- Persisted delivery-pair usable as of report time: `0`
- Persisted delivery-pair stored-decision-usable sessions: `0`
- Persisted delivery-pair timing-eligible at requested cutoff: `None`
- Usable candidate-day coverage: `None` (`OFFICIAL_SESSION_CALENDAR_AND_CANDIDATE_DAY_DENOMINATOR_NOT_PROVIDED`)
- Historical archive depth: `sec_bhavdata_full=PARTIAL_ARCHIVE_DEPTH_DEFERRED_DATA_GAP_PRE_BOUNDARY; nse-mto-delivery=ARCHIVE_AVAILABLE_SAMPLED_PROSPECTIVE_CUTOFF_CAVEATS`; historical backtest allowed: `false`
- Historical archive backtest block reason: `PARTIAL_ARCHIVE_DEPTH_AND_PROSPECTIVE_CUTOFF_CAVEATS`
- Published public-receipt delivery pair collected sessions: `['2026-12-29']`
- Published public-receipt delivery pair first-usable after session 15:30 IST: `['2026-12-29']`

## Published public receipts

- Present: `true`
- Verification: `PUBLIC_ISSUE_COMMENT_SUMMARY_NOT_HASH_VERIFIED`
- Input SHA-256: `2d32a8d48e4ca49d1196b71c2ecd2ffc4201619e09dcd0b164f96a0e488ffa75`
- `public-issue-652-comment-8206078771` session `2026-12-29` recorded `2026-12-30T06:56:47+05:30`: https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/652#issuecomment-8206078771
- Read-only verification `public-issue-636-comment-8210212798` session `2026-12-29` recorded `2026-12-30T10:15:09+05:30`: Post-#663 read-only dry-run reported nse-board-meetings COLLECTED 20 rows and nse-fii-dii-flows COLLECTED 2 rows with first_usable_at_ist populated; all six NSE free sources live-verified COLLECTED; two FRED macro series had missing 2026-12-29 observation dates with no evidence of publication afterward; no persisted artifacts, hash digests, or timing values were published. (https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/636#issuecomment-8210212798)

## Limitations

- No persisted hash-verified orthogonal capture session is present.
- Public issue-comment receipt summaries are not hash-verified raw artifacts and cannot satisfy a persisted coverage gate.
- FRED CSV exports are latest-revision series without ALFRED real-time vintage history; public 2026-12-29 macro receipts show only missing observation dates and do not establish when or whether those values were published afterward.
- Non-collected failure payload bytes are represented by receipt counts/digests/reasons only; raw failure bodies are not persisted by the collector, so their digests are never counted as verified raw blobs (ordinary missing failure blobs are recorded as explicit unverified digests, while a present blob is hash-verified and ARTIFACT_CONFLICT references fail closed unless their raw blob matches).
- Missing-day calendar gap analysis requires an official session calendar; no weekday-based gap is inferred.
- The manual collector CLI does not accept a decision-cutoff argument; stored captures can record receipt-level cutoff eligibility as unevaluated unless called programmatically with a cutoff. The report-requested cutoff is recorded explicitly and evaluated against the as-of vintage at that cutoff.
- Bounded official archive-depth probe present (probed_at_ist=2027-01-01T16:19:01.450267+05:30, input_sha256=9f96ba3f98bfc64b99c78c79f0ef5e4b0624295a991d38c792962d9163655de9, network_requests_made=21/max_requests=24, samples=21); sparse samples are SPARSE_SAMPLES_NOT_CONTINUOUS_COVERAGE_PROOF and do not prove continuous coverage between sampled dates or exact archive boundaries.
- Measured archive availability is distinct from causal point-in-time usability: sec_bhavdata_full full 2015-2026 historical backtest remains blocked when pre-boundary samples are NOT_FOUND; MTO archive depth has prospective cutoff/publication caveats and uses the t-1 late-feed rule; India VIX archive samples require session/calendar alignment; FRED rows are latest-vintage only without ALFRED real-time vintages and remain DEFERRED_DATA_GAP/prospective-only for causal historical backtests.
- usd-inr-reference recent FRED probe window 2026-12-20..2026-12-31 at probe time: outcome=AVAILABLE_PARSED, row_count=4, available_at_probe_time=true; missing observation dates are recorded only as missing observation dates and never infer when or whether publication occurred.
- brent-crude recent FRED probe window 2026-12-20..2026-12-31 at probe time: outcome=AVAILABLE_PARSED, row_count=5, available_at_probe_time=true; missing observation dates are recorded only as missing observation dates and never infer when or whether publication occurred.
