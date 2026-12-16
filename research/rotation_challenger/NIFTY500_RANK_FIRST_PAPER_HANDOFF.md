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
