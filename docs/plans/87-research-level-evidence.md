# Plan 87: Research Level & Exit Evidence v1 — Phase 1a

Status: **accepted bounded implementation contract** under [Issue #447](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/447). Owner approved starting implementation on 2026-11-29. Risk tier: R2 research-fact projection and read-only reporting.

Governing PRD: `docs/prd/2026-11-29-swing-research-rnd-and-level-exit-prd.md` ([PR #448](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/448)).

## Outcome

Expose the level facts already computed by `swing-analysis@v2` as a new standalone, versioned `research-levels@v1` report. The report is descriptive research evidence, not a target, forecast, recommendation, or order.

Phase 1a does **not** change the existing `swing-analysis@v2`, `swing-trade-brief@v1`, or `swing-trade-scan@v3` schemas. A later Phase 1b may add additive host versions for brief integration.

The capability is deliberately portfolio-agnostic. It never reads broker accounts, holdings, orders, positions or GTT rules. A GTT is one optional personal consumer of a level fact, not a product dependency or a source of truth; another user with no GTT rules must get the same general evidence.

## Scope

- New `research_levels.py` projector and canonical report identity.
- New `swing-analysis --levels` mode with:
  - `--scan-json PATH` (the retained scan page used by the analysis);
  - `--analysis-json PATH` (the verified `swing-analysis@v2` report);
  - optional `--symbol SYMBOL`;
  - `--output json|table`.
- Level fields projected from `swing-analysis@v2` member `levels` and the scan candidate's exact `current_price_inr`.
- A publication gate that rejects forbidden target/advice keys and wording in the generated report.
- Tests for available, partial, unavailable, missing-price, identity-mismatch, unknown-symbol, exact-decimal, publication-gate and no-advice cases.
- Documentation in `docs/agent-usage.md` and the existing workflow doc.

## Design

### Source binding

The mode reads exactly two retained documents:

1. the scan page (`swing-trade-scan@v3` or its retained evidence envelope);
2. the `swing-analysis@v2` report computed from that scan.

It verifies:

- the analysis report identity (`report_identity_sha256`);
- the analysis `scan_result_identity_sha256` equals the scan page's `scan.result_identity_sha256`;
- the requested symbol exists in both;
- the candidate summary current price is exact and finite.

A mismatch fails closed; no level is invented.

### `research-levels@v1`

One member document per symbol:

```json
{
  "schema": "research-levels@v1",
  "symbol": "EXAMPLE",
  "isin": "INE...",
  "exchange": "NSE",
  "as_of_session": "YYYY-MM-DD",
  "current_price_inr": "100.00",
  "atr20": "12.34",
  "atr_percent": "1.23",
  "broken_high_inr": "100.00",
  "structural_stop_inr": "90.00",
  "structural_stop_source": "POLICY_STRUCTURAL",
  "risk_per_share_inr": "10.00",
  "risk_atr": "0.81",
  "extension_atr": "0.50",
  "nearest_resistance": {
    "price_inr": "112.00",
    "distance_inr": "12.00",
    "distance_atr": "0.97",
    "kind": "SWING_HIGH",
    "touches": 3,
    "last_session": "YYYY-MM-DD"
  },
  "nearest_support": {
    "price_inr": "95.00",
    "distance_inr": "5.00",
    "distance_atr": "0.41",
    "kind": "SWING_LOW",
    "touches": 2,
    "last_session": "YYYY-MM-DD"
  },
  "resistance_levels": [],
  "support_levels": [],
  "status": "AVAILABLE",
  "limitations": [],
  "not_a_target": true,
  "analysis_identity_sha256": "...",
  "analysis_report_identity_sha256": "...",
  "scan_result_identity_sha256": "...",
  "identity_sha256": "..."
}
```

Rules:

- Decimal strings only; no floating-point arithmetic in the contract.
- `nearest_resistance`/`nearest_support` add a display `distance_inr` (`level.price - current_price` for resistance, `current_price - level.price` for support). Their `distance_atr` is the existing `levels.resistance_distance_atr`/`levels.support_distance_atr`, not a second calculation.
- `resistance_levels` and `support_levels` expose only the admitted cluster facts (`price_inr`, `kind`, `touches`, `last_session`), at most five, nearest first. They do not derive new ATR distances.
- `status` is based on the nearest sides:
  - `AVAILABLE`: both nearest sides and ATR present;
  - `PARTIAL`: one nearest side, ATR missing, or one distance unavailable;
  - `UNAVAILABLE`: no usable nearest level or no exact current price.
- `limitations` may include `NO_RESISTANCE_ABOVE_CLOSE`, `NO_SUPPORT_BELOW_CLOSE`, `ATR_UNAVAILABLE`, `CURRENT_PRICE_UNAVAILABLE`.
- `not_a_target` is always true.
- Forbidden keys/words: `target`, `reward`, `take_profit`, `recommendation`, `buy`, `sell`, `hold` are not emitted. `assert_publishable` rejects a forbidden key or an advice phrase before the report identity is minted. `not_a_target` is the only allowed key containing `target`.

### Report

`research-levels-report@v1` wraps one or more member documents:

- `source_schema`, `source_document_sha256`, `source_scan_sha256`;
- `source_report_identity_sha256`, `source_scan_result_identity_sha256`;
- `source_identity_verified`;
- `members` and count summary;
- `report_identity_sha256` over the canonical bytes excluding itself.

### CLI behavior

```bash
swing-analysis --levels \
  --scan-json /absolute/scan.json \
  --analysis-json /absolute/analysis.json \
  --output json

swing-analysis --levels \
  --scan-json /absolute/scan.json \
  --analysis-json /absolute/analysis.json \
  --symbol EXAMPLE --output table
```

- `--levels` cannot be combined with `--lifecycle` or `--research-tier`.
- `--scan-json` and `--analysis-json` must be absolute and readable.
- `--symbol` is optional; if supplied and absent from both documents, the command exits 1 with the sanitized `swing analysis unavailable: ValueError`.
- JSON output is canonical and sorted; table output is a compact display and is not the canonical evidence.
- No provider, credential, network, broker, order, GTT, or storage mutation is permitted.

## Phase boundaries

| Phase | Scope | Status |
|---|---|---|
| 1a | Standalone `research-levels@v1` report and `swing-analysis --levels` | **This Plan** |
| 1b | Additive brief v2 / scan v4 integration | Separate bounded change after 1a review |
| 2 | ~~Read-only `portfolio gtt-levels` comparison~~ | **Removed from product scope on 2026-11-29.** GTT is a personal external consumer, not product truth. The tool stays portfolio-agnostic. |
| 3 | Descriptive completed-window evaluation (10 sessions, next-open, costs) | Separate evaluation Plan |

## Non-goals

- No target price, reward multiple, profit-taking exit, recommendation, position size, or order.
- No portfolio, GTT or broker integration; no GTT mutation or broker execution. GTT comparison is not a product requirement.
- No new indicator (Fibonacci, pivots, order blocks, VCP, chart patterns).
- No change to candidate detection, safety, qualification, research tier, or Nifty 100 priority.
- No provider capture for level evidence; the mode is retained-only.
- No change to existing v1/v2/v3 schemas.

## Acceptance

1. A valid scan/analysis pair for a symbol with both nearest sides and ATR returns `status=AVAILABLE`, exact level prices, distances in INR and ATR, `not_a_target=true`, and a stable identity.
2. One-side/ATR-missing cases return `PARTIAL` with explicit limitations.
3. No-level/missing-current-price cases return `UNAVAILABLE`, not guessed values.
4. A scan/analysis identity mismatch, unknown symbol, relative path, or malformed document fails closed.
5. `assert_publishable` rejects target/advice keys and wording; generated JSON and table output contain no target/reward/advice claim.
6. Existing `swing-analysis`, `swing-analysis --research-tier`, `--lifecycle`, scan and brief tests remain green.
7. Focused tests pass; Ruff format/check, Pyright, Vulture, build and the full suite pass on the final candidate.
8. Documentation routes the question to the new report and states the no-target/no-advice boundary.

## Risks

| Risk | Mitigation |
|---|---|
| Level read as target | `not_a_target`, naming, no target keys, docs, tests |
| Floating-point drift | Decimal strings and exact arithmetic |
| Stale/mismatched scan/analysis | Identity binding and fail-closed behavior |
| Scope creep into portfolio/GTT | The capability is standalone and portfolio-agnostic; GTT is an external personal consumer |
| Data privacy | Retained evidence only; no provider/broker access |
