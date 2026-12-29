# Issue #571 — Event, news and market-condition feasibility inventory and price-side diagnostic

Date: 2026-12-29
Status: **feasibility inventory complete; available price-side families rejected; external event/macro/news families deferred** — read-only research report, no strategy/default/broker/position change, `#571` remains open for owner disposition (PR uses `Refs #571`, not `Closes`).

## Context and scope

This note answers the bounded, locally achievable part of future research issue #571: **can information available before a proposed swing entry identify downside risk beyond the existing Nifty 500 Rotation-4 Selective Sizing research baseline?** It combines a strictly read-only local source feasibility inventory, a causal price-side and sector-contagion diagnostic on the exact corrected Nifty 500 Rotation-4 panel, and a disposition table for every #571 signal family.

No live, paper, broker, order, GTT, schedule, default, strategy or position-sizing change was made; no private account or broker data was read; no paid API, subscription, network backfill of missing history or hindsight reconstruction was used. The original policy result remains unchanged. The report is exploratory history, not a forward-validated rule.

## Frozen protocol (baseline revision `ae0c29bfc8e6329bf6caaeddb0acf40a12cc41c3`)

The protocol below was frozen before the scored diagnostic run; the reported artifact binds revision `ae0c29bfc8e6329bf6caaeddb0acf40a12cc41c3` (clean `main`, merged PR #634).

- **Reference panel and universe:** corrected Nifty 500 Rotation-4 Selective Sizing (`BASELINE_R4`), `2015-01-01..2026-12-14`, `2,961` sessions, ₹`10,00,000` starting capital. Exact `BASELINE_R4` numeric and NAV/fills SHA-256 parity is required at both `25` and `50 bps` round-trip costs before scoring. The diagnostic cohort is the exact `25 bps` `BASELINE_R4` decision shortlist opportunity set from `replay.selection_events` (same cohort convention as #567 / NOVOL25 diagnostics): `29,588` top-10 shortlist rows (`10`-name shortlist per decision evening; `22` rows fewer than `2,961×10` because of shortlist size detail disclosed in JSON). V5 (`#560`) is excluded.
- **Decision clocks (kept strictly separate):**
  - **Previous-close ranking/research cutoff:** all features, own-stock returns and sector peer statistics use only completed prior-close bars through official session close `T` at `15:30 IST` (context calendar `close_at = 10:00 UTC`). No decision signal uses `T+1` opening or later prices.
  - **Pre-open research clock:** information considered before the proposed entry must be timestamped before `T+1` market open `09:15 IST` (context calendar `open_at = 03:45 UTC`). No retained timestamped pre-open feed was used in this diagnostic; no pre-open rule is claimed.
  - **15/30-minute opening confirmation clock:** a signal evaluated at `09:30/09:45 IST` would require reliable timestamped intraday bars, a subsequent feasible execution price, spread, slippage, participation limits and missed-fill handling. No reliable timestamped intraday data or execution-cost evidence is retained; this clock is **DEFERRED** and never applied to the opening price.
- **Forward horizons and cost model:** `H = 5, 10, 20` sessions; `20` sessions is the primary decision horizon and `5/10` are secondary horizons. Next-open `T+1` to close of `T+H` (entry session counted as session `1`), using `allocation._adjusted_forward_return_pct` with intervening share-action multipliers and identity transfers. Raw return plus `net25` (`raw − 0.25%`) and `net50` (`raw − 0.50%`) round-trip cost sensitivity. Win rates use equal-evening averages of per-evening fractions `raw > 0`, `net25 > 0.25%`, `net50 > 0.50%`; `p05` is the linear-interpolated 5th percentile of observation returns (net p05 shifts by the cost); adverse excursion is entry-open `→` minimum action/transfer-adjusted daily low over `T+1..T+H`, reported as equal-evening mean and observation mean.
- **Family A — recent own-stock momentum deterioration:** flags `ret5 < 0`, `ret10 < 0`, `ret20 < 0`, and `all_3_neg` (`ret5<0 & ret10<0 & ret20<0`), vs non-flagged same-date shortlist peers; returns are adjusted feature-panel close `T` / close `T−H` − 1 through completed session `T`; flag availability and missing counts are reported per flag.
- **Family B — sector participation and contagion:** static October-2026 industry labels (`context.sectors`) explicitly caveated as retrospective, not point-in-time sector evidence. For each decision day, eligible labelled cohort members with valid 20-session adjusted feature-panel returns are grouped by label; peers exclude the focal symbol; at least `3` valid sector peers are required. `sector_weak` = `peer_median_ret20 < 0` AND `peer_pct_neg20 >= 60%`; same-date paired spread vs non-sector-weak shortlist peers, with exclusions reported. Broad-market control is prior-close `context.features[1][4]` `pct50 < 42.0` (`NIFTY500_breadth_below_42%`, B42 threshold) compared across days with equal-evening means, day-level bootstrap and `200` seeded frequency-matched random warning-date permutations. Incremental tests run `sector_weak` paired spreads within `own_weak` false/true strata and within breadth `<42`/`>=42` strata.
- **Family C — corporate-action ex-date proximity (pre-registered condition):** run only if `corporate-actions/source=nse/year=2015..2026` supplies clean dated machine-readable ex-dates/subjects with no look-ahead leakage and point-in-time publication/first-observed timing. Explicitly separate ex-date effects from unretained announcement timestamps and earnings results; if timestamp/coverage is unsuitable, mark `DEFERRED_DATA_GAP` rather than fabricating.
- **Comparison and uncertainty controls:** equal-evening means, matched-evening paired spreads, `500`-draw paired/evening bootstrap 95% intervals, `200`-draw frequency-matched random controls for the date-level breadth comparison, `2015–2020` vs `2021–2026*` halves and ex-2021 period splits (decision and exit in period; ex-2021 excludes any span overlapping 2021), `p05` tail and adverse excursion, avoided losses vs missed winners for flagged observations, and prefix-only causal recomputation checks.
- **Practical-tie rule and rejection bars:** `1.00 pp` practical-tie threshold. A family survives only if the full-period 20-session warned/flagged − unflagged matching difference is `<= −1.00 pp` **and** both halves are negative **and** ex-2021 is negative **and** the matched/bootstrap/control comparison supports it (`95% CI` upper bound negative; for date-level breadth, random-control lower-tail `p <= 0.05`) **and** tail risk improves by at least `1.00 pp` (`p05_net25` or adverse-excursion gap). Sector weakness additionally must retain `<= −1.00 pp` incremental spread within `own_weak=False` and within `breadth>=42` strata. No pause portfolio simulation is run unless a family passes all checks. `1.00 pp` applies to unrounded percentage-point differences; material risk reduction is evaluated separately.

## Source feasibility inventory (read-only local data root)

### Retained local evidence found

- **NSE corporate actions (`corporate-actions/source=nse/year=2013..2026`)** — `77` JSON snapshot files: `2` files/year for 2013–2022, `4` for 2023–2024, `8` for 2025 and `41` for 2026 (`164,348` raw rows; `30,344` unique full-field rows after deduplication, `28,914` unique `EQ` rows; `26,499` unique rows and `25,093` unique `EQ` rows in the `2015-01-01..2026-12-14` window). Every file is a top-level JSON list; schema fields are `bcEndDate`, `bcStartDate`, `caBroadcastDate`, `comp`, `exDate`, `faceVal`, `ind`, `isin`, `ndEndDate`, `ndStartDate`, `recDate`, `series`, `subject`, `symbol`; all `77` content SHA-256 values equal their filename hashes. Unique `exDate` range is `2013-01-03..2026-12-31`; `17` unique rows have ex-dates after the `2026-12-14` cut-off. `subject` examples include `Dividend - Rs 2 Per Share`, `Annual General Meeting`, `Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share`, `Bonus 1:1`, `Rights ...`, `Buy Back`, `Interest Payment`; in the 2015–2026 window `25,093` EQ rows split by subject into dividends `15,437`, meetings `7,956`, bonus `445`, splits `419`, buybacks `343`, rights `289`, other `204`; **no** `result`, `earning` or `board meeting` subjects (`0` matches). **Critical gap:** `caBroadcastDate` is blank/null on **all `30,344` unique rows** (`0` non-null); `ind` and `ndStartDate/ndEndDate` are blank on all rows; `bcStart/EndDate` present on `17,484`, `recDate` on `12,860`; there is no publication/first-observed timestamp or retrieval metadata inside the archive. The 2026 files include many overlapping snapshots and ex-dates beyond the cut-off; the archive is a current/snapshot calendar, not a point-in-time publication ledger. Canonical unique-row SHA-256 `fc0e513e94cd4408b414cef529459ea7c85808fdee4216a79c5fb347d4add586`.
- **Corporate-action snapshot store (`corporate_action_snapshots/`)** — `22` snapshot files across `12` unique ISINs, `19` events (`17 DIVIDEND`, `2 BONUS`); fields `events[announced_at, cash_amount_inr, effective_date, event_digest_sha256, kind, ratio_denominator, ratio_numerator, record_date]`, `isin`, `retrieved_at`, `schema_version`, `source` (`upstox-fundamentals-v2`), `source_release` (`corporate-actions-v1`). `retrieved_at` `2026-08-26T09:29:52Z..2026-12-17T11:08:52Z`; `announced_at` `2025-10-28T18:30:00Z..2026-10-28T18:30:00Z`; `effective_date` `2025-11-21..2026-11-06`. This has publication timestamps but only a tiny recent sample; it cannot support a 2015–2026 event study.
- **NSE exchange announcements / disclosures (limited retained windows):** two timestamped CSV snapshots — `667` rows / `458` symbols with `BROADCAST DATE/TIME` `26-Aug-2026 00:02:57..27-Aug-2026 09:42:38`, and `984` rows / `577` symbols with broadcast `04-Sep-2026 00:14:33..05-Sep-2026 16:37:18`; columns `SYMBOL`, `COMPANY NAME`, `SUBJECT`, `DETAILS`, `BROADCAST DATE/TIME`, `RECEIPT`, `DISSEMINATION`, `DIFFERENCE`, `ATTACHMENT` (timestamps to the second plus attachment URLs; source SHA-256 values `256dc6cb…` and `264e233a…`). Plus `10` NSE daily press-release ZIP packages for trading dates `2026-12-07..2026-12-18` (each `14` files: announcement text `an`, board-meeting text `bm`, price/bhavcopy/other files); `an` files contain `12,744` announcement lines (excluding headers) and `bm` files contain `84` board-meeting lines, dated only by package date with **no per-line publication timestamps or attachment links**. No full 2015–2026 announcement archive or historical news feed exists locally.
- **Exchange trading calendar snapshots (`calendar-schedules/sha256` and `current-stock-research-v1/calendars`):** `22,286` calendar snapshot JSON files with session `open_at`/`close_at` (e.g. `03:45 UTC = 09:15 IST`, `10:00 UTC = 15:30 IST`), holidays and special timings; one `2026` research calendar has `22` trading/settlement-holiday/special-timing entries (`16 TRADING_HOLIDAY`, `4 SETTLEMENT_HOLIDAY`, `2 SPECIAL_TIMING`). These are exchange-session calendars only — **not** RBI, macro-data or earnings calendars.
- **Price/universe inputs:** corrected Nifty 500 equity panel (`2,961` sessions, `2015-01-01..2026-12-14`) and retained raw/adjusted equity data (`2,225` adjusted parquet requests, `7,692` raw Bhavcopy archive/metadata files, `22,869` stock-observation files) — equity OHLCV/membership only; no index/macro/FX/commodity/news series.

### Feasibility matrix

| Source / family | Access rights & allowed use | Local availability & history depth | Latency / timestamp & revision-vintage risk | Expected cost | Status |
|---|---|---|---|---|---|
| Corporate-action ex-date/subject archive (`corporate-actions/source=nse`, 2013–2026) | Official NSE-derived public corporate-action data retained locally; read-only research use | **Available:** `77` files, `30,344` unique rows (`28,914 EQ`), `2013-01-03..2026-12-31`, `26,499` unique rows in 2015–2026 window | Ex-date calendar is machine-readable; `caBroadcastDate` blank on 100% of rows, no retrieval metadata, overlapping snapshots and future dates beyond cutoff; **no publication timestamp** | Zero incremental (local) | `AVAILABLE_LOCAL` for ex-dates; `DEFERRED_DATA_GAP` for publication/announcement timing |
| Corporate-action publication / announcement timing | Would require point-in-time publication or first-observed timestamps with revision/cancellation lineage | Not present in NSE CA archive; Upstox snapshots `22` files / `12` ISINs / `19` events (`2025-10`–`2026-12` only) include `announced_at` but microscopic scope | No historical first-observed ledger; later-acquired snapshots cannot be treated as historically known | Zero local; expanding via vendor/API would be paid/approval | `DEFERRED_DATA_GAP` |
| Scheduled earnings / results dates and board meetings | Official exchange filings/board-meeting notices; public disclosure use | Only `84` board-meeting lines in the 10 daily Dec 2026 packages; **no** structured 2015–2026 earnings/results calendar; corporate-action archive has `0` result/earning subjects | Daily text packages have no per-event timestamps; no historical vintage; announcement content is not a result-date panel | Zero local; prospective public capture candidate only with approval | `DEFERRED_DATA_GAP` |
| Exchange announcements / disclosures | Official NSE public disclosures; timestamped history needed at decision cutoff | `1,651` timestamped rows across two short windows (Aug 26–27 and Sep 4–5, 2026) plus `12,744` announcement lines in 10 Dec 7–18, 2026 text packages; **no** 2015–2026 archive | Timestamped subset has broadcast/receipt/dissemination times and attachment URLs; 10-day packages lack per-line times and links; no complete vintage/amendment history | Zero local; prospective official public capture candidate (approval and collector effort) | `DEFERRED_DATA_GAP` for historical study; `AVAILABLE_LOCAL` only for sparse windows |
| News / sentiment archive | Licensed news, syndicated feeds or approved public news collector; sentiment model/prompt/label provenance required | **None** locally (no news articles, deduplicated syndication, entity mapping, model version or labeled sample) | Historical news APIs/archives are typically licensed/paywalled; preventing later news/reported claims entering earlier judgments requires dated capture + versioning; free scraped feeds raise terms/provenance risk | Paid/licensed or explicit owner approval; no spend authorized | `DEFERRED_DATA_GAP` / `PAID_OR_APPROVAL_REQUIRED` |
| India VIX | Official NSE index history / public data (current and historical) | **None** retained locally; equity panel excludes index series | Need point-in-time daily close/timestamp; historical backfill is forbidden here; revision/vintage less risky for exchange index closes but source/calendar mapping still required | Prospective official free candidate; no spend | `DEFERRED_DATA_GAP` (prospective `PROSPECTIVE_FREE_CANDIDATE` with approval) |
| GIFT Nifty | NSE IX/public pre-open index quotes; pre-open clock critical | **None** locally | Pre-open/GIFT session timestamps and India holiday calendar alignment; opening-print vs signal timing; no local history | Prospective free/public candidate with approval; no spend | `DEFERRED_DATA_GAP` |
| US / Asia equity indices (completed sessions) | Public index data or licensed vendor; cross-market calendar/time-zone alignment | **None** locally; no US/Asia index series | Need latest completed session known before India open; holidays/DST/close-time mapping; vendor terms and revision risk | Public free candidate with approval; licensed feed paid | `DEFERRED_DATA_GAP` |
| Crude oil | Public futures/spot benchmarks or licensed commodity data | **None** locally | Continuous-contract roll methodology, timestamp/time-zone mapping, benchmark choice and revision risk; licensing often required | Public reference candidate with approval; licensed paid | `DEFERRED_DATA_GAP` / `PAID_OR_APPROVAL_REQUIRED` |
| USD/INR | RBI reference rate/public FX or licensed market data | **None** locally | RBI reference time (13:00 IST) vs market closes; public holiday calendar; licensed intraday/spread data if needed | RBI/public reference free candidate with approval; licensed paid | `DEFERRED_DATA_GAP` / `PAID_OR_APPROVAL_REQUIRED` |
| RBI / macro calendars (policy, CPI, IIP, GDP etc.) | Official RBI/MOSPI/NSE public calendars; release timestamps | **None** locally (only exchange trading-holiday calendars; no macro/RBI events) | Release schedule vs actual publication time/vintage; revisions to macro data; event-time mapping to session cutoff | Official public free candidate with approval | `DEFERRED_DATA_GAP` |
| FII/FPI & DII flows | Official NSE daily provisional cash-market flow publications; latest vintage at cutoff | **None** locally | Provisional vs revised/final vintages; publication latency after close; need as-of timestamp and vintage flag | Official public free candidate with approval | `DEFERRED_DATA_GAP` |
| 15/30-minute opening confirmation / intraday execution | Timestamped intraday bars/quotes, spreads and execution data; licensed/approved provider | **None** locally; daily equity bars only | Must use subsequent feasible execution price, spread, slippage, participation/missed fills; never apply a delayed signal to opening price; opening auction/time-stamp integrity critical | Paid intraday feed or approved prospective collector; explicit separate scope | `DEFERRED_DATA_GAP` / `PAID_OR_APPROVAL_REQUIRED` |

**Inventory conclusion:** only the price-side families (`Family A` own-stock deterioration and `Family B` static-label sector/breadth diagnostic) can be tested causally on retained local data; the corporate-action ex-date calendar exists locally but lacks publication timing for a causal `Family C` test. Publication-timed corporate events, scheduled earnings, news/sentiment, VIX/GIFT/US-Asia/crude/USD-INR/RBI-macro/FII-DII and 15/30-minute confirmation have **no retained historical local coverage adequate for a 2015–2026 test** and are deferred as `DEFERRED_DATA_GAP`, with free prospective public-capture candidates noted where applicable and paid/licensed sources requiring separate approval. A retained ledger note records a public NSE MCP server with a ~5-year historical cache (2021–2026, not full 2015–2026) and index/corporate-action tools; it was not probed or adopted as a new provider here and would require separate scoped approval.

## Read-only price-side and contagion diagnostic

### Parity, cohort, missingness and causality

- **Baseline parity:** exact `BASELINE_R4` parity passed at both costs on clean repo revision `ae0c29bfc8e6329bf6caaeddb0acf40a12cc41c3` (`context_sha256: 70522dcaf25aea93d9b230417a3ecaf5aad59f100aad188c2d8a92e2889cc57e`; `data_sha256: 23c9b89862a36d0675daec2a194874b65a1f38ad975327341d8089ce835f1e1f`). All numeric checks and all four NAV/fills hashes passed: 25 bps CAGR `14.832627092805438%`, max drawdown `26.185272605089327%`, win `46.69144981412639%`, NAV `cc12a6a1…`, fills `95ca2c92…`; 50 bps CAGR `12.428267465614407%`, max drawdown `28.796714372994202%`, win `44.70938897168406%`, NAV `5e81465e…`, fills `24f7174c…`.
- **Cohort:** `2,961` decision events / `29,588` canonical 25 bps top-10 shortlist opportunity rows (shortlist size counts: size `10` on `2,952` evenings, `9` on `2`, `8` on `3`, `7` on `3`, `5` on `1`; `0` duplicate day-symbol rows; `415` distinct symbols). The 50 bps own replay also has `29,588` rows with `29,484` in common, `104` only at 25 bps and `104` only at 50 bps.
- **Signal availability:** all `29,588` rows have valid own-stock 5/10/20-session returns (`ok=29,588`, `0` missing/uncertain). Sector peer status: `ok=25,554` (valid static label and `>=3` valid sector peers), `no_valid_industry_label=3,818`, `insufficient_sector_peers=216`; `19` distinct valid labels used in the shortlist; peer count min `3`, median `17`, max `97`; breadth available on all `29,588` rows (`0` missing).
- **Outcome status/missingness:** 5 sessions — observed `29,464` plus `10` observed with adverse-excursion low missing, missing outcome `64`, end-of-sample censored `50`; 10 sessions — observed `29,340` plus `24` AE-missing, missing outcome `124`, censored `100`; 20 sessions — observed `29,116` plus `46` AE-missing, missing outcome `226`, censored `200`. Missing outcome means no usable action/transfer-adjusted open/close path; censored is the final end-of-sample horizon. Matched-evening tables exclude observations outside common flagged/unflagged evenings; unmatched counts are in the artifact.
- **Prefix-only causal checks:** `13` sampled decision days, `130` shortlist rows; recomputing own-stock returns and sector peer stats from each series truncated at decision session `T` gave `0` return mismatches, `0` sector mismatches, `total_mismatches=0`, `zero_future_state_leakage=true`. Breadth uses the retained prior-close `context.features[1][4]` field; no future outcome enters any flag. Prefix-causal statements bind only price/sector signals; external families remain deferred.
- **Artifact:** offline JSON `event_conditions_diag_v1.json` (`614,423` bytes; SHA-256 `f62624e55679530c1ebc9fff627789128572c726c8e102f02ab3869700d02088`; generated `2026-12-29T03:32:58Z`), script `event_conditions_diag_v1.py` (SHA-256 `3372d5e09c33c4a7f1ad19379a77270ea1489cd308ac9efd1565c69f984c1006`), source inventory `issue571_source_inventory_v1.json` (SHA-256 `aaaaffa2344ced4626ddc570a29a4654d8947861cac132aeb819f368a2f13be6`).

### Family A — recent own-stock 5/10/20-session deterioration

All flags use matched-evening common dates; spread is flagged-minus-unflagged (same-date peers) and is identical at raw/net25/net50 because cost is a common shift.

| Flag | H | Matched evenings | Flagged obs | Unflagged obs | Flagged mean raw / net25 / net50 (%) | Unflagged mean raw / net25 / net50 (%) | Spread pp [bootstrap 95% CI] | Flagged win raw / net25 / net50 vs unflagged (%) |
|---|---:|---:|---:|---:|---|---|---|---|
| `ret5 < 0` | 5 | 2741 | 12619 | 14713 | 0.369175 / 0.119175 / -0.130825 | 0.175737 / -0.074263 / -0.324263 | +0.193438 [0.032975, 0.352059] | 50.7937 / 48.9209 / 46.6068 vs 49.0591 / 47.0617 / 45.2052 |
| `ret5 < 0` | 10 | 2736 | 12587 | 14639 | 0.692972 / 0.442972 / 0.192972 | 0.622482 / 0.372482 / 0.122482 | +0.070490 [-0.158431, 0.278296] | 51.0257 / 49.6550 / 48.3792 vs 50.5841 / 49.3344 / 47.9621 |
| `ret5 < 0` | 20 | 2725 | 12512 | 14510 | 1.359176 / 1.109176 / 0.859176 | 1.767501 / 1.517501 / 1.267501 | -0.408325 [-0.696636, -0.088776] | 52.0806 / 51.1530 / 50.1007 vs 53.1999 / 52.2241 / 51.2362 |
| `ret10 < 0` | 5 | 2768 | 12434 | 15174 | 0.201290 / -0.048710 / -0.298710 | 0.205741 / -0.044259 / -0.294259 | -0.004451 [-0.180244, 0.144395] | 49.2053 / 47.4111 / 45.0328 vs 49.8086 / 47.7329 / 45.8388 |
| `ret10 < 0` | 10 | 2763 | 12414 | 15089 | 0.528454 / 0.278454 / 0.028454 | 0.690732 / 0.440732 / 0.190732 | -0.162278 [-0.391857, 0.055540] | 50.3709 / 48.9600 / 47.5002 vs 51.0494 / 49.6960 / 48.4217 |
| `ret10 < 0` | 20 | 2748 | 12332 | 14932 | 1.107680 / 0.857680 / 0.607680 | 1.693141 / 1.443141 / 1.193141 | -0.585460 [-0.889258, -0.296895] | 51.8497 / 50.8066 / 49.5045 vs 53.1043 / 52.2598 / 51.3521 |
| `ret20 < 0` | 5 | 2756 | 11611 | 15879 | 0.147013 / -0.102987 / -0.352987 | 0.179955 / -0.070045 / -0.320045 | -0.032942 [-0.183500, 0.119779] | 49.7952 / 47.6900 / 45.2985 vs 49.3722 / 47.3506 / 45.5649 |
| `ret20 < 0` | 10 | 2752 | 11598 | 15794 | 0.506490 / 0.256490 / 0.006490 | 0.720931 / 0.470931 / 0.220931 | -0.214441 [-0.427073, 0.012931] | 51.0408 / 49.8521 / 48.3164 vs 51.1150 / 49.7335 / 48.4062 |
| `ret20 < 0` | 20 | 2742 | 11564 | 15637 | 1.486720 / 1.236720 / 0.986720 | 1.686020 / 1.436020 / 1.186020 | -0.199300 [-0.510255, 0.138034] | 53.6523 / 52.5737 / 51.3611 vs 52.4966 / 51.6815 / 50.7272 |
| `all 3 < 0` | 5 | 2258 | 6339 | 16172 | 0.286841 / 0.036841 / -0.213159 | 0.329922 / 0.079922 / -0.170078 | -0.043081 [-0.210189, 0.143467] | 51.1765 / 49.2307 / 46.7422 vs 50.6824 / 48.7580 / 46.8722 |
| `all 3 < 0` | 10 | 2254 | 6333 | 16098 | 0.538612 / 0.288612 / 0.038612 | 0.779028 / 0.529028 / 0.279028 | -0.240416 [-0.475724, 0.007426] | 51.3492 / 50.1002 / 48.7863 vs 51.7263 / 50.3322 / 48.9738 |
| `all 3 < 0` | 20 | 2245 | 6318 | 15968 | 1.325727 / 1.075727 / 0.825727 | 1.819681 / 1.569681 / 1.319681 | -0.493954 [-0.856915, -0.097360] | 52.9449 / 51.8379 / 50.7086 vs 53.5677 / 52.7158 / 51.6718 |

20-session `p05` tail and mean adverse excursion (entry open → minimum adjusted low): positive p05/AE gap means flagged names have a *worse* tail (unflagged minus flagged); all gaps are negative here.

| Flag | Flagged p05 raw / net25 / net50 (%) | Unflagged p05 raw / net25 / net50 (%) | p05 gap (unflagged−flagged net25 pp) | Flagged / unflagged mean AE (%) | AE gap pp |
|---|---|---|---:|---|---:|
| `ret5 < 0` | -16.887097 / -17.137097 / -17.387097 | -17.033946 / -17.283946 / -17.533946 | -0.146849 | -8.937844 / -9.172242 | -0.234398 |
| `ret10 < 0` | -16.968283 / -17.218283 / -17.468283 | -17.059856 / -17.309856 / -17.559856 | -0.091573 | -8.982538 / -9.253638 | -0.271100 |
| `ret20 < 0` | -16.330798 / -16.580798 / -16.830798 | -17.305563 / -17.555563 / -17.805563 | -0.974765 | -8.755728 / -9.302939 | -0.547211 |
| `all 3 < 0` | -16.539219 / -16.789219 / -17.039219 | -17.252838 / -17.502838 / -17.752838 | -0.713619 | -8.826833 / -9.196919 | -0.370086 |

20-session period spreads (pp; 5/10-session period splits are in the JSON):

| Flag | 2015–2020 | 2021–2026* | ex-2021 | Full | Full bootstrap p |
|---|---:|---:|---:|---:|---:|
| `ret5 < 0` | +0.185424 | -0.858177 | -0.113037 | -0.408325 | 0.009980 |
| `ret10 < 0` | -0.288508 | -0.723487 | -0.160496 | -0.585460 | 0.001996 |
| `ret20 < 0` | -0.193222 | -0.092077 | +0.100634 | -0.199300 | 0.147705 |
| `all 3 < 0` | -0.163331 | -0.705272 | -0.204123 | -0.493954 | 0.007984 |

Avoided losses vs missed winners for 20-session flagged observations (all period-eligible flagged observations, not only matched; sums are percentage-point sums across observations; raw/net50 counts in JSON; net25 shown because it is the primary cost arm):

| Flag | Net25 missed winners count / sum / avg | Net25 avoided losses count / sum / avg | Raw missed/avoided counts | Net50 missed/avoided counts |
|---|---:|---:|---:|---:|
| `ret5 < 0` | 7122 / +72637.545680 / +10.199038 | 6391 / -54344.218969 / -8.503242 | 7242 / 6268 | 6973 / 6540 |
| `ret10 < 0` | 6795 / +68548.667550 / +10.088104 | 6126 / -51516.931448 / -8.409555 | 6927 / 5987 | 6640 / 6281 |
| `ret20 < 0` | 6323 / +62703.487734 / +9.916731 | 5557 / -45594.078595 / -8.204801 | 6444 / 5431 | 6181 / 5699 |
| `all 3 < 0` | 3453 / +34810.804697 / +10.081322 | 2949 / -24774.741091 / -8.401065 | 3520 / 2880 | 3379 / 3023 |

**Family A verdicts:** all four flags are **REJECTED_NO_PREDICTIVE_EDGE**. None reaches the `-1.00 pp` full 20-session practical-tie threshold (best is `ret10<0` at `-0.585460 pp`; `ret5<0` has positive 2015–2020 `+0.185424 pp`, `ret20<0` has positive ex-2021 `+0.100634 pp`), no tail gap reaches the required `+1.00 pp` direction (all p05/AE gaps are slightly negative), and flagged observations contain thousands of missed winners. Even the flags with negative halves/ex-2021 (`ret10<0`, `all_3_neg`) are far below the practical-tie bar and do not improve tail risk.

### Family B — sector participation/contagion and broad-market breadth

Static-label coverage and exclusions: `25,554 / 29,588` shortlist rows (`86.37%`) have a valid static industry label and `>=3` valid sector peers (peers excluding focal); `3,818` have no valid label and `216` have fewer than `3` valid peers (`peer_count min=3`, median `17`, max `97`; `19` labels used in the shortlist; in the `1,133`-symbol universe `497` symbols have a valid static label and `636` do not).

Sector-weak (`peer_median_ret20 < 0` AND `peer_pct_neg20 >= 60%`) full-period matched results:

| H | Matched evenings | Flagged / unflagged obs | Flagged mean raw / net25 / net50 (%) | Unflagged mean raw / net25 / net50 (%) | Spread pp [bootstrap 95% CI] | Flagged win raw / net25 / net50 vs unflagged (%) |
|---:|---:|---:|---|---|---|---|
| 5 | 1827 | 6609 / 9130 | -0.155561 / -0.405561 / -0.655561 | 0.285903 / 0.035903 / -0.214097 | -0.441464 [-0.631958, -0.229994] | 47.3360 / 45.6890 / 43.6512 vs 50.1704 / 47.9643 / 46.1076 |
| 10 | 1825 | 6605 / 9095 | -0.152464 / -0.402464 / -0.652464 | 0.718110 / 0.468110 / 0.218110 | -0.870574 [-1.153905, -0.553815] | 46.7766 / 45.5541 / 44.2460 vs 52.4632 / 50.9764 / 49.6045 |
| 20 | 1823 | 6585 / 9049 | 0.313007 / 0.063007 / -0.186993 | 1.427341 / 1.177341 / 0.927341 | -1.114335 [-1.582285, -0.658677] | 48.5915 / 47.6268 / 46.3290 vs 53.5536 / 52.5886 / 51.5752 |

20-session period spreads (pp; all horizons in JSON):

| H | 2015–2020 | 2021–2026* | ex-2021 | Full | Full bootstrap p |
|---:|---:|---:|---:|---:|---:|
| 5 | -0.148815 | -0.734267 | -0.371216 | -0.441464 | 0.001996 |
| 10 | -0.404128 | -1.345284 | -0.705204 | -0.870574 | 0.001996 |
| 20 | +0.483486 | -2.670519 | -0.657779 | -1.114335 | 0.001996 |

20-session sector-weak tail and composition: flagged p05 raw / net25 / net50 `-18.034310 / -18.284310 / -18.534310` vs unflagged `-16.676524 / -16.926524 / -17.176524`; p05 gap (unflagged−flagged net25) `+1.357786 pp`; flagged/unflagged mean AE `-9.575233 / -9.052510` (AE gap `+0.522723 pp`). Flagged net25 missed winners `4,406` (+`45,261.835649` sum, avg `+10.272773`) vs avoided losses `4,112` (`-35,835.691538` sum, avg `-8.714906`); raw missed/avoided `4,485/4,029`; net50 `4,310/4,208`.

Sector-weak incremental strata (20-session matched spreads; full and halves):

| Stratum | Matched evenings | Full spread pp [95% CI] | 2015–2020 | 2021–2026* | ex-2021 |
|---|---:|---|---:|---:|---:|
| `own_weak=False` | 1592 | -1.163345 [-1.735836, -0.651115] | +0.683756 | -3.020620 | -0.679823 |
| `own_weak=True` | 602 | -0.946682 [-1.908889, 0.005299] | +0.166103 | -1.664216 | -0.780246 |
| `breadth_at_or_above_42` | 1124 | -1.552933 [-2.216786, -0.986551] | +0.115462 | -3.013360 | -0.950366 |
| `breadth_below_42` | 699 | -0.409064 [-1.045763, 0.169015] | +0.989888 | -2.028221 | -0.228002 |

Broad-market breadth control (`breadth<42%` days vs `>=42%` days; no same-date match; equal-evening over all shortlist opportunities):

| H | Below42 / above42 dates | Below42 mean raw / net25 / net50 (%) | Above42 mean raw / net25 / net50 (%) | Difference pp [day-bootstrap 95% CI] | Frequency-matched random-date lower-tail p | Below42 / above42 win net25 (%) |
|---:|---:|---|---|---|---:|---|
| 5 | 961 / 1995 | 0.225715 / -0.024285 / -0.274285 | 0.289164 / 0.039164 / -0.210836 | -0.063449 [-0.352539, 0.226586] | 0.378109 | 49.4837 / 47.4819 |
| 10 | 961 / 1990 | 0.757114 / 0.507114 / 0.257114 | 0.767392 / 0.517392 / 0.267392 | -0.010278 [-0.489590, 0.455595] | 0.482587 | 52.2479 / 49.0024 |
| 20 | 961 / 1980 | 1.887770 / 1.637770 / 1.387770 | 1.604654 / 1.354654 / 1.104654 | +0.283116 [-0.318791, 0.827767] | 0.751244 | 54.7699 / 50.9428 |

20-session breadth period differences: full `+0.283116 pp` (CI `[-0.318791, 0.827767]`, random p `0.751244`), 2015–2020 `+0.447317`, 2021–2026* `+0.321506`, ex-2021 `+0.445762`; below42 p05 net25 `-17.101768` vs above42 `-17.198721` (tail gap `-0.096953 pp`), AE gap `+0.061958 pp`; below42 missed/avoided net25 `5,235 / 4,337` (`+51,800.742346 / -36,443.473283` sums).

**Family B verdicts:** `sector_weak` is **REJECTED_NO_PREDICTIVE_EDGE** despite a `-1.114335 pp` full 20-session spread (`-1.582285..-0.658677` CI), ex-2021 `-0.657779 pp`, p05 gap `+1.357786 pp`, and full-period incremental spreads (`own_weak=False` `-1.163345 pp`; `breadth>=42` `-1.552933 pp`): it fails the pre-registered **both-halves negative** gate because 2015–2020 is **+0.483486 pp** while 2021–2026* is `-2.670519 pp` (and the strata show the same half reversal, e.g. `own_weak=False` `+0.683756` in 2015–2020 vs `-3.020620` in 2021–2026*). With static October-2026 labels and no point-in-time sector classification, this is not a robust unconditional warning. `breadth_below_42` is also **REJECTED_NO_PREDICTIVE_EDGE** (no downside warning at any horizon; 20-session difference is positive `+0.283116 pp`, random p `0.751244`, all halves positive, tail/AE not improved).

### Family C — corporate-action ex-date proximity: `DEFERRED_DATA_GAP`

Family C was **not fabricated**. The NSE corporate-action archive has clean machine-readable `exDate` and `subject` fields (`77` files, `30,344` unique rows, `28,914` EQ, `exDate` range `2013-01-03..2026-12-31`; `26,499` unique rows in 2015–2026 window; `17` unique rows after the `2026-12-14` cut-off), but `caBroadcastDate` is blank/null on **all `30,344` rows** (`0` non-null), there is no retrieval/first-observed timestamp metadata, `134,004` raw rows are duplicate snapshot observations across overlapping files, and no `result`/`earning`/`board-meeting` subjects exist (`0`). The tiny `corporate_action_snapshots/` store has only `22` files, `12` ISINs and `19` events with `announced_at` (`2025-10-28T18:30:00Z..2026-10-28T18:30:00Z`, effective `2025-11-21..2026-11-06`). This cannot establish which corporate actions were publicly known at each 2015–2026 decision cutoff, and using later-known or future ex-dates would leak information; separating ex-date effects from announcement/earnings timestamps is impossible with retained data. Family C disposition is therefore **DEFER — `DEFERRED_DATA_GAP`**.

### Diagnostic verdict

**`REJECTED_NO_PREDICTIVE_EDGE`** for every testable price-side family under the frozen rule (`surviving_family_a_flags=[]`, `surviving_sector_weak=false`, `surviving_breadth_below_42=false`). No pause portfolio simulation was run (`no_pause_portfolio_simulation=true`). The strongest price-side hint is static-label sector weakness in 2021–2026* (`-2.670519 pp` 20-session spread), but it reverses sign in 2015–2020 (`+0.483486 pp`) and uses retrospective labels, so it is rejected as an unconditional signal and not promoted. External event/news/macro families remain deferred data gaps.

## Sanitized sample read-only brief template

The following template shows the required dated explanation format. It is a template only — no live or private data is included, and the original deterministic policy result is never overridden by narrative judgment.

```markdown
## Read-only research brief — [YYYY-MM-DD HH:MM IST]

- **Scope / as-of clock:** [symbol / shortlist cohort], decision cutoff [previous close YYYY-MM-DD 15:30 IST]; [pre-open 09:15 IST or 09:30/09:45 IST confirmation clock if explicitly applicable]; generated [YYYY-MM-DD HH:MM IST].
- **Original policy result (unchanged):** [BASELINE_R4 / policy result at the frozen cutoff — e.g. qualified, NO_TRADE, insufficient evidence, or excluded]; no change to policy, position sizing, orders, defaults or schedules.
- **Evidence and freshness:** [source title + publisher/exchange, publication timestamp IST, first-observed timestamp IST, link/reference, retrieval time]; freshness [age vs cutoff] and data basis [price/adjusted/announcement/flow/provisional].
- **What changed since the prior brief:** [dated facts only; separate scheduled event risk from outcome; state source and timestamp for each change].
- **Contrary evidence:** [evidence on the other side, missed-winner/rebound risk, alternative explanation, control comparison or uncertainty].
- **Gaps and unavailable coverage:** [missing timestamps, unverified identity/membership, deferred families, provisional/revision risk, insufficient sample; say "unavailable" rather than infer missing facts].
- **Assessment:** [what is known now, confidence/uncertainty, and why no rule/action is inferred]; added value beyond price/breadth signals: [yes/no/unproven with reference]; no automatic promotion or retraining.
- **Policy/action:** original policy result remains [unchanged result]; no order, execution or size change; review/feedback link to #567 monitoring only.
```

## Disposition for every `#571` signal family

Each row is a separate scoping decision; `ADOPT_FOR_FURTHER_STUDY`, `REJECT`, or `DEFER` is justified by the evidence above and below. Deferred families are not rejected hypotheses; they lack retained causal local data for this milestone.

| Signal family | Disposition | Evidence / required next step |
|---|---|---|
| Recent `5/10/20`-session own-stock momentum deterioration (Family A) | **REJECT** | All four flags (`ret5<0`, `ret10<0`, `ret20<0`, `all_3_neg`) fail the frozen rule: full 20-session matched spreads are `-0.408325`, `-0.585460`, `-0.199300`, `-0.493954 pp` (all above `-1.00 pp`); `ret5<0` has positive 2015–2020 (`+0.185424`) and `ret20<0` positive ex-2021 (`+0.100634`); p05 gaps are all negative (`-0.091573..-0.974765 pp`) and AE gaps negative (`-0.234398..-0.547211 pp`), so tail risk does not improve; flagged observations contain `3,453–7,122` missed net25 winners per flag. No follow-up study of these exact flags. |
| Sector participation / contagion (Family B) | **REJECT** (current static-label rule); no promotion | Full 20-session matched spread `-1.114335 pp` (CI `[-1.582285, -0.658677]`), ex-2021 `-0.657779 pp`, p05 gap `+1.357786 pp`, and full-period incremental spreads (`own_weak=False` `-1.163345 pp`; `breadth>=42` `-1.552933 pp`) look promising, **but** the mandatory both-halves gate fails: 2015–2020 `+0.483486 pp` vs 2021–2026* `-2.670519 pp` (same half reversal in strata), and labels are retrospective October-2026 static labels. Reject for live/default use; a future point-in-time sector-label re-test requires a new independent pre-registered hypothesis and forward/OOS evidence. |
| Domestic broad-market breadth (`NIFTY500_breadth_below_42%` control) | **REJECT** | No downside warning: 20-session below42−above42 difference `+0.283116 pp` (day-bootstrap CI `[-0.318791, 0.827767]`; random-date p `0.751244`), with 5d `-0.063449 pp` and 10d `-0.010278 pp`; all 20-session halves/ex-2021 are positive (`+0.447317 / +0.321506 / +0.445762`), p05/AE gaps do not reach the 1 pp tail bar, and below42 days had higher win rate (`54.7699%` vs `50.9428%`). Consistent with P3-REVELIO-04 rejection of hard breadth abstention. |
| Corporate actions / ex-date proximity (Family C) | **DEFER — `DEFERRED_DATA_GAP`** | Machine-readable ex-dates/subjects exist in `corporate-actions/source=nse`, but `caBroadcastDate` is null on all `30,344` unique rows, there is no publication/first-observed timestamp or retrieval metadata, overlapping snapshots extend to `2026-12-31`, and the Upstox snapshot sample is only `12` ISINs/`19` events. No causal decision-time event set can be constructed; do not fake ex-date tests. Need dated publication/amendment/cancellation capture and separation of ex-date from announcement and earnings results. |
| India VIX | **DEFER — `DEFERRED_DATA_GAP`** | No local index series. Prospective official public capture (approval required) with timestamped closes and holiday mapping; no historical backfill without approval. |
| GIFT Nifty | **DEFER — `DEFERRED_DATA_GAP`** | No local pre-open index data; needs pre-open/India-open clock mapping and prospective capture; never mix with previous-close ranking. |
| US / Asia equity indices | **DEFER — `DEFERRED_DATA_GAP`** | No local international index series; needs completed-session time-zone/holiday mapping and approved public or licensed source. |
| Crude oil | **DEFER — `DEFERRED_DATA_GAP`** | No local benchmark/continuous-contract series; licensing/contract-roll and timestamp provenance required. |
| USD/INR | **DEFER — `DEFERRED_DATA_GAP`** | No local FX/reference-rate series; RBI/public or licensed source plus timestamp/calendar controls required. |
| RBI / macro calendars | **DEFER — `DEFERRED_DATA_GAP`** | No local RBI/macro release calendar (only exchange trading-holiday snapshots); need official dated releases, publication times and revision vintages. |
| FII/FPI & DII flows | **DEFER — `DEFERRED_DATA_GAP`** | No local flow series; need official daily provisional/final vintage capture, cutoff timestamp and revision flag. |
| News / sentiment | **DEFER — `DEFERRED_DATA_GAP`** | No local news archive, syndication deduplication, entity mapping, model/prompt version or labeled sample; licensed/paywalled history or approved public collector plus sentiment provenance/independent label check required. Keep event and sentiment separate. |
| 15/30-minute opening confirmation | **DEFER — `DEFERRED_DATA_GAP`** | No timestamped intraday bars/spread/execution dataset; requires separate scope for a subsequent feasible execution price, spread/slippage/participation limits and missed fills; never apply delayed signal to opening price. |

## Caveats and limitations

- **Exploratory history / partial 2026:** all tests are on already-examined `2015–2026` history with `2026` partial through `2026-12-14`; genuinely unseen data is reserved for forward validation. No promotion or automatic rule change follows.
- **Static industry labels:** `context.sectors` is predominantly the retained October-2026 industry mapping, not point-in-time classification; `Family B` is a retrospective diagnostic of static labels and does not establish historical sector purity. Sector peers exclude the focal symbol and require `>=3` valid peers; early-history/label/peer exclusions are reported.
- **Corporate actions and earnings:** ex-date archive lacks publication timestamps and earnings/result dates; `Family C` is deferred and no claim is made about ex-date or announcement effects. Earnings results and news events remain unmeasured.
- **Cost sensitivity:** `25/50 bps` proportional round-trip costs are applied as constant shifts; matched paired mean spreads are therefore cost-invariant while win rates, `p05` tail and avoided/missed counts shift with cost. No separate small-ticket fixed per-order/DP fee sensitivity was part of this milestone.
- **Multiple comparisons and uncertainty:** only three price-side families are tested here, with multiple flags/horizons/periods/strata; bootstrap and random-date controls are not multiplicity-adjusted. Small cells and overlapping 5/10/20-session windows are interpreted as exploratory.
- **Template and reasoning boundary:** the brief template is illustrative and contains no live holdings/orders; deterministic tool facts and dated source evidence only, no automatic adoption. Deferred external families would each need separate scoping, pre-registration, point-in-time provenance, cost/execution model and independent review.

## References

- Issue #571 (this report; PR uses `Refs #571` so the owner decides whether deferred families stay tracked or close as deferred). Related #561 and #567 and #560 are closed historical context only; #560 was `NOT_PLANNED` and V5 is excluded.
- [Long-horizon swing research PRD](../prd/2026-12-15-long-horizon-swing-research-prd.md) and [research findings ledger](2026-12-25-research-findings-ledger.md).
- Offline artifacts (scratch, not committed): `event_conditions_diag_v1.py` and `event_conditions_diag_v1.json`; source inventory `issue571_source_inventory_v1.json` and this note's read-only data-root observations. No raw licensed data or private records are included.
