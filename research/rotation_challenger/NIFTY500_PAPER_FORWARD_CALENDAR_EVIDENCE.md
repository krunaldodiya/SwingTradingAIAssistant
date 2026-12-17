# Nifty 500 paper calendar · forward evidence for 18 December 2026

**18 December was scheduled to open at 09:15 IST.** The isolated preview observed the evidence at 14:21:36 IST on 17 December, before the evening cutoff. The official NSE Clearing Capital Market schedule lists 18 December as a **trade date** in the Normal Rolling T+1 annex under settlement number 2026239. Upstox supplied a dated NSE opening of 09:15 IST. The current NSE CM holiday master identified 25 December as a closure and supplied no conflicting closure for 18 December. The positive trade-date row and date-specific hours establish the published plan. [Observed preview and source digests](nifty500_paper_forward_calendar_preview_2026-12-17.json) · [Official normal-equity schedule](https://nsearchives.nseindia.in/content/circulars/CMPT77281.pdf) · [Dated timing API](https://upstox.com/developer/api-documentation/get-market-timings/)

## What still blocks the handoff

The existing current-calendar adapter sets its end date to the local date at acquisition. Its replay validator enforces that same limit, so an evening capture can only authorize schedule coverage through that evening's date. At the readback on 17 December, all 17,790 admitted schedule records covered dates through 17 December at the latest and none covered 18 December. The retained archive also had zero schedules known before 09:15 IST on 17 December that classified 17 December as trading. A late capture cannot repair that pre-open evidence gap retroactively. [Current-calendar adapter](../../src/swing_trading_ai_assistant/market_data/current_evidence_acquisition.py) · [Existing retention entry point](../../scripts/retain_current_calendar.py)

The forward preview is a separate, read-only research result. It checks the one adjacent calendar date, the audited December normal-equity annex, source digests, observation dates and available explicit contradictions. A missing trade row, missing NSE times, unsupported special timing, conflicting retained schedule or disagreeing holiday leaves the forecast unresolved or closed as applicable. It cannot skip an unknown day or treat an empty provider response as evidence of a closure. It also avoids treating the Upstox 15:30 continuous-session end as the finalized equity close. For eligible securities, NSE's closing auction goes through 15:40 IST under its rules effective 7 December. [NSE closing auction specification](https://www.nseindia.com/static/products-services/closing-auction-session) · [Effective-date circular](https://nsearchives.nseindia.com/content/circulars/CMTR77754.pdf)

## Path to an evening and morning handoff

The official date-filtered circular listing returned 868 records for 4 November through 17 December when checked. Separate November and December queries returned the same set of circular IDs. The response echoed the requested dates and did not publish a completeness watermark or precise publication timestamp for each notice. NSE had already demonstrated why amendments matter when it added the 15 January trading holiday after issuing its 2026 holiday calendar. A dated announcement of normal trading is useful for planning, while certified readiness requires independently admitted amendments and a matching pre-open calendar. [Exchange circular listing](https://www.nseindia.in/resources/exchange-communication-circulars) · [Original annual trading holidays](https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf) · [15 January amendment](https://nsearchives.nseindia.com/content/circulars/CMTR72260.pdf)

For a future isolated handoff, seal the evening watchlist alongside a planned date and its source receipt. Resolve the exact-date schedule and opening again before the morning open, check later official amendments and action vetoes through that cutoff, then project the sealed rankings with a separate confirmation status. Unresolved intervening dates, changed opening times and source disagreements keep the entry assessment blocked. The authorized preview does not write a current-calendar record, verify an evening entry, alter a watchlist or replace the existing pre-open guard. The current pilot covers only adjacent dates inside December 2026. A subsequent month or a multi-day gap requires new date-by-date source admission.

## Reproduce

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python \
  research/rotation_challenger/portfolio_research.py --paper-forward-calendar-preview \
  "$HOME/SwingTradingAIAssistantData" 2026-12-17
```

The command requires the date shown to be current in IST. The saved receipt is the evidence for the historical observation after that date passes. All 137 selected tests passed, including duplicate and incomplete annex rows, conflicting closures and opening times, unknown dates, unsupported special hours and timestamp backdating.
