---
name: Swing Scan and Analysis
description: Run and interpret Nifty scans, swing-analysis, research watchlists, and structural levels
---

# Scan and analysis commands

Use this skill for daily Nifty scans, candidate analysis, the additive research
watchlist, structural levels, gate diagnostics, and paper observation tracking.

## Source of truth

The full workflow and contract links are in
`../../docs/workflows/automated-nifty100-scan.md` and
`../../docs/agent-usage.md`.

Live daily prices use the official **NSE bhavcopy** provider. The scheduled
16:45 IST pass captures NSE data first, then scans at 17:30; manual live scans
must pass `--provider nse-bhavcopy`. BharatStock is retained only for rollback
and historical evidence. The adjusted store is
`adjusted_daily/provider=nse-bhavcopy`; raw bhavcopy is under
`bhavcopy-raw/source=nse-cm`.

## Common commands

`ROOT` is the owner's absolute private storage root. The runner uses
`~/SwingTradingAIAssistantData` by default.

| Task | Command |
|---|---|
| Nifty 200 scan (Nifty 100 priority + tier-2 fill) | `signal-decisions scan --storage-root ROOT --nifty200 --refresh --retain-decision-evidence --provider nse-bhavcopy --output json` |
| Explicit-symbol scan (1–100 symbols) | `signal-decisions scan --storage-root ROOT --symbol A --symbol B --provider nse-bhavcopy --output json` |
| Candidate-level swing analysis (live NSE page) | `swing-analysis --scan-json FILE --storage-root ROOT --provider nse-bhavcopy --output json` |
| Candidate-level swing analysis (historical BharatStock page) | `swing-analysis --scan-json FILE --provider bharatstock --output json` |
| Additive research watchlist | `swing-analysis --research-tier --analysis-json FILE --provider nse-bhavcopy --output json\|table` |
| Descriptive structural levels | `swing-analysis --levels --scan-json FILE --analysis-json FILE --provider nse-bhavcopy [--symbol SYM] --output json\|table` |
| Render one pass as a Markdown report | `python scripts/pass_report.py --storage-root ROOT --date YYYY-MM-DD` |
| Gate friction (which gates bind) | `python scripts/gate_friction_report.py --storage-root ROOT --output json` |
| Paper observation tracking | `signal-decisions track --storage-root ROOT [--log-scan FILE] --provider nse-bhavcopy --output json` |
| Lifecycle projection | `swing-analysis --lifecycle --scan-json FILE --storage-root ROOT --provider nse-bhavcopy --analysis-json FILE --output json` |

## What the outputs mean

- `swing-analysis@v2` members carry `policy` (8 strict gates, outcome
  `QUALIFIED` / `WATCH` / `NOT_QUALIFIED` / `INSUFFICIENT`) and the additive
  `research_tier` (`RESEARCH_QUALIFIED`, `RESEARCH_WATCH`, `NOT_QUALIFIED`,
  `INSUFFICIENT`).
- The pass report and research-tier table include the strict gate matrix
  (`ATR`, `VOL`, `CANDLE`, `RETEST`, `WEEKLY`, `DEMAND`, `EXT`, `RISK`) with
  `PASS` / `FAIL` / `PEND` / `UNAV` per symbol. It copies existing facts and
  never re-evaluates a gate.
- `research-levels@v1` is descriptive only (`not_a_target: true`); it is not a
  target or recommendation.

## Required response format for every scan/analysis answer

When you present scan, candidate, research-watchlist, or level results, **always**
include the following for every symbol. Do not summarize only the tier or the
outcome; the user needs to see *why* a stock qualified or failed.

1. **Strict policy gate matrix** — all 8 gates with `PASS` / `FAIL` / `PEND` /
   `UNAV`: `ATR`, `VOL`, `CANDLE`, `RETEST`, `WEEKLY`, `DEMAND`, `EXT`,
   `RISK`. Copy the existing `swing-analysis-policy@v1` facts; never re-evaluate
   or relax a gate in the explanation.
2. **Artifact-observed progress** — latest close, breakout level
   (`broken_high`), close-vs-level percent, stop, stop distance in ATR, retest
   state, age in sessions, nearest resistance and resistance distance in ATR.
   Label it as artifact-observed only, **not** P&L, not a position, and not a
   performance claim.
3. **Two distinct labels** — the strict `QUALIFIED` / `WATCH` /
   `NOT_QUALIFIED` / `INSUFFICIENT` outcome and the additive
   `RESEARCH_QUALIFIED` / `RESEARCH_WATCH` tier. Never present
   `RESEARCH_WATCH` as a strict finalist.
4. **Evidence binding** — completed session and evidence handle when available.

The daily pass report (`scripts/pass_report.py`) and the research-tier table
already emit these facts; reproduce them faithfully rather than inventing a
summary.

## Boundaries

- The scan is a screening layer over the exact universe, not a per-stock
  dossier. Use `market-data research-run-current` for a full dossier.
- `RESEARCH_WATCH` is provisional; it is not a strict finalist, buy list, or
  recommendation.
- Never present scan snapshots as executed trades, returns, or win rates.
  Forward measurement belongs to `signal-decisions track` with costs/slippage.
- Completed-session facts and current/provisional facts are different evidence
  classes; do not mix them.
