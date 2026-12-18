# Nifty 500 paper calendar · forward evidence for 18 December 2026

**18 December was scheduled to open at 09:15 IST.** The isolated preview observed the evidence at 14:21:36 IST on 17 December, before the evening cutoff. The official NSE Clearing Capital Market schedule lists 18 December as a **trade date** in the Normal Rolling T+1 annex under settlement number 2026239. Upstox supplied a dated NSE opening of 09:15 IST. The current NSE CM holiday master identified 25 December as a closure and supplied no conflicting closure for 18 December. The positive trade-date row and date-specific hours establish the published plan. [Observed preview and source digests](nifty500_paper_forward_calendar_preview_2026-12-17.json) · [Official normal-equity schedule](https://nsearchives.nseindia.in/content/circulars/CMPT77281.pdf) · [Dated timing API](https://upstox.com/developer/api-documentation/get-market-timings/)

## What still blocks the handoff

The existing current-calendar adapter sets its end date to the local date at acquisition. Its replay validator enforces that same limit, so an evening capture can only authorize schedule coverage through that evening's date. At the readback on 17 December, all 17,790 admitted schedule records covered dates through 17 December at the latest and none covered 18 December. The retained archive also had zero schedules known before 09:15 IST on 17 December that classified 17 December as trading. A late capture cannot repair that pre-open evidence gap retroactively. [Current-calendar adapter](../../src/swing_trading_ai_assistant/market_data/current_evidence_acquisition.py) · [Existing retention entry point](../../scripts/retain_current_calendar.py)

The forward preview is a separate, read-only research result. It checks the one adjacent calendar date, the audited December normal-equity annex, source digests, observation dates and available explicit contradictions. A missing trade row, missing NSE times, unsupported special timing, conflicting retained schedule or disagreeing holiday leaves the forecast unresolved or closed as applicable. It cannot skip an unknown day or treat an empty provider response as evidence of a closure. It also avoids treating the Upstox 15:30 continuous-session end as the finalized equity close. For eligible securities, NSE's closing auction goes through 15:40 IST under its rules effective 7 December. [NSE closing auction specification](https://www.nseindia.com/static/products-services/closing-auction-session) · [Effective-date circular](https://nsearchives.nseindia.com/content/circulars/CMTR77754.pdf)

## Isolated evening and morning handoff

The official date-filtered circular listing returned 868 records for 4 November through 17 December when checked. Separate November and December queries returned the same set of circular IDs. The response echoed the requested dates and did not publish a completeness watermark or precise publication timestamp for each notice. NSE had already demonstrated why amendments matter when it added the 15 January trading holiday after issuing its 2026 holiday calendar. A dated announcement of normal trading is useful for planning, while certified readiness requires independently admitted amendments and a matching pre-open calendar. [Exchange circular listing](https://www.nseindia.in/resources/exchange-communication-circulars) · [Original annual trading holidays](https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf) · [15 January amendment](https://nsearchives.nseindia.com/content/circulars/CMTR72260.pdf)

The opt-in evening command seals a separate forward receipt and links its digest to the immutable assessment. The receipt binds the original watchlist and its timestamped envelope, profile, universe, inception, the exact dated trade row, and the source URLs, hashes and observation times. Its evening label is `PLANNED_ONLY`. A watchlist that has already been sealed is reused, and an earlier assessment without a link cannot be retrofitted.

The morning reader verifies that the original watchlist was sealed after an already evidenced close on its decision date. The planned session must be adjacent and match a same-day calendar retained before the planned opening. The reader checks the exact opening time, refuses later retained closures, changed times and unresolved amendments, and rechecks the original ordered ranks and ISINs. The output separates `CONFIRMED_PREOPEN` from per-symbol action status. A positive NSE or Upstox notice vetoes the affected symbol. Missing coverage stays `ACTION_COVERAGE_UNVERIFIED`. The forward handoff cannot retain or project an allocation, create substitutes or generate orders. The workflow uses the amendments and actions present in the retained evidence through the pre-open cutoff. The public listing's lack of a completeness guarantee remains a separate limitation.

The verified synthetic path sealed the watchlist, assessment and forward receipt, then confirmed the following morning's date and open. It preserved both ranked symbols, vetoed one with a later action notice, left the other with unverified action coverage, and produced no modeled shares. Negative tests cover substituted sources and dates, a tampered settlement number or ISIN, an unlinked or late receipt, a forged buy preview, absent or late calendar evidence, and closing, timing and unresolved calendar amendments. The real 18 December preview remains a planning receipt. The new evening command was exercised in isolation with fixtures. The final selected regression suite passed 669 tests, including 20 forward-calendar and handoff checks.

The pilot covers positive trade dates on adjacent calendar days inside December 2026. A subsequent month or a multi-day gap requires new date-by-date source admission.

## Reproduce

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python \
  research/rotation_challenger/portfolio_research.py --paper-forward-calendar-preview \
  "$HOME/SwingTradingAIAssistantData" 2026-12-17
```

The command requires the date shown to be current in IST. The saved receipt is the evidence for the historical observation after that date passes. All 137 selected tests passed, including duplicate and incomplete annex rows, conflicting closures and opening times, unknown dates, unsupported special hours and timestamp backdating.

The opt-in handoff uses the existing dedicated Rank-first paper directory. Run the evening command after the verified close, then the morning command against the following session before its open.

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python \
  research/rotation_challenger/portfolio_research.py --paper-evening-forward \
  "$HOME/SwingTradingAIAssistantData" 2026-12-17
PYTHONPATH=.:research/rotation_challenger .venv/bin/python \
  research/rotation_challenger/portfolio_research.py --paper-morning \
  "$HOME/SwingTradingAIAssistantData" 2026-12-18
```

## Isolated weekend preview

On Friday 18 December after the saved scan, the [three-date preview](delivery_weekend_preview.py) checked 19–21 December against the pinned normal rolling annex, the same holiday master and each dated timing response. [Observed public evidence](delivery_weekend_preview_2026-12-18.json) shows no published NSE weekend hours and a planned Monday open of 09:15 IST, normal settlement 2026240. A weekend exception, conflict, changed master or unavailable source must stop this path. Empty weekend hours do not establish definitive closures. This December-specific preview is separate from the scheduled receipt validator and cannot authorize execution, change Friday or replace the current pre-open calendar. Require the actual adjacent-session check and portfolio evidence before any assessment.
