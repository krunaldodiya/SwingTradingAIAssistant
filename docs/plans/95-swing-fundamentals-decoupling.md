# Plan 95: Decouple swing segment from fundamental analysis

Status: **FROZEN 2026-12-11 by owner directive** ("first focus on decoupling/removing
fundamental analysis from short term swing trading and then start working on long term
investment feature"). Executes long-term PRD §2/§7 swing-exclusion before any long-term
code. Base: `main` @ `7543765` (PR #531 merged). Risk tier: **R3** (dual review still
applied).

## 1. Audit findings (2026-12-11, evidence-based)

Swing-segment inputs are already price-derived; no earnings/valuation/financial-statement
input reaches swing gates, scoring, or sizing today:

| Swing surface | Inputs (all price/market-derived) | Fundamental input? |
|---|---|---|
| Daily scan (`signal_decisions_scan_v3`) | Adjusted daily bars (bhavcopy), benchmark closes, universe snapshots, pair-state structure observations (`CURRENT_STRUCTURE` market-structure packet via `research_current_stock_v2`), sector participation rate (peer price breadth) | No |
| Signal policy (`signal_decisions_v3`) | Structure packet records (pivots/BOS/retest/demand from bars) | No |
| Swing analysis (`swing_analysis`) | Bars-derived gates (weekly/candle/retest/demand/volume/extension/risk) | No |
| Pass report / sizing (`scripts/pass_report.py`) | Scan/analysis artifacts + retained bars + portfolio heat artifact | No |
| Premarket brief | Retained scan/analysis/breadth/lifecycle artifacts; corporate-action snapshots (split/bonus/dividend calendar facts) | No computation; see §2.2 |
| Paper tracking / staged paper | Scan candidates + retained bars | No |
| Portfolio heat | Broker holdings + GTT rules (positions, not fundamentals) | No |

Non-swing research capabilities that legitimately use other packets
(`current-stock research` commands, prospective-readiness evidence authorities) are
**outside** the swing segment and unchanged by this plan.

## 2. Decoupling contract (frozen)

### 2.1 Guardrail (enforced by test from this slice onward)

Frozen swing-module list: `signal_decisions_scan_v3.py`, `signal_decisions_v3.py`,
`swing_analysis.py`, `premarket_brief.py`, `paper_tracking.py`, `staged_paper.py`,
`portfolio/heat.py`, `scripts/pass_report.py` (all under `src/swing_trading_ai_assistant/`
unless noted).

Forbidden imports in any frozen module (checked by AST in
`tests/market_data/test_swing_price_only_decoupling.py`):

- any module under `swing_trading_ai_assistant.fundamentals` (future long-term package),
- any module under `swing_trading_ai_assistant.market_data.fundamentals`,
- any module under `swing_trading_ai_assistant.market_data.financial_results`,
- exactly `swing_trading_ai_assistant.market_data.current_stock_research` (v1 packet).

Semantic lock: every `research_current_stock_v2(...)` call in the scan module must pass
`question="CURRENT_STRUCTURE"` (market-structure packet only). Other research questions
are fundamentals-adjacent capabilities of that subsystem and are forbidden in swing.

### 2.2 Premarket FUNDAMENTALS stub removal

Remove the `FUNDAMENTALS` entry from premarket unavailable-families and the word
"fundamentals" from the limitations sentence. The stub computed nothing, but its
presence in swing output contradicted the price-only surface; removal makes the
boundary structural, not documentary. Corporate-action snapshot events stay: splits/
bonuses/dividends calendar facts are market facts, not fundamental analysis (the legacy
`upstox-fundamentals-v2` snapshot source tag is provenance metadata only; the reader
already fails closed to unavailable on any schema/source mismatch).

### 2.3 Documentation

`docs/agent-usage.md` gains a swing-segment boundary note: price-only by construction
and test-enforced; fundamentals live only in the future long-term segment (PRD
2026-12-11), never as swing inputs.

## 3. Non-goals

- No refactor of the scan observation-acquisition subsystem (pair state, handles,
  `research_current_stock_v2` CURRENT_STRUCTURE acquisition stays — it is price-structure
  acquisition, not fundamental analysis).
- No changes to non-swing research commands or prospective-readiness authorities.
- No long-term segment code in this slice (Phase 1A follows separately).

## 4. File ownership

New: this plan, `tests/market_data/test_swing_price_only_decoupling.py`.
Edit: `market_data/premarket_brief.py` (stub removal),
`tests/market_data/test_premarket_brief.py` (families assertion),
`docs/agent-usage.md` (boundary note), manifests iff `premarket_brief.py` is bound
(audit; refresh to fixpoint if stale).

## 5. Acceptance evidence

Guardrail test green (imports + CURRENT_STRUCTURE-only calls); premarket suite green
with updated families; focused scan/analysis/pass-report suites unaffected;
ruff/pyright/vulture clean; independent R4 reviews APPROVE exact bytes; hosted CI
green (code change included); merged via PR only.
