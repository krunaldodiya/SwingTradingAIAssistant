# Phase 3.3–3.5 exits, profit taking, trims, retention, replacements and losing-month attribution

26 December 2026 IST · Status: scoped and pre-registered before real Phase 3.3–3.5 calculation (research-only; no promotion)

Governing context: [delivery roadmap](../roadmap.md) Phase 3, [long-horizon swing research PRD](2026-12-15-long-horizon-swing-research-prd.md), [Phase 3.1–3.2 PRD](2026-12-26-phase3-selection-entry-diagnostics.md) and [research findings ledger](../notes/2026-12-25-research-findings-ledger.md). Owner direction (26 December 2026): continue Phase 3 with real past full-portfolio backtests and measurable win rate / CAGR / drawdown results. Active window remains 2015–2026 Nifty 500 only; Nifty 200 active work and deferred Phase 2.6–2.9 artifacts remain preserved read-only and out of scope. No paid provider, broker/order/GTT/ledger mutation, scheduled-paper change, baseline/strategy/policy/default change or live-trading approval.

## Decision and observable outcome

Build on the frozen corrected Nifty 500 Rotation-4 Selective Sizing baseline (2,961 sessions, 2015-01-01–2026-12-14, ₹10,00,000, four rotating allocations, 25 bps standard and +25 bps stress = 50 bps modeled delivery costs) and the Phase 3.1–3.2 infrastructure:

1. measure three pre-registered single-change **full-account arms** with only a review-target-weight transform applied after the frozen Selective Sizing review; all selection rankings, industry caps, entry limits, capacity, costs, transfers, cash rules and subsequent reviews remain unchanged unless the single named transform changes a target weight:
   - **`PROFIT_TRIM_TRAIL20_15`** (profit-taking trim): at each review close T, for each held position present in the baseline review target weights whose trailing 20-session adjusted-close return is at least +15%, cap that position's target weight at 5% (trim from normal 10% target; already 5% unchanged); other targets unchanged; freed cash stays idle, no replacement or redistribution.
   - **`EXIT_TRAIL20_LOSS_10`** (signal exit): at each review close T, for each held position present in the baseline review target weights whose trailing 20-session adjusted-close return is at most −10%, remove it from target weights (full exit; no replacement or redistribution; freed cash stays idle).
   - **`RETAIN_TOP20_REPLACEMENT`** (retention/replacement): at each review close T, consider held positions absent from baseline review target weights that appear in the baseline raw eligible ranking at positions 11–20 inclusive; choose the highest-ranked such incumbent. If baseline target weights include at least one new (not currently held) target, replace the lowest-ranked new target with that incumbent at the same target weight. Otherwise no change. No extra names, weights, cash or turnover are added by the transform.
2. report full-account metrics and predeclared gates for baseline and every arm at 25 and 50 bps: ending equity, net CAGR, closed-round-trip win rate, maximum drawdown, peak/trough/recovery dates and sessions, mean/median exposure and 95–100% band sessions, fees, turnover, closed trips, positive complete years and annual 1%/2%/5% thresholds (2015–2025 complete; partial 2026 isolated), with deterministic 20-session block-bootstrap 95% intervals (1,000 draws, seed `20261226`) for CAGR and max drawdown.
3. produce **monthly losing-month attribution including open holdings** for baseline and all arms at both costs, reconciling monthly NAV change to existing-holdings and new-purchase components minus fees (residual ≤ ₹0.05), splitting realized vs unrealized and explicitly reporting open-holdings contribution (`unrealized_change_existing_inr + unrealized_new_end_inr`), month-end open positions and invested value, monthly losing summary, and recovery sessions from each losing month (first subsequent session returning to pre-month NAV, or `null` if unrecovered). Also report negative complete years and max-drawdown recovery time.

The milestone is exploratory reconstructed-history research. No arm is promoted; a `continuation_candidate` only proceeds to separate future validation and never changes defaults, scheduled paper, broker or live behavior.

**Pre-real-computation clarification (26 December 2026 IST):** the trailing-return series is explicitly the amended feature panel's adjusted closes, and the full aligned 21-session span plus retained uncertain/unresolved corporate-action evidence must be clean; otherwise the transform leaves the baseline target unchanged and counts the evaluation as unavailable. This clarified the frozen definition before any real Phase 3.3–3.5 replay or result existed.

## Scope

In scope:
- New read-only Phase 3.3–3.5 module, single-step runner/report writer, focused tests, deterministic tracked evidence `research/rotation_challenger/phase3_exit_retention_v1.{json,md}` plus monthly attribution and arm-summary CSVs, and updates to roadmap/findings/PRD verification record.
- Read-only reuse of corrected data root, retained `stock_selection_research_v1.json` and rotation evidence, exact retained/current source fingerprints, strict finite JSON inputs, in-process validation and atomic output staging.

Out of scope / unchanged:
- No change to frozen portfolio/execution engine, baseline, policy, V3/V4/V5, scheduled paper, broker/order/GTT/ledger, credentials or provider behavior.
- No Phase 3.6–3.8 risk sizing/pooled deployment, no 8-gate ranking experiment, no Nifty 200/2010–2012 or Phase 2 active work, no modification of retained artifacts, no promotion or trade authority.
- No private account/quantities/attestation or secrets in Git/logs/artifacts/CI.

## Frozen definitions for Phase 3.3–3.5 arms

- **Trailing return:** for review close T, use adjusted closes from the amended feature panel (`context.features[0]`) at T and at the session 20 exchange sessions earlier. Require the complete aligned 21-session span (T-20 through T) in `context.days` and feature-panel sessions; any missing/misaligned bar, non-positive/non-finite close, or symbol listed in the retained unresolved/uncertain corporate-action map on any span session leaves the baseline target unchanged and is counted as unavailable. Trailing return `= close_T / close_{T-20} - 1`.
- **Baseline review target weights:** returned by the unchanged `selective_pooled.make_selective_review` chain for the frozen Rotation-4 schedule; transforms run after it and before engine planning. Each transform records reviews, changed days, trigger counts, unavailable-history observations and (for retention) candidate/new-target/no-target counts; only the named transform changes behavior.
- **`PROFIT_TRIM_TRAIL20_15`:** applies only when symbol is held (`book[symbol] > 0`) and present in baseline target weights, trailing return ≥ 0.15, and baseline target weight > 0.05; set that weight to 0.05. Trigger count records each weight reduction; no replacement, no rebalancing of freed cash.
- **`EXIT_TRAIL20_LOSS_10`:** applies only when symbol is held and present in baseline target weights, trailing return ≤ −0.10; remove symbol from target weights. No replacement or redistribution.
- **`RETAIN_TOP20_REPLACEMENT`:** baseline raw ranking is `context.rankings[indexes[T]]`; held incumbents absent from baseline target weights whose 1-based raw rank is 11–20 are candidates; choose the highest-ranked candidate; among baseline target symbols not held (`book[symbol] == 0`), choose the lowest-ranked new target (last in raw ranking; missing raw rank fails closed and leaves unchanged) and move its target weight to the candidate. If either side is absent, unchanged. Trigger counts replacement/add/no-new-target/no-candidate cases.

## Full-account gates and losing-month/recovery definitions

- **Predeclared disposition (same as Phase 3.1–3.2):** an arm is `continuation_candidate` only if at both 25 and 50 bps max drawdown ≤25.00%, net CAGR ≥15.00%, neither net CAGR nor win rate regresses by ≥1.00 pp versus frozen baseline, and at least one of net CAGR/win rate improves by ≥1.00 pp at 25 bps with no ≥1.00 pp regression at 50 bps. Otherwise `rejected_for_this_milestone`; any `UnverifiedMark` path is reported `BLOCKED` fail-closed (`blocked_unverified_marks`), never zero or passing. No promotion in any case.
- **Losing-month attribution:** use the existing deterministic FIFO monthly attribution logic for each replay; add open-holdings fields from daily reconstruction (month-end open positions/invested value) and explicit open-holdings unrealized contribution; derive losing-month summary and recovery sessions. All monthly rows must reconcile within ₹0.05 and validation must fail closed otherwise.
- **Uncertainty:** deterministic circular block bootstrap over 20-session blocks, 1,000 resamples, seed `20261226` for curve CAGR and max drawdown. Benchmarks/alpha remain owned by #592; no benchmark outperformance claim is made.

## Acceptance and delivery gates

- Tests-first writer with RED/GREEN focused tests covering trailing-return/session-alignment/missing-history; each arm transform (trigger boundaries, held/new-only behavior, weights, records, no-op cases); review wrapper preserving base review attributes/metadata; full replay helper empty/transform parity against frozen custom replay on a synthetic fixture; monthly open-holdings enrichment and losing-month recovery calculation; gate/mixed-BLOCKED rendering; strict finite JSON, exact retained 78-module fingerprint set, single-step in-process validation/atomic publication; and real retained artifact contract checks.
- Real corrected Nifty 500 single-step run, full-account metrics for baseline + three arms at 25/50 bps, machine-readable artifact/Markdown/CSVs, deterministic bootstrap, reconciliation, and explicit rejected/continuation dispositions.
- Static checks (`ruff format --check`, `ruff check`, `git diff --check`), focused and relevant suites, fresh independent exact-candidate functional/domain and security/privacy/provenance reviews, hosted Quality CI, merge, exact-tree main CI, private OCI verification/publication, closeout docs; `#561`/G09 `#332` remain OPEN, PR `#577` untouched, no closing keyword near `#561`. No private values in Git/logs/stdout/CI.

## Verification record

Pending real computation, reviews and release gates.
