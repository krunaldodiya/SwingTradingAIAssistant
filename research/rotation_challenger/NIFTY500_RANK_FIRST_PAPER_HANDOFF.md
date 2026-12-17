# Isolated Nifty 500 rank-first paper workflow

16 December 2026 IST · experimental research profile · ₹10 lakh simulated starting capital · 25 bps round-trip

## Profile and state

The isolated paper runner uses industry-ranked Buffered Breadth with rank-first cash reservation. It runs the corrected historical account through the requested close using the same selection, scheduled sleeve reviews, share sizing, portfolio buffer, buys reserved before the next open, cash, corporate actions and exits. Its historical base includes the restored 13 July 2020 session. It reconciles the historical prefix to the corrected 2,961-session benchmark before retaining any paper result.

The default for a current close is the **rank-first research watchlist**. It reads the same-session official Nifty 500 constituent source and checks every supported EQ terminal bar against verified Bhavcopy OHLC. It calls the same Breadth ranker and industry cap as the backtest. The evidence counts the names that meet the history-alignment prerequisite separately from terminal-price coverage. The watchlist carries no simulated transactions, quantities, prices or execution claims. If the following trading day has yet to be captured, the next-morning projection waits for verified calendar coverage and reads the same immutable close decision.

An operator can explicitly start an independent simulated book with `--paper-inception` on the first verified close. Its opening balances are four ₹2.5 lakh cash sleeves, no holdings and no pending plans. The inception does not inherit positions or performance from the historical replay. The independent historical-continuation option requires a contiguous verified calendar and paper checkpoint chain, same-session Nifty 500 scan and roster, verified cash and holdings, and complete action evidence. Its modeled transactions stay blocked until that evidence exists.

The retained evening view contains names, a simulated account NAV, the review or non-review status, source identities and the decision digest. Its review output shows hypothetical additions, increases and reductions by symbol without order quantities or prices. The morning command resolves the verified previous session and projects the same retained row. It has no market calls, rescoring or order path.

## What ran

The real 14 December historical handoff reproduced the archived 25 bps account with close NAV **₹49,51,047.35**. Sleeve 0 reviewed ten names. The simulated plan flagged **ATHERENERG** and **HFCL** as additions, and **ACMESOLAR**, **AEGISLOG**, **REDINGTON** and **RUBICON** as reductions. The 15 December morning command returned that same decision digest. This is a historical replay. [Retained parity artifact](paper-rank-first-2026-12-14.json)

The synthetic forward test advanced an equivalent sleeve account to a later close, carried the prior cash reservation into the next open, retained a distinct non-review observation and rejected a deleted predecessor checkpoint. Separate cases reject an unknown interior exchange day, mismatched EQ identity, missing action coverage and tampered or stale handoff data.

## Forward readiness

The 15 December scan used Nifty 200, which rules out that date as the first link in the continuous Nifty 500 replay. The new cash inception avoids that dependency. The NSE action receipts authenticate returned rows while explicitly marking completeness as unverified. An empty body or absent event therefore cannot clear the portfolio action gate, and no inferred fills are produced. The 16 December source preflight found an official 500-row roster and 496 supported EQ names. Every supported terminal adjusted bar matched the verified Bhavcopy. Of those, 199 had at least 241 retained bars before the exact-alignment check. The published calendar coverage ran through 16 December, and 17 December was still unknown at preflight.

The 301-session warm-up audit confirmed that all 199 aligned names belong to the retained Nifty 200 cohort. Another 282 names, all outside that cohort, have complete raw evidence and the same 119 missing adjusted sessions from 26 December 2025 through 22 June 2026. Ten names began their observable raw history inside the required window, and five had interrupted raw histories. These categories describe the retained archives and do not independently establish a listing date. The paper watchlist is withheld while recoverable gaps remain. The repair targets only the 282 identified names and their missing range, with a boundary observation to check adjustment continuity. Existing production capture keeps the writer lease until the retry ends. [Warm-up audit](nifty500_paper_warmup_audit_2026-12-16.json)

The installed evening timer still invokes one V3 scan. The installed morning timer consumes its own retained V3 decision. The staged V3 paper book records setup-level observations and carries no Buffered Breadth sleeve or cash state. The isolated paper runner does not share either installed decision file, trigger capture, or invoke either timer. Any installed profile change requires real forward evidence, confirmed workflow parity and the applicable independent review and adoption gates. V3 remains the installed rollback profile.

## Run the isolated workflow

The default derived evidence location is `paper-observations-v1/rank-first` inside the existing restricted data root. An optional fourth command argument selects a separate existing output directory for an isolated proof. The only path under the market-data root accepted for output is the dedicated paper directory.

```bash
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py --paper-evening "$HOME/SwingTradingAIAssistantData" 2026-12-14
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py --paper-morning "$HOME/SwingTradingAIAssistantData" 2026-12-15
```

For a newly verified close, use `--paper-inception` in place of `--paper-evening` once to record the distinct all-cash simulated book and that evening's watchlist. Subsequently use `--paper-evening` for the current rank-first watchlist and `--paper-morning` when the next session can be resolved from retained calendar evidence.

On the morning in question, the existing [calendar capture](../../scripts/retain_current_calendar.py) can retain official coverage through the current IST date. Its current-data contract ends at that date, so an evening run cannot prove the next day's session. Once 17 December begins in IST and the production storage lease is free, an authorized existing capture can refresh the schedule, then the isolated morning command can project the 16 December decision. The paper lookup reads digest-verified, fully classified schedules throughout the archive. A fixture with a valid date beyond the first 200 filenames verifies coverage, and missing dates continue to fail closed. V3's installed lookup stays separate.

[Corrected baseline and restored calendar](NIFTY500_EXPANDED_CALENDAR_RESTORATION.md)

## December 16 verified observation and new cash inception

The installed V3 retry completed successfully at 18:23 IST. Its admitted Nifty 500 scan contains 500 scanned stocks, 335 eligible stocks and four candidates. The isolated Rank-first capture began after the service released storage. Four normal adjusted-data batches restored all 282 missing histories with 33,840 retained rows, including the 23 June overlap for every name. The overlap values agreed for every batch. The follow-up audit verified the final OHLC for all 496 supported roster names and 241 aligned sessions for 481, with 10 short observed histories and five interrupted raw paths. The audit found zero remaining raw-backed adjusted gaps. [Capture log](nifty500_paper_warmup_capture_2026-12-16.jsonl) · [After-capture audit](nifty500_paper_warmup_audit_2026-12-16_after_capture.json)

The installed checkout retained a new experimental watchlist for the 16 December close and a separate four-sleeve, ₹10 lakh all-cash paper inception under `~/SwingTradingAIAssistantData/paper-observations-v1/rank-first/`. The retained shortlist, in rank order, is CUPID, ATHERENERG, WELCORP, LAURUSLABS, RUBICON, SANSERA, CPPLUS, KALYANKJIL, PAYTM and AETHER. It has status `WATCHLIST_ONLY` and no review trades, fills, sizing or holdings. Verified breadth was 54.23%, giving a nominal reviewed-sleeve target of 100% under the selected plain policy. The new simulated account remains entirely in cash. The evening decision digest is `3aa440033fecac539120cffab2611e65267d2c65d4c7f83113eaf629e7172b8e`.

The retained official calendar recognizes 16 December as a trading session and has no verified coverage for 17 December. The watch record therefore has `next_session: null`; it remains immutable when later evidence arrives. On 17 December IST the existing `scripts/retain_current_calendar.py` route can retain current-date official schedule evidence, subject to source availability. The isolated morning command then validates adjacency and reads the same evening decision digest without scanning or reranking. Production V3 remains installed.

## December 16 same-input parity audit

The historical entry point and isolated paper selector consumed the same verified same-session membership, official exchange calendar, closing raw price and volume, adjusted history and classification inputs. They produced the exact same ten names in the same order from 157 eligible positive-momentum candidates, with at most two per industry. Paper now binds the verified 241 dates directly rather than inferring the exchange calendar from a union of stock bars. It also requires terminal volume to match the authenticated Bhavcopy. Historical ledger results and the retained December 16 paper and cash inception bytes are preserved. [Same-input parity evidence](nifty500_paper_decision_parity_2026-12-16.json)

Breadth counts every eligible roster member with a same-session close and 50 observed bars. A name with a short or interrupted 241-session history can join this breadth denominator and still fail long-momentum entry. The actual breadth numerator and denominator were 269/496, versus 262/481 on the fully aligned subset. Both give the same 100% nominal sleeve target on December 16. A threshold regression verifies that a short or gapped name can move the whole-cohort measure from below 50% to exactly 50% without joining the shortlist, and that exact 50% uses the normal allocation. The cross-check compares both selectors on a shared closing-price basis. It cannot establish that reconstructed historical membership and earlier adjustment data offer the same coverage as this verified daily roster.

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --paper-decision-parity "$HOME/SwingTradingAIAssistantData" 2026-12-16
```

## Prospective follow-up of the sealed close

Use the existing runner after later sessions have closed. It reads the original decision, sealed paper inception and exact dated symbol/ISIN evidence. No shortlist is recomputed. It checks the verified next open and the unadjusted 3% price ceiling, and requires every quote through the fifth or twentieth verified close. A later opening or calendar gap cannot be skipped to obtain an outcome. When comparing reports, pass the first report as the optional final argument and retain the new output separately. Calendar, price and action revisions remain visible.

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --paper-follow-up "$HOME/SwingTradingAIAssistantData" 2026-12-16
```

The December 16 anchor and all ten ISINs verified. Each horizon has ten `PENDING_SESSIONS` rows, zero completed forward sessions and no provisional or verified return. Verified December 17 calendar coverage is still required before a morning projection. [Sealed pending report](nifty500_paper_followup_2026-12-16_verified_pending.json)

A post-horizon action snapshot with no observed event can support a labeled provisional raw-price diagnostic at 25 and 50 bps when every calendar and price check passes. It does not establish full action coverage. A known action suppresses the diagnostic, including raw limit classification on a split. Missing or stale snapshots suppress it as well. The existing provider cannot affirm that there were no corporate actions, so the verified return stays unscored with today’s evidence sources. Provisional values remain outside calibration and portfolio accounting.

### Next-open observation before the horizons mature

The same `--paper-follow-up` command now reports `next_open` separately from the five- and 20-session results. It reads the original ranked names and bound ISINs, confirms the adjacent exchange session, and obtains the exact opening print from the digest-verified NSE Bhavcopy retained after that session's close. The report shows a pending or unavailable state during the session, when the source has not arrived by the report cutoff, or when the instrument identity fails. This is a post-close read of the exchange's opening field.

When the instrument has an admissible opening print and a post-close action snapshot with no known action, the provisional section reports the raw overnight gap and whether the opening was at or below the original close plus 3%. The comparison includes equality and uses the unrounded decimal limit. A known action from either retained source vetoes the opening observation and limit comparison. If a fresh snapshot is missing, the raw opening print can be identified as a market-data fact, with the gap and limit diagnostic withheld. Later evidence can amend a new report through `next_open_changes`. Each report uses only evidence admitted by its cutoff. The five- and 20-session cost-adjusted diagnostics use the same action cutoff and remain separate from any verified outcome. The exchange opening, raw overnight gap and limit verdict are observations with no modeled fill, allocation, score or portfolio update.

At **15:05 IST on 17 December 2026**, the real 16 December watchlist resolved the adjacent session for all ten names. All ten opening observations were `SESSION_NOT_CLOSED`; the five- and 20-session windows remained pending. The original watchlist, inception and prior follow-up matched their retained bytes. The synthetic NSE ZIP fixture verified same-session opens at and above the limit, a ticker change at the same ISIN, a price file retained after the cutoff, and a subsequent split notice that vetoed only the later report. The research and outcome-adapter selection passed **196 tests**. [17 December cutoff report](nifty500_paper_followup_2026-12-16_next_open_pending.json) · [Regression tests](test_practical_gates.py)

## Independent schedule reconciliation for the first prospective watchlist

The [corrected calendar replay](nifty500_calendar_timing_be_vtl_custody_2026-12-16.json) ended December 14 at zero-based session 2,960. The retained calendar reader admitted December 15 and 16 as the next two sessions. Applying the unchanged four reviews per 20 sessions gives the following chronology.

| December 2026 close | Absolute session | Phase | Review under the historical schedule |
|---|---:|---:|---|
| 14 | 2,960 | 0 | Yes |
| 15 | 2,961 | 1 | No |
| 16 | 2,962 | 2 | No |

The December 16 inception did not reset the historical review clock. The next scheduled phase is 5, three confirmed sessions after December 16. The date depends on retained exchange evidence. This independent calculation does not add a decision to the sealed watchlist, reserve any cash, or imply a trade on the next review.

## Daily next-open assessment and absolute review timing

The restored 14 December close is absolute exchange-session index 2960. Verified exchange sessions on 15 and 16 December advance it to 2961 and 2962. Phase 2 on the 16th is an off-review day for sleeves 0, 5, 10 and 15. The daily entry assessment still runs and reads the original ordered watchlist. All ten signals on 16 December had verified same-day EQ anchor prices and exact ISINs. All ten next-open assessments show `INSUFFICIENT_EVIDENCE` because the retained calendar still does not verify the adjacent trade date. No reductions, additions or cash reservations were retained. The separate inception remained ₹10 lakh cash. [16 December separate read-only entry assessment](nifty500_paper_daily_entries_2026-12-16.json)

Subsequent completed evening paper runs retain a separate digest-bound daily assessment beside the same watchlist. The ordinary isolated morning runner can carry that exact companion when its official next opening is verified. The legacy December 16 watchlist is not amended, and its read-only report can be supplied explicitly to the isolated morning command. A prior simulated sleeve preview is only available when the same-close report, exact current quote, adjacent calendar and verified paper state support it. The research runner does not execute a preview. Past due closes do not get invented plans, and an unverified intervening review prevents another all-cash assumption. The morning path does not recompute the ranking or convert older insufficient evidence into a different sealed assessment.

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --paper-entry-assessment "$HOME/SwingTradingAIAssistantData" 2026-12-16
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --paper-entry-morning "$HOME/SwingTradingAIAssistantData" 2026-12-17 \
  research/rotation_challenger/nifty500_paper_daily_entries_2026-12-16.json
```

### December 16, 2026 · Morning security identity check

Before checking exchange notices or broker snapshots, the morning entry reader reconstructs each security identifier from the sealed evening Nifty 500 roster using the original watchlist timestamp. A substituted identifier with the same ticker and rank and a recomputed assessment digest previously passed. The reader now rejects that assessment. All ten December 16 identifiers matched in a read-only comparison. This verifies the identity input only. It does not confirm the next session or create a purchase.

### December 16, 2026 · Pre-open calendar evidence

The current calendar adapter ends coverage at the acquisition date in India. A December 16 refresh cannot establish December 17. Morning replay now checks the same adjacent pair and opening time against records available strictly before the open, and excludes future-dated assessments. A schedule first observed at the open previously passed retrospective replay. It now fails closed. A later confirmation cannot create a purchase missing from the evening assessment.

### December 16, 2026 · Receipt availability

An assessment timestamp alone cannot establish when the record was available. Starting with December 17 decisions, the reader requires the original checksummed receipt. The morning projection checks that the receipt follows or equals the assessment time and was available by the earlier of the morning check and the instant immediately before the opening bell. The December 16 standalone diagnostic remains readable. An assessment with a receipt first recorded at the open is rejected even if the underlying assessment carries an earlier timestamp.

### December 17, 2026 · Late morning projection

The scheduled V3 brief was written at 13:16 IST using the prior close with an unknown calendar and no strategy signals. The distinct Rank-first paper check retained today's calendar at 13:23 IST, after the recorded 09:15 opening. The standalone morning view reproduced the December 16 decision and ten names exactly, marked historical only. The stricter entry reader refused the late calendar. No timely handoff was proven.

The morning summary suppresses quantities and cost limits on a late projection even when earlier records were timely. The immutable historical assessment remains available separately. The next operational check needs a verified current calendar and an actual morning projection before the opening bell. A delayed timer cannot recover that observation.

### December 17, 2026 · Historical positions versus the December 16 shortlist

Read the four terminal states of the uncapped 25 bps Rank-first reference using the existing matrix account’s terminal state output. The corrected 2,961-session replay ending December 14 reproduced ₹48,66,976.87 in aggregate closing equity, 815 entries and 802 closures. All four allocations reconciled to the reference to within ₹0.01 with no unpriced holdings.

Nine of the ten December 16 names were already held at the December 14 cutoff. They were CUPID, ATHERENERG, WELCORP, LAURUSLABS, RUBICON, SANSERA, CPPLUS, PAYTM and AETHER. KALYANKJIL was on a pending purchase plan, while RUBICON had a pending reduction. No post-cutoff fill is inferred. Each of the ten ticker and ISIN pairs matched a unique positive-volume EQ row on December 14, 15 and 16. These observations do not establish December 16 holdings. The independent December 16 paper account began with cash and no positions.

## Explicit no-order continuity

The independent cash book can cross a scheduled review when an operator explicitly confirms **no paper orders** on the verified adjacent session before its open. The command reads the original sealed evening watchlist and assessment, reuses the morning identity and calendar checks, and verifies the review index against the restored native phase. It retains one separate immutable confirmation for the review. A hypothetical sizing preview remains the original read-only report. The confirmation creates no plan, reservation, transaction, or instruction to a broker.

```bash
PYTHONPATH=.:research/rotation_challenger .venv/bin/python \
  research/rotation_challenger/portfolio_research.py \
  --paper-confirm-no-orders "$HOME/SwingTradingAIAssistantData" <next-session-YYYY-MM-DD>
```

On later evenings, the assessment walks each intervening scheduled review. To close one it rechecks the original watchlist, assessment digest, inception, ISINs, absolute sleeve phase, pre-open receipt timestamp, adjacent session and final exchange opening. The next session must have closed and have an authenticated post-close NSE Bhavcopy available by the assessment cutoff. The result records the confirmation, final calendar and Bhavcopy digests. Four ₹2.5 lakh cash balances carry forward with zero holdings, pending orders and fees. A missing or late confirmation, changed opening, duplicate fill claim, different identity, or unavailable or conflicting exchange file leaves `PAPER_STATE_CHECKPOINT_REQUIRED`. This proof is specific to the cash-only path. There are no positions or pending orders to adjust for a corporate action.

The native 2,961-session, 25 bps parity artifact and the frozen restored-calendar result both record ₹49,51,047.3549625045 NAV on 14 December, with identical reference digest. An isolated synthetic continuation matched an independent native matrix invocation for exact fill-ledger and terminal sleeve-state digests and NAV. The accepted fill reconciled shares, cash and fees. An opening above the reserved limit produced zero fills. The rotation research suite passed 191 tests. The separate cash-book fixture used a sealed due-day assessment with a nonempty preview, a timely explicit no-order confirmation, and a verified closing session. Its carry was exactly ₹10 lakh. Adversarial cases rejected a missing or late receipt, repeated fill claims, a re-sealed wrong ISIN, a revised opening, and absent, late or conflicting Bhavcopy evidence. [Native parity artifact](paper-rank-first-2026-12-14.json) · [Restored-calendar results](nifty500_expanded_calendar_restoration.json) · [Focused tests](test_practical_gates.py)

On 17 December, a read-only check reproduced the sealed 16 December phase-2 off-review watchlist and all 10 names. The separate inception still carried ₹10 lakh cash. No real due-day no-order confirmation had been retained, and the test wrote no confirmation to the real paper directory. The 16 December watchlist and inception matched their prior bytes. The native continuation still cannot certify filled holdings, pending plans, and nonzero fees across a real review. The approved dated action adapter verifies returned rows but cannot prove coverage for held or planned instruments. A filled checkpoint would also require a separately sealed, timely confirmed paper plan and exact session/ISIN execution evidence matched once to each original reservation. The read-only preview cannot supply that authority. The scheduled V3 workflows remain outside this feature.

### December 17, 2026 · Incomplete evening records

Starting with December 17 watchlists, a dedicated morning projection requires the matching evening entry assessment. If evening retention stopped after the watchlist, the morning reader reports incomplete evidence. It also checks that the action assessment belongs to the same decision read at the start of the projection. The archived December 16 watchlist remains readable as historical evidence. Its actual December 17 projection retained the original digest.

The December 14 historical example near the start of this document used an older accounting revision. Its ₹49,51,047.35 closing equity is superseded for comparisons by the corrected ₹48,66,976.87 reference above. Preserve the earlier receipt solely as evidence of that historical handoff.
