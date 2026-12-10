---
name: Swing Research
description: Route Indian listed-equity swing-trading research questions to the exact installed commands and contracts
---

# Swing research commands

Use this skill when the user asks for stock research, setup/candidate facts,
watchlist screens, volume or relative-strength context, or hypothetical loss
arithmetic for Indian listed equities.

## Source of truth

The complete command map and contract links are in
`../../docs/agent-usage.md`. Read it before using a command you have not used
before, and whenever the output shape is unclear. Do not guess flags or derive
facts from raw bars.

Live daily capture and the compact dossier use the official **NSE bhavcopy**
provider. Pass `--provider nse-bhavcopy` on `research-run-current` for live
research; BharatStock is retained only for rollback and historical evidence.

## Common research commands

All commands require an absolute, owner-private storage root (`ROOT`, mode
`0700`). They emit structured JSON; exit `0` is a fact result, exit `1` is a
structured non-result, exit `2` is a rejected request.

| Question | Command |
|---|---|
| Current completed-session research for one stock | `market-data research-current --symbol SYM --storage-root ROOT [--question LATEST_COMPLETED_CANDLE\|PRICE_BEHAVIOR\|CURRENT_STRUCTURE\|INTEGRATED_CURRENT_RESEARCH] --output json` |
| Compact agent dossier for one stock (V1–V6) | `market-data research-run-current --symbol SYM --storage-root ROOT --contract-version v6 --provider nse-bhavcopy --output json` |
| Current research + causal candidate facts | `market-data setup-research-current --symbol SYM --storage-root ROOT --output json` |
| Whole-list research for an exact selection | `market-data setup-research-selection --selection-request-file FILE --selection-root DIR --storage-root ROOT --output json` |
| Factual close-direction screen (2–10 stocks) | `market-data watchlist-screen-current --symbol A --symbol B --close-direction UP\|DOWN\|UNCHANGED --storage-root ROOT --output json` |
| Completed-session volume context | `market-data volume-context-current --input-file FILE --storage-root ROOT --output json` |
| Relative strength vs a reference stock | `market-data relative-strength-current --input-file FILE --storage-root ROOT --output json` |
| Hypothetical loss arithmetic | `market-data loss-scenario --input-file FILE [--contract-version v3]` |

## Required response format for every research answer

When you present single-stock research, a dossier, or a watchlist screen,
always include the evidence-backed facts the command returned: completed
session, source identities, observed price/structure facts, volume and
relative-strength context when present, and explicit `UNKNOWN` /
`INSUFFICIENT_EVIDENCE` / `UNAVAILABLE` states. If a strict policy gate matrix
is available for the symbol, include all 8 gates with their statuses.

Do not turn a structured non-result into a positive claim, and do not replace
the command's evidence with your own calculation from raw bars.

## Boundaries

- Research only: no orders, targets, return guarantees, rankings, position
  sizing, or financial advice.
- Never compute indicators or levels from raw OHLC bars yourself; use the
  versioned command outputs.
- `NO_TRADE`, `UNKNOWN`, `INSUFFICIENT_EVIDENCE`, and `UNAVAILABLE` are valid
  outcomes, not errors to work around.
- Provider-contacting commands need the owner's credential injection (Doppler
  in the owner's environment). Retained-only commands make no provider call.
- Owner-private outputs (for example V3/V4 event/cohort context) are not
  authorized for hosted-AI disclosure.
