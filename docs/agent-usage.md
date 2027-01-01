# AI agent tool usage guide

Status: **ACTIVE USAGE GUIDE** — the single source of truth for how an AI agent
(an external assistant or harness) uses this deterministic research tool.

This guide routes every research question to the exact installed command, states
what input it needs, how to read the result, which claims the result supports,
and links the authoritative contract for full detail. The linked contracts own
the normative semantics; where this guide and a linked contract — or actual
command output — disagree, the contract/output wins. Report the discrepancy
instead of guessing.

Audience: an external AI assistant consuming this tool, and the owner or
operator assisting it. Repository mission and hard boundaries:
[architecture-freeze-v1](architecture-freeze-v1.md). This is not the
development-agent workflow; that is [AGENTS.md](../AGENTS.md) plus
[agent-workflow.md](agent-workflow.md).

**Agent entry points:** the read-only stdio **MCP server is agent-neutral** —
any MCP-compatible client (Claude Desktop, Cursor, or another agent) can
connect to it with a standard `mcpServers` configuration. OpenCode project
skills under `.opencode/skills/` (`swing-research`, `swing-scan`,
`swing-portfolio`) are an optional OpenCode convenience that routes common
questions to the commands below and points back to this guide for the full
contract map.

**MCP server:** the server exposes the same contracts as structured tools
(`research_current`, `research_run_current`, `scan`, `swing_analysis`,
`research_tier`, `levels`, `portfolio_review`, `portfolio_snapshot`). Start it
with `python -m swing_trading_ai_assistant.mcp_server` or the installed
`mcp-server` console script. The repository `opencode.jsonc` is one client
configuration example; any MCP client can use the same stdio command. It never
changes a research contract and never places orders.

**Contents**

1. [Your role](#1-your-role-research-comparison-and-portfolio-review) · [Portfolio review](#portfolio-review)
2. [Universal rules before running anything](#2-universal-rules-before-running-anything)
3. [Pick your question, then run the command](#3-pick-your-question-then-run-the-command)
4. [Capability reference](#4-capability-reference)
5. [Version labels are not one axis](#5-version-labels-are-not-one-axis)
6. [When a command does not return facts](#6-when-a-command-does-not-return-facts)
7. [Operator, capture and internal commands](#7-operator-capture-and-internal-commands)
8. [Documentation index](#8-documentation-index)
9. [Known documentation conflicts and follow-ups](#9-known-documentation-conflicts-and-follow-ups)
10. [Keeping this guide current](#10-keeping-this-guide-current)

## 1. Your role: research, comparison and portfolio review

The deterministic layer (this repository) owns anything a machine can establish
exactly: retained market-data evidence and its provenance, completeness and
admissibility checks, arithmetic (price change, relative strength, volume
ratios, loss math), timestamps and source identities, safety/circuit gates, and
the explicit decision vocabulary (`OBSERVED`, `READY`, `MATCH`, `UNKNOWN`,
`NO_TRADE`, `INSUFFICIENT_EVIDENCE`, `RESEARCH_CANDIDATE`, ...).

You (the external AI assistant) own the explanation and comparison of the
structured facts the tool returns. You must never:

- read candle files, provider payloads, or retained raw market data and derive
  your own facts from them;
- compute indicators, structure levels, ratios, or dates from raw bars;
- invent, estimate or backfill a fact the tool did not return;
- turn a non-result (`UNKNOWN`, `NO_TRADE`, `NOT_READY`,
  `INSUFFICIENT_EVIDENCE`, `UNAVAILABLE`) into a positive claim;
- place orders, set discretionary targets or turn a research result into
  investment advice. Attribute any reported ranking or performance figure to
  the exact tool output, universe, period and cost assumptions.

The standard scanner produces research evidence. The separate portfolio
workflow can model position sizes when its checks pass. Neither executes trades.
Portfolio review and record reads are read-only. They cover holdings,
positions, the order book, the trade book, and GTT rules fetched live from an
explicitly registered broker account through read-only APIs. They are
point-in-time broker snapshots, not stored position history, and are not
long-term portfolio advice. No order, position-conversion, or GTT mutation
surface exists.

### Portfolio review

Resuming [#561](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/561)
without the original chat? Start with the [decision handoff](prd/2026-12-15-long-horizon-swing-research-prd.md#decision-handoff-for-issue-561)
and [rotation examples](prd/2026-12-21-rotation4-portfolio-readiness.md#rotation-examples).

For “review my portfolio today”, do the following in order. Use the
[project responsibilities](mandatory-agent-instructions.md#research-and-portfolio-review-responsibilities)
and [portfolio evidence contract](prd/2026-12-20-verified-portfolio-quantities.md).
A public request for candidates alone stays on the public scan path.

1. **Identify the request.** Record request time in IST, market state, latest
   completed session, actual universe and policy version. Distinguish the
   scheduled Rank-First Daily paper control from Selective Sizing research.
   If the requested profile is unavailable, say so. Never silently substitute
   a different profile or use a representative cash split as its result.
2. **Refresh evidence.** For the private Rank-First path use the
   [current request procedure](../research/rotation_challenger/broker_context.md#current-request)
   in an authorized private terminal. Follow its account and ledger requirements.
   After the close use that session’s verified ranking. A missing new scan is
   pending. On a holiday use the last completed session. During trading retain
   the completed ranking, expire prior quantities and check fresh eligible
   quotes. Label missing quotes. A price refresh does not create an intraday scan.
3. **Compare the full account.** Retrieve the previous verified review and
   actual fills where available. Check each holding, including off-list names,
   and explain what changed in its original rationale. If history is missing,
   state that limitation. Investigate relevant announcements, market conditions
   and risks using dated, permitted sources. Separate external context from the
   policy inputs. A news story cannot clear a corporate-action check.
4. **Check affordability.** Reconcile settled cash, holdings, orders, GTT
   instructions and pending activity. Show externally managed positions
   separately while counting commitments and issuer overlap. Use the verified
   active allocation, exposure, liquidity and fees. A second request on the
   same session does not advance the rotation. If reconciliation fails, keep
   reporting reliable facts and list the missing evidence.
5. **Report the result.** Lead with changes since the previous verified review.
   For each holding and candidate show ownership, current shares, policy result,
   modeled change, resulting shares, price basis, expiry and reason where
   supported. Distinguish entry, addition, hold, trim and exit. Unknown is
   neither a hold nor 0 shares. Separate reserved cash from actual fills.
   Preserve the detailed evidence required below. End with exceptions requiring
   owner input. Keep private details in the authorized private view.
6. **Follow up.** On the next request, reconcile proposals against confirmed
   activity. Use existing authorized records for continuity. If no record or
   monitoring job exists, disclose the gap. For repeated problems, propose a
   separate test against the frozen control with matched periods, costs,
   drawdown, turnover, utilization and out-of-sample checks. Record negative
   findings too. No automatic retraining, promotion or policy edits.

**Worked example.** Assume 4 allocations were fully invested over 4 sessions.
On session 5 a fresh shortlist includes 3 new names. Review the whole account
for risk and allocation 1 for routine rotation. Report which names qualify
and which can be funded. With no eligible cash, no new purchase is funded.
A planned sale cannot pay for a purchase at the same opening. At a later
eligible review recheck both the cash and the ranking. Comparing replacements
across all 4 allocations is a separate research experiment.

#### Private 4-session Selective Sizing review commands

The research module [rotation4_readiness.py](../research/rotation_challenger/rotation4_readiness.py)
implements the requested four-session review privately and read-only; its
contract is [the readiness PRD](prd/2026-12-21-rotation4-portfolio-readiness.md).
Run it from the repository root in a private terminal with the registered
account credentials injected through the documented route (for example
`doppler run --project swing-trading --config dev -- ...`). Never put private
holdings, balances or credentials on the command line, in chat, in Git or in
CI logs. Commands write private artifacts only inside the validated private
cache (`~/.cache/swing-trading-ai-assistant/tmp` or `$XDG_CACHE_HOME/...`),
mode `0600`, and omit private values from their stdout summary.

```bash
# One-time opening inventory proposal: reads the registered account snapshot,
# binds the session/snapshot/receipts and preserves existing manual holdings as
# externally managed when explicitly requested.
PYTHONPATH=".:research/rotation_challenger:src" .venv/bin/python -m research.rotation_challenger.rotation4_readiness \
  opening-proposal --all-holdings-external \
  --output ~/.cache/swing-trading-ai-assistant/tmp/rotation4-readiness/opening-proposal.json

# Explicit owner confirmation once the proposal is AWAITING_OWNER_CONFIRMATION.
PYTHONPATH=".:research/rotation_challenger:src" .venv/bin/python -m research.rotation_challenger.rotation4_readiness \
  initialize-ledger --proposal PRIVATE_PROPOSAL_JSON --proposal-digest DIGEST \
  --confirmed-by OWNER --reference REFERENCE --confirm

# Real read-only on-demand review. Without a confirmed ledger it still reads
# the account and retained ranking/evidence, performs the independent second
# read, and returns an explicit BLOCKED report with OPENING_LEDGER_MISSING.
# Optional --funds-evidence FILE supplies owner-documented dated cash/payout
# semantics (see below); --data-root defaults to ~/SwingTradingAIAssistantData.
PYTHONPATH=".:research/rotation_challenger:src" .venv/bin/python -m research.rotation_challenger.rotation4_readiness \
  review --output ~/.cache/swing-trading-ai-assistant/tmp/rotation4-readiness/review-private
```

- `review` requires exactly one registered `ANGEL_ONE` account when using real
  I/O, verifies the latest verified completed-session ranked watchlist and
  closing marks, retains positive-only corporate-action warnings, derives
  liquidity from the replayed 20-session reference, uses cost-matched
  252-return reference histories when retained (otherwise reports
  `REFERENCE_HISTORY_INSUFFICIENT`), fetches public shortlist quotes only in a
  verified OPEN session with a verified calendar (never sending private holding
  symbols to the quote provider), and rereads account and evidence
  independently before showing results. It never places or changes orders/GTTs
  and never writes an order file.
- Reports, proposals and default review directories are written atomically
  (`0600` files, `0700` owner-only directories) only inside the validated
  private cache; symlinks in the cache root or any output/intermediate path are
  rejected without following or changing outside targets. `initialize-ledger`
  and `review --record` write only the explicit owner-private ledger path
  (default `DATA_ROOT/rotation4-readiness/ledger.json`; mode `0600`, owner-only
  parent, outside Git worktrees). Stdout summaries contain only status, review
  id, blockers and market/ranking state, never private holdings, balances,
  counts, identifiers or raw error details; `statement-review` without
  `--output` prints its explicit stale-result JSON.
- **Scheduled after-close review:** `swing-daily-scan.service` runs the verified
  Rotation-4 review read-only after the scan/ledger pass with
  `SWING_ROTATION4_REVIEW=1`, `--owner-attestation` rendered from
  `SWING_OWNER_ATTESTATION` (default private cache path
  `~/.cache/swing-trading-ai-assistant/tmp/private/rotation4-owner-attestation.json`),
  optional `SWING_ROTATION4_ADMIT_RECOVERED_REFERENCE=1`, and
  `--ledger DATA_ROOT/rotation4-readiness/ledger.json`; it never passes
  `--record`. The runner seals only the ranked watchlist, runs
  `scripts/check_rotation4_daily_review.py` before publishing the sanitized
  `daily-scan/rotation4-review-<date>.json` pointer, and keeps the private
  report in the readiness cache. The retired `SWING_DAILY_PAPER` mode and
  `daily_delivery_simulation.sh` fail closed (`78`); the premarket wrapper is
  factual only. See [the scheduled review PRD](prd/2026-12-25-daily-scan-rotation4-review.md).
- Optional `--funds-evidence PRIVATE_JSON` (owner-private mode `0600`, data root
  and cache rules) supplies the same-account dated broker record within seven
  days of the observation. The adapter now parses every documented SmartAPI
  `getRMS` field (`net`, `availablecash`, `availableintradaypayin`,
  `availablelimitmargin`, `collateral`, `m2munrealized`, `m2mrealized`,
  `utiliseddebits`, `utilisedspan`, `utilisedoptionpremium`,
  `utilisedholdingsales`, `utilisedexposure`, `utilisedturnover`,
  `utilisedpayout`) with explicit `PRESENT`/`MISSING`/`NULL`/`BLANK`/`INVALID`
  states; missing fields are never treated as zero. Headline buying power
  remains `min(availablecash, net)`; withdrawable balance is not exposed by
  `getRMS` and comes only from the dated record. Schema
  `rotation4-funds-evidence@v2` is the minimal current record: `account_id`,
  `statement_reference`, `statement_date`, `withdrawable_paise`, the four
  non-RMS `components_paise` (`unsettled_credit_paise`, `blocked_paise`,
  `reservation_paise`, `borrowed_paise`), `component_inclusion` dispositions
  (`NEITHER`/`HEADLINE`/`WITHDRAWABLE`/`BOTH`, only for current nonzero
  components), `rms_component_amounts_paise` attesting the exact nonzero
  integer paise amount for every broker-sourced component given a disposition
  (including payout), and `payout_status`/`payout_resolved`/`payout_reference`.
  Broker-sourced amounts are read from RMS and must match the attested amount;
  entries for zero or unknown components are rejected, and a changed broker
  amount requires refreshed dated evidence. Schema
  `rotation4-funds-evidence@v1` remains readable but fails closed for missing
  withdrawable evidence and unproven dispositions. Without sufficient evidence,
  blocked results carry exact field-level causes, `WITHDRAWABLE_EVIDENCE_MISSING`,
  `RMS_FIELD_*`, `FUNDS_COMPONENT_INCLUSION_UNVERIFIED_*`,
  `FUNDS_COMPONENT_AMOUNT_UNVERIFIED_*`, `PAYOUT_AMBIGUOUS`,
  `PAYOUT_EVIDENCE_CONFLICT` and minimum dated-evidence checklist entries;
  provider failures, stale/future/mismatched evidence and usable-cash failures
  also appear as blocked checklist entries. The file cannot override a provider
  failure or the broker's available/net ceiling.
- **Statement-binding mode (Phase 1.2):** `review` and `opening-proposal` also
  accept `--funds-statement FILE` (dated statement extract) and/or `--rms-capture
  FILE` (dated `getRMS` capture) instead of `--funds-evidence` (combining them is
  rejected with `FUNDS_EVIDENCE_SOURCE_CONFLICT`). Both files must be owner-private
  `0600` regular files with no symlinks/hardlinks and size <= 2 MB. The binder reads
  them on every initial review read and every independent recheck, binds verified
  fields into the **same unchanged `rotation4-funds-evidence@v2` validation**, and
  never writes partial values to the ledger or bypasses `verify_delivery_cash`.
  - `--funds-statement` is `rotation4-funds-statement@v1`, a **project-versioned
    extract format** (not a parser for undocumented Angel One CSV/PDF layouts) in
    either JSON or strict one-row CSV with exact headers in this order:
    `schema,account_id,client_code,statement_reference,statement_date,amount_unit,withdrawable,unsettled_credit,blocked,reservation,borrowed,component_inclusion,payout_status,payout_resolved,payout_reference`.
    `amount_unit` is `INR` (decimal strings like `"1000.50"` with up to 2 decimals,
    no signs/commas/exponents) or `PAISE` (nonnegative integers/integer strings).
    **Blank/`""`/`null` in an amount field means unknown (missing evidence), never
    zero; zero requires an explicit `0` or `"0.00"`.** `component_inclusion` is a
    JSON object or CSV `name=VALUE;name=VALUE` list of `NEITHER`/`HEADLINE`/
    `WITHDRAWABLE`/`BOTH` only for positive components. `payout_status` must be
    explicitly `NONE`/`PENDING`/`COMPLETED`/`CANCELLED` (never assumed from
    `utilisedpayout`), `payout_resolved` JSON `true`/`false` or CSV `"true"`/`"false"`,
    and `payout_reference` is a string or `null`/`""` under existing v2 rules.
  - `--rms-capture` is `rotation4-rms-capture@v1` JSON with exact keys `schema`,
    `account_id`, `client_code` (nullable), `retrieved_at` (timezone-aware ISO),
    and `response` (the saved SmartAPI `getRMS` response body with `status: true`
    and `data` containing all 14 documented fields). To wrap a saved raw `getRMS`
    JSON response offline (no broker call), run:
    `... rotation4_readiness pack-rms-capture --input RAW_0600_JSON --account-id LOCAL_ID --retrieved-at ISO_OFFSET --output CACHE_DIR/capture.json`
    (`--client-code` optional). It writes the capture atomically `0600` inside the
    validated private cache and prints only `{"status": "PACKED", "output": ...}`.
  - What is automated vs still required: documented `getRMS` supplies all 14 field
    amounts/states (the binder takes `rms_component_amounts_paise` from the **dated
    capture**, never from the live review snapshot, and existing v2 still checks
    live RMS equality on each read/recheck). `getProfile` and holdings/positions/
    orders/trades/GTT endpoints supply identity/activity facts only — they do not
    prove settled cash, non-RMS rupee amounts, withdrawable balance or payout
    semantics, and no live `getProfile` allowlist entry was added. `withdrawable`,
    the four non-RMS cash amounts (when nonzero/unproven, and explicit zero when
    proven absent), `payout_status`/`payout_resolved`/`payout_reference` and
    inclusion dispositions for every positive component still come from a dated
    broker statement/record plus owner attestation.
  - Incomplete, stale (>7 days), future, wrong-account, client-code-mismatched or
    conflicting inputs return `BLOCKED` reports/proposals with null `usable_paise`
    and one `statement_binding` checklist entry covering every binder error code:
    JSON includes `cause` and structured `unresolved_inputs` (each item with its
    own `code` and `minimum_evidence`), while text reports render `cause` plus the
    combined per-code `minimum_evidence` lines. Cash metadata rows
    (`withdrawable_balance`, `payout_semantics`, `funds_semantics`,
    `evidence_binding`) are never `PASS` after failed binding. Value-level errors
    (bad amounts, payout combinations or `component_inclusion` value grammar in
    JSON or CSV) go through `evidence_errors` into that report; structural
    container errors (unsafe mode/symlink/`..` paths, duplicate JSON keys, wrong
    `schema`, CSV header/row structure errors) exit `2` with a sanitized code
    before broker read. Stdout only carries the error-code strings in `blockers`
    (never balances, statement labels or client codes). If both flags are not
    supplied together, the missing one is named explicitly. Edits, byte-only
    changes, deletion, mode changes or symlink replacement of either file between
    reads invalidate cash at recheck.
  - All Phase 1.2 proof is from sanitized synthetic fixtures and public docs.
    Verification against a **real dated account statement**, real GTT/payout status
    and all other #561 external blockers remain open; no real statement was read.
- **Ownership separation and dedicated transition (Phase 1.3):**
  - `reconcile-external-trade` attributes one external manual fill from fresh
    read-only broker snapshot evidence into **external lots only** (never
    strategy lots, allocation cash, reservations or strategy `orders`):

    ```bash
    PYTHONPATH=".:research/rotation_challenger:src" .venv/bin/python -m research.rotation_challenger.rotation4_readiness \
      reconcile-external-trade --ledger LEDGER_JSON \
      --trade-id BROKER_TRADE_ID --source-receipt PRIVATE_RECEIPT \
      [--isin INE...] [--session YYYY-MM-DD] [--requested-at ISO_OFFSET]
    ```

    `--ledger` defaults to `DATA_ROOT/rotation4-readiness/ledger.json` and
    `--data-root` to `~/SwingTradingAIAssistantData`. It loads a replay-verified
    (`load_ledger` `REPLAY_MATCH`) owner-private `0600` ledger outside Git, reads
    one fresh read-only snapshot through the registered adapter (matching the
    ledger's `account_id`), and saves atomically `0600` **only** when a new event
    is applied. Success prints only `{"status": "EXTERNAL_ACTIVITY_APPLIED"}` or
    `{"status": "DUPLICATE_EXTERNAL_EVENT_IGNORED"}` (exit `0`); failures exit `2`
    with `{"status": "BLOCKED", "error": "CODE"}` and never print trade/order IDs,
    symbols, quantities, amounts, receipts or paths on stdout. Private ledger
    writes never occur on failure or on an ignored duplicate (file bytes are
    unchanged on duplicate).
  - Evidence rules: the snapshot must be same-account (`returned_account_ids`
    all equal), `observed_at` on the request's IST date and not in the future,
    `trades` and `orders` sections `OK` with complete pagination, no limitations
    and mapping rows. The matched trade row must be unique, NSE, `BUY`/`SELL`,
    positive integer `quantity`/`price_paise`, non-blank `order_id`, with a
    non-future broker `reported_at` (`session` defaults to its IST day and must
    match `--session` when given). Exactly one order row must match by
    `order_id`/`trade_order_id` plus `symbol`/`side`/`NSE`, be in a terminal order
    state, have non-future `reported_at` with calendar day <= trade session day
    (prior-evening AMO orders pass; orders dated after the trade day fail), and
    match `symbol_token` and `product_type` exactly. ISIN comes from the unique
    holding ISIN for that symbol when `--isin` is omitted (`EXTERNAL_TRADE_ISIN_REQUIRED`
    otherwise) or must match the unique holding ISIN when holdings exist.
    Cumulative shares already recorded for the related order IDs across both
    strategy `processed_fills` and `external_events` plus this fill must not
    exceed either order `quantity` or `filled_quantity`
    (`EXTERNAL_TRADE_EXCEEDS_ORDER`). Representative error codes:
    `EXTERNAL_TRADE_ACCOUNT_MISMATCH`, `EXTERNAL_TRADE_SNAPSHOT_INVALID`,
    `EXTERNAL_TRADE_SNAPSHOT_MISMATCH`, `EXTERNAL_TRADE_EVIDENCE_INVALID`,
    `EXTERNAL_TRADE_TIMESTAMP_MISSING`, `EXTERNAL_TRADE_SESSION_MISMATCH`,
    `EXTERNAL_TRADE_ORDER_MISMATCH`, `EXTERNAL_TRADE_EXCEEDS_ORDER`.
  - Lot/ownership boundaries and atomicity: one shared pure lot helper serves
    live apply, external reconcile and `replay_ledger`. External `BUY` appends a
    new `external:<trade_id>` lot and external `SELL` consumes **only** external
    lots of the same `(symbol, isin)` in ascending `lot_id` order
    (`EXTERNAL_SELL_EXCEEDS_EXTERNAL_HOLDINGS` otherwise). `lot_id`s must be
    non-blank strings and unique across both strategy and external lots
    (`EXTERNAL_LOT_ID_CONFLICT`, `LOT_ID_CONFLICT`); `reconcile_fill` likewise
    rejects blank/non-string `lot_id` (`INVALID_FILL_LOT_ID`) and duplicate
    `lot_id` before mutating. A broker `trade_id` belongs exclusively to either
    strategy or external: external reconcile checks strategy `processed_fills`
    and `reconcile_manual_strategy_trade` checks external `trade_id`s, both
    raising `TRADE_OWNERSHIP_CONFLICT`. `replay_ledger` rejects duplicate
    external trade IDs, strategy/external trade ownership overlap, lot-ID
    conflicts, `account_mode`/`transition_from` mismatch and tampered
    `pending_external_markers` (`LEDGER_REPLAY_MISMATCH` on load). Candidate
    state passes `_ledger_validate` and `replay_ledger` before commit, and
    `reconcile_and_save_external_trade` saves with compare-and-swap under the
    ledger lock: if another writer changed the ledger during the broker read it
    raises `LEDGER_CONCURRENT_MODIFICATION` without touching the newer file
    (retry the command against fresh state). Exact idempotent retries return
    `DUPLICATE_EXTERNAL_EVENT_IGNORED` without rewriting; reusing a `trade_id`
    with a different `source_receipt` (or other derived-record change such as `isin`)
    raises `DUPLICATE_EXTERNAL_EVENT_CONFLICT` (`--session` differing from the
    trade day fails earlier with `EXTERNAL_TRADE_SESSION_MISMATCH`).
  - Review trade classification and shared-account cash honesty: review JSON
    `manual_activity` and the private text report section
    `## Manual vs strategy trade classification` (rendered when classified
    rows exist) label every row in `snapshot.trades` as `STRATEGY`, `EXTERNAL`,
    `PRE_OPENING` (trade day before `opening_session`), `UNATTRIBUTED` or
    `CONFLICT`, alongside `account_mode` (`SHARED` default, `DEDICATED` on a
    dedicated ledger). Any `UNATTRIBUTED` row adds fixed blocker
    `UNRECONCILED_MANUAL_TRADES_PRESENT` and any strategy/external trade-ID
    overlap adds `TRADE_OWNERSHIP_CONFLICT`; both block quantities and leave
    `manual_entry_table` empty while appearing only as code names on stdout.
    Reconciling an unattributed external trade removes
    `UNRECONCILED_MANUAL_TRADES_PRESENT` for that trade ID without clearing
    independent blockers. On a `SHARED` account, external manual cash flows
    that make whole-account usable cash differ from strategy book cash still
    produce `LEDGER_CASH_MISMATCH` — Rotation-4 never spends or guesses owner's
    external cash, and dedicated-account transition is the clean separation
    path. External-only symbols never receive strategy quantities or enter
    `manual_entry_table`; external GTTs stay `managed_by: "EXTERNAL"`. Because
    `reconcile-external-trade` reads current-day trade book evidence, run it on
    the trade's session day, and initialize opening inventory before starting
    session manual trades: fills already baked into confirmed opening holdings
    must not be re-added as incremental external lots (that double-counts
    shares and blocks on `LEDGER_BROKER_MISMATCH`).
  - Dedicated account mode (`opening-proposal --account-mode DEDICATED`, default
    `SHARED` omits the field and produces byte-identical legacy proposals):
    `--all-holdings-external` with `DEDICATED` exits `2` before data-root or
    broker access with `{"status": "BLOCKED", "error": "DEDICATED_ALL_HOLDINGS_EXTERNAL_FORBIDDEN"}`.
    Every settled target holding must be explicitly in `--assignments`
    `strategy_assignments` (`AMBIGUOUS_OPENING_HOLDINGS` on mismatch);
    non-empty `external_holdings` (`DEDICATED_EXTERNAL_HOLDINGS_PRESENT` in
    proposal, `DEDICATED_EXTERNAL_HOLDINGS_INVALID` on confirmation),
    non-empty `external_gtts` assignments (`DEDICATED_EXTERNAL_GTT_PRESENT`)
    and active/unknown-status target GTTs (`DEDICATED_ACTIVE_GTT_PRESENT`)
    block the proposal. Opening budget still uses 100% verified usable target
    cash split by unchanged `split_opening_cash` across `(0, 5, 10, 15)` and
    still requires explicit owner confirmation. On a `DEDICATED` ledger,
    `reconcile-external-trade` fails with `EXTERNAL_TRADE_ON_DEDICATED_ACCOUNT`.
  - Transition from an existing ledger:
    `opening-proposal --account-mode DEDICATED --transition-from-ledger SOURCE_LEDGER_JSON --output TARGET_PROPOSAL_JSON`
    (note `opening-proposal` exits `0` even for a `BLOCKED` proposal — always
    check stdout `status` and `blockers`; a proposal file is written only
    when `--output` is passed (`output` in stdout is `null` otherwise), so
    pass `--output TARGET_PROPOSAL_JSON` to save the `0600` JSON file needed
    by `initialize-ledger`). The source ledger must first pass `load_ledger`
    (`REPLAY_MATCH`) and source byte/provenance verification before target
    broker I/O; clean-source gates are then evaluated into the proposal
    after reading the target account (needed for target account ID): no
    non-terminal simulated orders (`TRANSITION_SOURCE_OPEN_ORDERS`), no open
    reservations (`TRANSITION_SOURCE_RESERVATIONS_OPEN`), no unsettled allocation
    cash, `pending_sales` or unsettled strategy shares
    (`TRANSITION_SOURCE_UNSETTLED_STATE`), no `pending_external_markers`
    (tamper-evident in replay; gate `TRANSITION_SOURCE_UNRESOLVED_MARKERS` is
    defense-in-depth) and distinct target account
    (`TRANSITION_SOURCE_ACCOUNT_SAME`). `transition_from` records
    `source_account_id`, `source_opening_session`, exact source file SHA-256
    (`source_ledger_sha256`) and `source_proposal_digest` inside
    `proposal_digest`, `Confirmation` digest and target replay equality.
    `run_opening_proposal` never modifies the source file. Confirm into a
    **new** target ledger path with `initialize-ledger --proposal TARGET_PROPOSAL_JSON
    --proposal-digest TARGET_DIGEST --ledger NEW_TARGET_LEDGER_JSON --confirmed-by OWNER
    --reference REF --confirm` (existing target path fails `LEDGER_ALREADY_EXISTS`;
    never pass the source path as target), then pass `--ledger NEW_TARGET_LEDGER_JSON`
    to `review`. Source positions not transferred to the target account are
    outside target ledger scope and are never auto-copied. Full GTT status,
    cancellation, commitment cash, pending order and settlement lifecycle
    reconciliation remain **Phase 1.4** scope. All Phase 1.3 proof is from
    sanitized synthetic fixtures; real ledger initialization, real account
    reads and any real transition are external owner actions under #561 and
    Phase 1.8, not performed by this milestone.
- **GTT, pending-order, settlement and ambiguous-fill reconciliation (Phase 1.4):**
  - All Phase 1.4 commands are strictly read-only at the broker (`ALLOWED_URLS` and
    adapter unchanged; no order/GTT placement, modification or cancellation).
    Standing boundaries: blank status or absence from a list/filter never proves
    GTT cancellation; order status or `filled_quantity` never creates fills;
    settlement is never assumed from a calendar day passing alone and default `0`
    `unsettled_credit_paise` never proves unsettled sale cash cleared. Persistent
    ledger updates happen only through explicit commands below (never inside
    `review` or `reconcile_ledger_to_snapshot`, which never mutate the ledger).
    Every persistent write validates candidate state with `_ledger_validate` and
    `replay_ledger` (`REPLAY_MATCH`) before commit and saves via compare-and-swap
    (`save_ledger(..., expected_digest=...)`) under the ledger lock. If another
    writer updated the ledger during the read it fails `LEDGER_CONCURRENT_MODIFICATION`
    without touching the newer file (retry the command). Failures and no-op/duplicate
    runs never mutate the ledger or rewrite the file. Success stdout is only
    `{"status": "..."}` (exit `0`); failures exit `2` with
    `{"status": "BLOCKED", "error": "CODE"}` and never print trade/order/GTT IDs,
    symbols, ISINs, amounts, quantities, receipts or paths.
  - Private review additions (only in `0600` JSON/TXT report files inside `0700`
    private cache directories; `review` stdout summary unchanged):
    - `gtt_reconciliation`: per-rule classification (`MATCHED`, `STATUS_CHANGE`,
      `UNRECORDED_ACTIVE`, `UNRECORDED_TERMINAL`, `MISSING_FROM_BROKER`,
      `BROKER_SECTION_UNVERIFIED`, `UNVERIFIED_STATUS`, `COMMITMENT_MISMATCH`,
      `OCO_OR_LINKED_UNRESOLVED`, `TERMINAL_RESURRECTION`, `STATUS_TRANSITION_UNVERIFIED`,
      `DUPLICATE_RULE_ID`),
      `locked_sell_shares_by_symbol` (single-leg active SELL GTT quantities only),
      `external_shares_by_symbol` and `buy_gtt_commitments` (`price_paise` and
      `gross_paise` are `null` when price is missing — never `0`). Blockers:
      `GTT_SYNC_REQUIRED`, `GTT_COMMITMENT_MISMATCH`, `GTT_TERMINAL_RESURRECTION`,
      `GTT_STATUS_UNVERIFIED` (alongside existing `GTT_STATUS_UNAVAILABLE`/
      `GTT_STATUS_UNKNOWN`), `GTT_STATUS_TRANSITION_UNVERIFIED`,
      `DUPLICATE_GTT_RULE_ID`, `GTT_OCO_COMMITMENT_UNRESOLVED` (active `gtt_type`
      other than `SINGLE`, e.g. `OCO` linked legs — legs are never summed as if
      independent and never auto-synced until linked legs are resolved),
      `GTT_MISSING_FROM_BROKER_LIST` (absence from a complete `FORALL` list still
      blocks rather than clearing), `GTT_TRIGGER_CHILD_ORDER_UNRESOLVED` (a
      `TRIGGERED` GTT must link to exactly one child order in a complete broker
      order book by `parent_order_id` (orders carrying a different non-blank
      `parent_order_id` are never matched by `variety` fallback) or, only when
      `parent_order_id` is blank/absent, by `variety="GTT"` + symbol/side, with
      matching `quantity` or positive `disclosed_quantity`), and
      `GTT_COMMITMENT_EXCEEDS_EXTERNAL_SHARES` (single-leg active SELL GTT lock
      exceeds external shares). Active BUY GTTs still keep `CONTINGENT_CASH` and
      never reduce verified cash.
    - `order_reconciliation`: applies **only** to real manual strategy orders
      (`origin == "manual_strategy_trade"`, statuses `ACKNOWLEDGED`/`UNKNOWN`/
      `PARTIALLY_FILLED`). Internal paper-simulation orders (`origin == "simulated"`)
      are counted only in `skipped_simulated_open_count` and never matched to the
      broker book. Blockers: `PENDING_ORDER_SNAPSHOT_INVALID`,
      `PENDING_ORDER_NOT_IN_BROKER_BOOK`, `AMBIGUOUS_PENDING_ORDER`,
      `PENDING_ORDER_MISMATCH`, `PENDING_ORDER_EVIDENCE_INVALID`,
      `PENDING_ORDER_UNRECONCILED_FILLS` (broker `filled_quantity` differs from
      ledger reconciled `filled_shares`), `PENDING_ORDER_STATUS_UNVERIFIED` and
      `PENDING_ORDER_SYNC_REQUIRED`. Terminal `CANCELLED`/`REJECTED`/`EXPIRED`
      broker rows with residual unfilled `pending_quantity > 0` no longer trip
      `OPEN_ORDER`; genuinely open (`OPEN`/`ACKNOWLEDGED` etc.) and contradictory
      `COMPLETE`/`FILLED` rows with `pending_quantity > 0` still do.
    - `settlement_reconciliation`: per-symbol ledger strategy/external/settled/
      unsettled shares vs broker `settled_shares`/`unsettled_shares`,
      `settled_headroom_shares`, `pending_sale_items`, and blocker
      `LEDGER_SETTLED_SHARES_EXCEED_BROKER` when ledger settled shares exceed
      broker settled shares for a symbol.
    - `unresolved_activity`: `ambiguous_fills` (every `UNATTRIBUTED` and `CONFLICT`
      trade row with fixed `resolution_paths` naming `reconcile-external-trade`,
      `reconcile-strategy-trade` and dated broker confirmation) plus unresolved
      order/GTT/pending-sale/unsettled-share counts. Text renders the GTT
    reconciliation (`## GTT reconciliation`), pending order reconciliation
    (`## Pending real strategy order reconciliation`) and unresolved/ambiguous
    fill sections (`## Unresolved activity and ambiguous fills`) only when
    relevant non-empty data exists.
  - Explicit CLI sync and reconcile commands (`--ledger` defaults to
    `DATA_ROOT/rotation4-readiness/ledger.json` and `--data-root` defaults to
    `~/SwingTradingAIAssistantData`):

```bash
# 1. Sync safe external GTT statuses and register new active external GTTs (SHARED)
PYTHONPATH=".:research/rotation_challenger:src" .venv/bin/python -m research.rotation_challenger.rotation4_readiness \
  sync-external-gtts --ledger LEDGER_JSON --source-receipt PRIVATE_RECEIPT \
  [--rule-id GTT_RULE_ID] [--requested-at ISO_OFFSET]

# 2. Sync real strategy order status after all fills are reconciled
PYTHONPATH=".:research/rotation_challenger:src" .venv/bin/python -m research.rotation_challenger.rotation4_readiness \
  reconcile-order-status --ledger LEDGER_JSON --source-receipt PRIVATE_RECEIPT \
  [--order-id ORDER_ID] [--requested-at ISO_OFFSET]

# 3. Attribute a strategy trade explicitly from snapshot evidence
PYTHONPATH=".:research/rotation_challenger:src" .venv/bin/python -m research.rotation_challenger.rotation4_readiness \
  reconcile-strategy-trade --ledger LEDGER_JSON --trade-id TRADE_ID \
  --order-id ORDER_ID --symbol SYMBOL --side BUY --quantity 5 \
  --price-paise 20000 --allocation 0 --isin INE... \
  --net-cash-paise 100200 --source-receipt PRIVATE_RECEIPT \
  [--session YYYY-MM-DD] [--exchange NSE] [--requested-at ISO_OFFSET]

# 4a. Apply dated T+1 settlement evidence (offline — no broker read)
PYTHONPATH=".:research/rotation_challenger:src" .venv/bin/python -m research.rotation_challenger.rotation4_readiness \
  reconcile-settlement --ledger LEDGER_JSON \
  --settlement-evidence PRIVATE_0600_SETTLEMENT_JSON [--requested-at ISO_OFFSET]

# 4b. Release buy shares only from fresh broker holdings snapshot (never sale cash)
PYTHONPATH=".:research/rotation_challenger:src" .venv/bin/python -m research.rotation_challenger.rotation4_readiness \
  reconcile-settlement --ledger LEDGER_JSON \
  --from-snapshot [--symbol SYMBOL] [--requested-at ISO_OFFSET]
```

  - `sync-external-gtts` applies only `NEW` → terminal (`CANCELLED`/`CANCELED`/
    `TRIGGERED`/`EXPIRED`) status changes where `symbol`/`side`/`quantity` match
    between ledger and a clean `OK` complete GTT section (`limitation`/
    `limitations` empty, same IST day `observed_at`, non-decreasing vs prior sync
    events), plus registration of newly observed `NEW` external GTTs on `SHARED`
    (`managed_by: "EXTERNAL"`). Never applies OCO/unknown types, commitment
    mismatches, blank/unknown statuses, terminal resurrection or unreadable
    sections (`GTT_SYNC_SNAPSHOT_INVALID`, `GTT_SYNC_ACCOUNT_MISMATCH`,
    `GTT_SYNC_TIME_REGRESSION`, `GTT_RULE_NOT_FOUND`). Duplicate broker GTT
    `rule_id`s in the snapshot fail closed everywhere: `verify_snapshot` adds
    `DUPLICATE_GTT_RULE_ID` (`BLOCKED` and `open_orders_and_gtt` checklist
    `BLOCKED`), review `gtt_reconciliation` classifies those rules
    `DUPLICATE_RULE_ID` (`sync_eligible=False`, excluded from SELL lock and buy
    commitment sums, `DUPLICATE_GTT_RULE_ID` blocker) and `sync-external-gtts`
    refuses with exit `2` error code `DUPLICATE_GTT_RULE_ID` without touching the
    ledger — never picking first/last duplicate or applying status changes. On `DEDICATED`, new active
    GTT registration is skipped unless explicitly requested in `--rule-id`
    (`EXTERNAL_GTT_ON_DEDICATED_ACCOUNT`). Synced state replays from opening
    `proposal["external_gtts"]` via optional `external_gtt_events` (exact 8-key
    events with 6-key `gtt`, canonical SHA-256 digest, deterministic unique
    `event_id`, non-decreasing `observed_at`; event `digest` is canonical
    SHA-256 over all non-digest fields including `event_id`) shared by live apply
    and `replay_ledger` — legacy ledgers without `external_gtt_events` have
    unchanged keys and replay. Stdout status: `EXTERNAL_GTT_SYNC_APPLIED` or
    `GTT_SYNC_NO_CHANGES`. `GTT_SYNC_NO_CHANGES` is returned whenever nothing new
    was applied (exact retry after already-synced state, or a requested rule that
    is not eligible such as `COMMITMENT_MISMATCH` or OCO) and never rewrites the
    file or bumps `revision`; check private review `gtt_reconciliation` for the
    exact per-rule classification/reason. `sync-external-gtts` records GTT state only: a `TRIGGERED` GTT
    still blocks via `GTT_TRIGGER_CHILD_ORDER_UNRESOLVED` until its child order
    is uniquely linked and any child fills are reconciled by `trade_id`.
  - `reconcile-order-status` syncs order status only when a unique broker order
    row (`order_id`/`trade_order_id`) matches `symbol`/`side`/`quantity` and
    `filled_quantity == ledger filled_shares` (zero unreconciled fills). Targets:
    `FILLED` only when reconciled fills equal `quantity`, `CANCELLED`/`EXPIRED`
    (release open order cash reservations via `_recompute_reservations` — never
    change `cash_paise`, `filled_shares` or lots), `REJECTED` only with 0 filled,
    and open broker states → `ACKNOWLEDGED` (0 filled) or `PARTIALLY_FILLED`
    (`0 < filled < quantity`). An order with `PENDING_ORDER_UNRECONCILED_FILLS` is
    skipped (`reason_code` in Python result `skipped` list) — reconcile its
    trades by `trade_id` first with `reconcile-strategy-trade` (strategy) or
    `reconcile-external-trade` (external). Stdout status `ORDER_SYNC_APPLIED` or
    `ORDER_SYNC_NO_CHANGES` (no file rewrite on `ORDER_SYNC_NO_CHANGES`).
  - `reconcile-strategy-trade` wraps existing `reconcile_manual_strategy_trade`
    (read-only snapshot trade/order/token/product/timestamp/ISIN binding,
    exclusive `TRADE_OWNERSHIP_CONFLICT` against external `trade_id`s) on a
    candidate and requires `replay_ledger` `REPLAY_MATCH` before commit, then CAS
    save. `--allocation`, `--isin` and `--net-cash-paise` are explicit owner
    strategy-attribution inputs (BUY `net_cash_paise >= price*quantity`, SELL
    `<=`, both positive integer paise); attribution is never guessed. Backdated
    non-replayable sequences fail `LEDGER_REPLAY_MISMATCH` without touching the
    ledger. When `--session` is omitted (and no caller `reported_at`), session is
    derived from the unique matching snapshot trade row's parseable `reported_at`
    IST date and cross-checked by `reconcile_manual_strategy_trade`. Stdout status
    `RECONCILED_FILL_APPLIED` or `DUPLICATE_FILL_IGNORED`.
  - `reconcile-settlement` modes (mutually exclusive required flags;
    `--symbol` only valid with `--from-snapshot` — otherwise exits `2` with
    `SETTLEMENT_OPTIONS_CONFLICT` before reading evidence or broker):
    - `--settlement-evidence FILE` (offline — performs **no** broker read):
      `FILE` is `rotation4-settlement-evidence@v1` owner-private `0600` regular
      single-link JSON without symlinks (`_read_private_json_input`). Exact 7
      top-level keys: `schema`, `account_id`, `statement_reference`,
      `statement_date`, `settled_at` (timezone-aware ISO), `purchase_settlements`
      and `sale_settlements`. `purchase_settlements` items have exact keys
      `{allocation, symbol, shares}` (positive integer shares); `sale_settlements`
      items have exact key `{fill_id}`; no duplicate `fill_id` or duplicate
      `(allocation, symbol)` within one document and not both lists empty.
      `account_id` must match ledger; `settled_day` (`settled_at` IST date) must be
      `<=` request IST day and `settled_at <= request_time + 1s`;
      `statement_date` must satisfy `settled_day <= statement_date <=` request
      IST day and be at most 7 days old. Each buy item applies via unchanged FIFO
      `settle_strategy_purchase` (T+1 calendar-day minimum and unsettled bounds
      enforced: `PURCHASE_SETTLEMENT_BEFORE_T1`/`PURCHASE_SETTLEMENT_EXCEEDS_UNSETTLED`)
      and each sale item via `settle_pending_sale`
      (`SETTLEMENT_BEFORE_T1`/`PENDING_SALE_NOT_FOUND`); a dated broker settlement
      record is the authoritative proof that delivery/cash settled (never weekday
      inference). The whole batch is atomic on candidate — any failing item
      discards the batch and returns that exact typed code with ledger file/dict
      unchanged. Event `settlement_reference` is `docset:<doc_digest>:p:<i>` /
      `docset:<doc_digest>:s:<i>` (`doc_digest` = canonical digest of the
      evidence JSON), so exact retry returns `DUPLICATE_SETTLEMENT_IGNORED` with
      zero write and unchanged `revision`, while a *different* document trying
      to re-settle an already-settled `fill_id` raises `SETTLEMENT_CONFLICT`
      atomically. Applied run prints `SETTLEMENT_APPLIED`.
    - `--from-snapshot` (fresh read-only snapshot — **buy share settlement only,
      never sale cash**): requires clean `OK` holdings section and same-account,
      same-IST-day `observed_at` (`SETTLEMENT_SNAPSHOT_INVALID` /
      `SETTLEMENT_ACCOUNT_MISMATCH`). For each symbol (optional `--symbol` filter),
      releases buy shares only up to `settled_headroom_shares` (`max(0,
      broker_settled_shares - pre_release_total_ledger_settled_shares)`) and only
      from lots with `opened_session` `<` snapshot IST day, requiring a unique
      holding row and matching ISIN. It never calls `settle_pending_sale` and
      never changes `pending_sales`, `unsettled_cash_paise` or `cash_paise` —
      sale cash requires `--settlement-evidence`. Prints `SETTLEMENT_APPLIED` or
      `SETTLEMENT_NO_CHANGES` / `DUPLICATE_SETTLEMENT_IGNORED` when `applied_count`
      is `0` (no file rewrite).
  - Explicit Phase 1.4 non-goals and external dependencies: real Q11 GTT rows
    whose status is missing in both list and detail still block
    (`GTT_STATUS_UNAVAILABLE`/`GTT_STATUS_UNKNOWN`/`GTT_STATUS_UNVERIFIED`) until
    broker supplies authoritative status or owner supplies dated broker
    confirmation — we never bypass or guess it. Open-order and BUY GTT cash is
    not subtracted from verified delivery cash (`CONTINGENT_CASH` and Phase 1.2
    rules unchanged). All Phase 1.4 proof is synthetic; real GTT resolution,
    real settlement evidence and real persistent ledger syncs are external owner
    actions under #561 / Phase 1.8.
- Phase 1.5 corporate-action coverage:
  `review --action-coverage PATH`, `pack-action-coverage --input DRAFT
  --output BUNDLE`, and `verify-action-coverage --input BUNDLE
  [--requested-at ISO] [--security SYMBOL:ISIN:SERIES ...]
  [--window-from DATE]` consume an owner-only `0600` JSON bundle
  (`rotation4-action-coverage@v1`) carrying a full dated authoritative
  `rotation4-action-source-contract@v1` (provider/scope, all 9 event types,
  amendment/cancellation coverage, license dates/terms, watermark age and
  publication lag) plus hash-linked snapshot/delta releases, contiguous
  1-based pages and event-sourced `NEW`/`AMENDMENT`/`CANCELLATION` history.
  `pack-action-coverage` deterministically builds a `0600` bundle from a
  `rotation4-action-coverage-draft@v1` JSON draft (`PACKED`); it rejects
  invalid contracts, keys, pagination, totals, digests, non-finite JSON,
  secret markers or drafts that do not fold to the same chain. Per-symbol
  outcomes are `VERIFIED_ABSENCE` (verified chain, no in-window active
  event), `KNOWN_ACTION` (active event vetoes quantities; unsupported terms
  or conflicting events add blockers), `RECONCILED_EVENT` (cancellation or
  prior observation resolved with dated warnings preserved), `CONFLICT`
  (unexplained prior observations or unresolved prior flags veto),
  `FAILED_LOOKUP` (missing/invalid/stale/unverified chain or input),
  `NO_MATCHING_EVENT` (prior positive-only lookup with no matching verified
  event) and `UNSUPPORTED_IDENTITY` (identity/series not admitted).
  `verify-action-coverage` prints `VERIFIED` and exits 0 only for a verified
  chain with no blockers, otherwise prints `BLOCKED` with sorted blockers and
  exits 2. Empty deltas cannot erase active events, garbage releases after
  the cutoff are excluded from the observable prefix, prior cross-source
  observations must be explained by chain history or remain `CONFLICT`
  vetoes, and dated prior warnings are preserved on resolution.
  `review --action-coverage` is read-only and fail-closed: loader-level
  missing/unsafe/non-`0600`/schema/JSON input errors block
  (`PRIVATE_INPUT_MISSING`/`UNSAFE_PRIVATE_INPUT`/`ACTION_COVERAGE_*`)
  before broker/ledger access, and contract/chain errors block the review
  through `action_coverage` blockers; `KNOWN_CORPORATE_ACTION`,
  `ACTION_UNSUPPORTED_TERMS` or `ACTION_CONFLICTING_EVENTS` withhold plan
  quantities. Recheck detects bundle swap/deletion during calculation. No corporate-action
  subscription, credentials, network download, ledger mutation,
  adjusted-price/lot/cash entitlement booking, order/GTT change or real-account
  admission is added; public warning-only feeds remain vetoes only and real
  admission still requires an owner-supplied dated authoritative source
  contract and verified real releases (external #561 dependency).

- Any changed economic/provenance state, stale second observation, clock
  rollback, expiry crossing or changed open quote blocks quantities with
  `EVIDENCE_CHANGED_DURING_CALCULATION`, `RECHECK_CLOCK_ROLLBACK`,
  `ACCOUNT_SNAPSHOT_STALE`/`ACCOUNT_FUNDS_STALE`, `PREOPEN_EXPIRED_AT_OPEN`,
  `SESSION_BOUNDARY_CHANGED`, `QUOTE_TRADING_STATUS_BLOCKED`,
  `QUOTE_ABOVE_ORIGINAL_LIMIT`, `RECHECK_FAILED` and the other explicit
  blocker names; refreshed snapshots/quotes with unchanged economic state are
  not treated as changes. See the
  [readiness PRD verification](prd/2026-12-21-rotation4-portfolio-readiness.md#verification)
  for the 21 December real open-market blocked observation (no ledger/quantities),
  unresolved account/provider evidence and remaining Q11
  close/pre-open/closed-day observations and owner actions. Real verified
  quantities require clearing all blockers and an owner-confirmed opening
  ledger first; manual SELL/TRIM/EXIT rows use the execution/reference price as
  their limit, not the buy-side 3% ceiling.

### 1.1 Required presentation format for every research/analysis response

When presenting scan, candidate, research-watchlist, level, or single-stock
research results, always include the evidence-backed facts below for every
symbol. Do not summarize only the tier or the outcome; the owner needs to see
*why* a stock qualified or failed.

1. **Strict policy gate matrix** — all 8 `swing-analysis-policy@v1` gates with
   `PASS` / `FAIL` / `PEND` / `UNAV`: `ATR`, `VOL`, `CANDLE`, `RETEST`,
   `WEEKLY`, `DEMAND`, `EXT`, `RISK`. Copy the existing facts; never
   re-evaluate or relax a gate in the explanation.
2. **Artifact-observed progress** — latest close, breakout level
   (`broken_high`), close-vs-level percent, stop, stop distance in ATR, retest
   state, age in sessions, nearest resistance and resistance distance in ATR.
   Label it as artifact-observed only, **not** P&L, not a position, and not a
   performance claim.
3. **Two distinct labels** — the strict `QUALIFIED` / `WATCH` /
   `NOT_QUALIFIED` / `INSUFFICIENT` outcome and the additive
   `RESEARCH_QUALIFIED` / `RESEARCH_WATCH` tier. Never present
   `RESEARCH_WATCH` as a strict finalist.
4. **Evidence binding** — completed session and evidence handle when
   available; source identities for single-stock research.

The daily pass report (`scripts/pass_report.py`) and the research-tier table
already emit these facts. Reproduce them faithfully rather than inventing a
summary or a new calculation.

## 2. Universal rules before running anything

### 2.1 Commands and credential injection

Commands are console scripts installed with the project (`market-data`,
`signal-decisions`, `stock-observations`, `stock-safety-evidence`, `portfolio`,
and the operator scripts in §7). Follow the canonical [credential injection and verification policy](mandatory-agent-instructions.md#credential-injection-and-verification). For authorized Doppler-backed calls, use the repository wrapper or `doppler run --project swing-trading --config dev -- <command>`, with the wrapper's configured scope overrides where present. Commands with a documented gitignored `.env` loader use that route only to fill missing process variables. A missing variable in an uninjected shell is different from missing scoped configuration or a provider rejection. Verify the documented route with a bounded read-only call when authorized and report redacted outcomes only. Retained-only commands read no credentials and make no provider call. Each capability below marks provider access where its contract documents it.

### 2.2 Private inputs and disclosure

- Storage roots are absolute **owner-private** directories (mode `0700`), e.g.
  under `~/SwingTradingAIAssistantData/...`. Never point a command at the
  repository, a shared, or a temporary location. Commands that require an
  existing root never create or repair it.
- Request files are absolute owner-private regular files (typically mode
  `0600`), not symlinks or hard links, with a bounded size (often 64 KiB).
  Run the command from the owner's machine with the owner's authorization.
- Outputs and derived facts stay inside the owner's disclosure scope. Some
  outputs are explicitly **not authorized for hosted-AI disclosure** (for
  example agent research V3/V4 event and cohort context); each contract states
  its own limit. Keep credentials, private paths, provider payloads and raw
  bars local.

### 2.3 Exit codes (consolidated)

| Exit | Universal meaning |
|---|---|
| `0` | The requested facts were established. What "established" means is per capability; `0` never means trade eligibility, approval, or a recommendation. |
| `1` | A valid, structured result that establishes no positive fact: not ready, missing evidence, `UNKNOWN`, `NO_TRADE`, `INSUFFICIENT_EVIDENCE`, `BLOCKED`, or an unavailable disposition. Read the JSON — it names the state and the reasons. |
| `2` | The request was rejected or the run failed before any report: invalid or malformed request, unsafe or missing private path, unsupported schema, structural rejection, or sanitized internal failure. Usually nothing is on stdout — but `market-data download`/`coverage`/`query` emit a terminal rejection/unavailability envelope on stdout for some admission paths; never read a terminal envelope as market facts. Treat exit `2` as "no evidence was produced" and fix the request. |

Command families with extra codes:

| Exit | Meaning | Commands |
|---|---|---|
| `3` | Partial coverage (some partitions succeeded) or whole-result insufficient evidence | `market-data download`, `market-data coverage`, `market-data query` |
| `4` | Evidence unavailable | the same three commands |
| `5` | Acquisition failed | the same three commands |
| `130` | Operator cancelled | the same three commands |
| `3` | One fixed "unavailable" diagnostic (not partial coverage) | `historical-census`, `evidence-readiness` |

stderr is never data. On exit `2` (and the fixed `3` above) stderr, when
non-empty, carries one sanitized token such as `request_invalid`,
`internal_error`, `unavailable`, or `probe_failed`; on the stdout-envelope
paths above it stays empty. Never parse stderr text as market facts.

### 2.4 Evidence discipline

- Completed-session facts and current/provisional facts are different evidence
  classes, and the tool labels them. Never present a provisional value as a
  completed-session fact.
- Selection, observation, known-at and retrieval times are part of the
  evidence. Never backdate a value or relabel a later observation as earlier
  knowledge.
- The tool substitutes evidence only where a contract explicitly defines an
  admissible fallback (for example the documented swing completed-session
  fallback). Absent such a rule, a missing fact stays missing: no provider
  switch, no older-row substitution, no "close enough".
- Retained evidence is immutable. Read records exactly by their handles; never
  "fix" or reinterpret a retained record.

### 2.5 What you may claim

| Evidence state | You may say | You may not say |
|---|---|---|
| Facts established (exit `0`) | restate and compare exactly the facts, labels and boundaries the contract permits | advice, targets, expected moves, "good stock", trade instructions |
| Structured non-result (exit `1`) | which fact is missing or not ready, and the reason token | the stock is bad; a move is coming; the evidence exists somewhere else |
| Rejection (exit `2`) | that the request was rejected and why | any market fact from that invocation |

Standing no-claims, even with exit `0`: eligibility beyond the tool's own gate
result for that exact input (an `ELIGIBLE` gate result is a point-in-time gate
outcome, not a trade instruction), recommendations, target prices, expected
returns, win rates, rankings, portfolio fit, and manipulation claims beyond the
filter result actually returned.

### 2.6 Research/analysis request protocol

Follow the canonical protocol in
[`docs/mandatory-agent-instructions.md`](mandatory-agent-instructions.md) for
scope, depth, completed-session, and ledger rules. Use §4.1 below to select the
command; a scan is not a per-stock dossier.

## 3. Pick your question, then run the command

Synopses are the installed console-script forms (repeatable options are shown
repeated). `ROOT` is the owner's absolute private storage root. Each row links
the authoritative contract; §4 adds exits, boundaries and prerequisites.

| If the question is… | Run | Contract |
|---|---|---|
| Current completed-session research for one stock, with explicit questions | `market-data research-current --symbol SYM --storage-root ROOT [--refresh] [--contract-version v2] [--question LATEST_COMPLETED_CANDLE\|PRICE_BEHAVIOR\|CURRENT_STRUCTURE\|INTEGRATED_CURRENT_RESEARCH] --output json` | [Single-stock current research](../README.md#single-stock-current-research), [single-stock-research.md](workflows/single-stock-research.md) |
| The compact agent dossier for one stock (V1–V6, optional context layers) | `market-data research-run-current --symbol SYM --storage-root ROOT --contract-version v6 [--analysis-input-file FILE] [--loss-scenario-input-file FILE] --output json` | [agent-current-research-run.md](workflows/agent-current-research-run.md) |
| Current research plus causal candidate facts from the same observation | `market-data setup-research-current --symbol SYM --storage-root ROOT --output json` | [Plan 61](plans/61-first-use-gap-reconciliation.md) |
| Whole-list research for an exact retained selection or an explicit list | `market-data setup-research-selection --selection-request-file FILE --selection-root DIR --storage-root ROOT --output json` (or repeated `--symbol`) | [Plan 62](plans/62-exact-selection-whole-list-research.md) |
| Additive research watchlist over an existing swing-analysis artifact | `swing-analysis --research-tier --analysis-json FILE --provider nse-bhavcopy --output json` (or `--output table`) | [Plan 86](plans/86-additive-research-tier.md) |
| Descriptive structural levels from an existing scan/analysis pair (not targets or advice) | `swing-analysis --levels --scan-json FILE --analysis-json FILE --provider nse-bhavcopy [--symbol SYM] --output json\|table` | [Plan 87](plans/87-research-level-evidence.md) |
| Latest causal Structure break (`MATCH`/`NO_MATCH`/`UNKNOWN`) for an explicit list | `market-data setup-screen-current --symbol SYM [--symbol SYM ...] --storage-root ROOT --output json` | [causal-setup-screen.md](workflows/causal-setup-screen.md) |
| Factual close-direction screen of an explicit 2–10 stock watchlist | `market-data watchlist-screen-current --symbol SYM --symbol SYM --close-direction UP\|DOWN\|UNCHANGED --storage-root ROOT --output json` | [watchlist-factual-screen.md](workflows/watchlist-factual-screen.md) |
| Candidate scan plus prompt-ready briefing cards (one exact Nifty universe or explicit list) | `signal-decisions scan --storage-root ROOT (--nifty50\|--niftynext50\|--nifty100\|--nifty200) --output json [--retain-decision-evidence]` (or repeated `--symbol A --symbol B`) | [automated-nifty100-scan.md](workflows/automated-nifty100-scan.md) |
| Fill a missed completed session (download bars first; fill oldest → newest; `N` = completed sessions before the newest close) | `signal-decisions scan --storage-root ROOT --nifty200 --refresh --sessions-back N --retain-decision-evidence --output json` | [Filling a missed completed session](workflows/automated-nifty100-scan.md#filling-a-missed-completed-session) |
| Record the evidence a decision will consume | `stock-observations observe --symbol SYM --question CURRENT_STRUCTURE --storage-root ROOT [--refresh] --output json` | [retained-stock-observations.md](workflows/retained-stock-observations.md) |
| V3 safety eligibility (8 gates) for one observation | `signal-decisions check-eligibility-v3 --observation HANDLE --storage-root ROOT --output json` | [supported-signal-decisions.md](workflows/supported-signal-decisions.md) |
| V3 causal decision from an earlier + later observation | `signal-decisions evaluate-v3 --previous-observation H1 --current-observation H2 --storage-root ROOT --output json` | [supported-signal-decisions.md](workflows/supported-signal-decisions.md) |
| Revisit or compare retained observation records | `stock-observations read --observation HANDLE --storage-root ROOT --output json`; `stock-observations compare --previous H1 --current H2 --storage-root ROOT --output json` | [retained-stock-observations.md](workflows/retained-stock-observations.md) |
| Read or aggregate retained scan decision evidence | `signal-decisions read-decision-evidence --decision-evidence HANDLE --storage-root ROOT --output json`; `signal-decisions measure-decision-evidence --storage-root ROOT --output json` | [automated-nifty100-scan.md](workflows/automated-nifty100-scan.md), [Plan 76](plans/76-source-bound-scan-decision-evidence.md) |
| Grade one retained decision page against the frozen G09 opportunity recipe | `signal-decisions grade-decision-evidence --storage-root ROOT --provider PROVIDER [--decision-evidence HANDLE] [--output json\|table]` | [automated-nifty100-scan.md](workflows/automated-nifty100-scan.md), [Plan 81](plans/81-g09-decision-opportunity-grading.md) |
| Track paper observations from retained scans | `signal-decisions track --storage-root ROOT --provider PROVIDER [--log-scan FILE] --output json` | [Plan 73](plans/73-paper-observation-tracking-registry.md) |
| Completed-session volume context vs its baseline | `market-data volume-context-current --input-file FILE --storage-root ROOT --output json` | [volume-context.md](volume-context.md) |
| Relative strength vs an explicit reference stock | `market-data relative-strength-current --input-file FILE --storage-root ROOT --output json` | [relative-strength.md](relative-strength.md) |
| Hypothetical loss arithmetic for caller assumptions | `market-data loss-scenario --input-file FILE [--contract-version v3]` | [loss-scenario.md](workflows/loss-scenario.md) |
| Raw retained current-price context | `market-data price-context-current --input-file FILE --storage-root ROOT [--acquire-missing] [--contract-version v2] --output json` | [Plan 36](plans/36-bounded-current-price-context-refresh-contract.md) |
| Retained current facts for a supplied cohort / one aggregate regime fact | `market-data cohort-current --cohort-file FILE --storage-root ROOT --cutoff UTC --output json`; `market-data regime-current --input-file FILE --storage-root ROOT --output json` | [Plan 19](plans/19-current-supplied-cohort-market-data-contract.md), [Plan 20](plans/20-current-supplied-cohort-market-regime-contract.md) |
| Inspect fixed owner-staged NSE safety evidence | `stock-safety-evidence inspect --storage-root ROOT --observation HANDLE --output json` | [owner-staged-nse-safety-evidence.md](workflows/owner-staged-nse-safety-evidence.md) |
| Live read-only broker portfolio review | `portfolio accounts add --storage-root ROOT --broker angel-one --account-id ID --display-name NAME --credential-prefix PREFIX`; `portfolio accounts list --storage-root ROOT`; `portfolio accounts verify --storage-root ROOT --account ID`; `portfolio review --storage-root ROOT --account ID --output json` | [Plan 84](plans/84-live-broker-portfolio-accounts.md) |
| Private 4-session Selective Sizing review, opening proposal and persistent ledger | `python -m research.rotation_challenger.rotation4_readiness opening-proposal --all-holdings-external --output CACHE_FILE`; `... initialize-ledger --proposal FILE --proposal-digest DIGEST --confirmed-by OWNER --reference REF --confirm`; `... review --output CACHE_DIR` | [Readiness PRD](prd/2026-12-21-rotation4-portfolio-readiness.md) |
| Live read-only broker records | `portfolio holdings`, `positions`, `orders`, `trades`, `gtt` each with `--storage-root ROOT --account ID --output json`; `portfolio snapshot --storage-root ROOT --account ID --output json` | [Plan 85](plans/85-read-only-broker-records.md) |
| Live portfolio heat & GTT audit | `portfolio heat --storage-root ROOT --account ID [--cash-inr INR \| --account-equity-inr INR] --output json`; offline consumers `pass_report --portfolio-heat-json FILE` and `market-data premarket-brief --portfolio-heat-json FILE` | [Plan 91](plans/91-live-portfolio-heat-gtt-audit.md) |
| Offline broker statement reconciliation (evidence-only) | `portfolio import-trades-report --input FILE`; `portfolio import-ledger-statement --input FILE`; `portfolio import-pnl-summary --input FILE`; `portfolio reconcile-statements --trades-report FILE [--contract-note-report FILE] [--contract-note-ingestion FILE]`; module CLIs use `python -m swing_trading_ai_assistant.portfolio.statement_reconciliation` | [Statement PRD](prd/2027-01-01-broker-statement-reconciliation-prd.md) |
| Local contract-note PDF parsing and read-only ingestion | `portfolio parse-contract-note-pdf --input PDF [--password-env ENV] [--account-label LABEL]`; `portfolio ingest-contract-notes --offline-pdf PDF` or `--offline-eml FILE`; IMAP mode `portfolio ingest-contract-notes --imap --session YYYY-MM-DD --email-user-env ENV --email-password-env ENV [--password-env ENV] --allow-network` | [Contract-note ingestion PRD](prd/2027-01-01-broker-contract-note-ingestion-prd.md) |
| Forward paper test books (staged lifecycle + dynamic scaling) | `market-data staged-paper-update --storage-root ROOT [--artifacts-dir DIR] [--date YYYY-MM-DD] [--provider P] --output json`; the daily scan runs it before pass_report and the report renders the scoreboard | [Plan 94](plans/94-paper-staged-dynamic-test.md) |
| Unified research profile discovery, fixture execution, config/report persistence (7 core profiles) | `research-profiles list [--legacy] [--output json]`; `research-profiles run PROFILE --fixture --universe NIFTY_500 --output json`; `research-profiles save-config FILE --profile PROFILE --universe NIFTY_200`; `research-profiles show-config FILE`; `research-profiles show-report FILE` | [Research profiles](workflows/research-profiles.md) |
| Multi-year walk-forward evaluation (fixed vs dynamic scaling, funnel, metrics, Monte Carlo) | `python -m swing_trading_ai_assistant.historical_evaluation.walkforward_eval --storage-root ROOT --provider nse-bhavcopy --start-date YYYY-MM-DD --end-date YYYY-MM-DD --risk-per-trade 1 --max-slots 10 [--risk-scaling dynamic] [--dd-throttle-1 5] [--dd-throttle-2 10] [--monte-carlo-runs N] [--mc-seed 42] [--rf-annual-pct 6.5] --output json` | [Plan 92](plans/92-dynamic-exposure-metrics.md) |
| Inspect retained premarket reports | Read the dated report in `daily-scan/premarket/` | [Operator workflow](workflows/premarket-report.md) |

**Web application.** [Phase 7](prd/2026-12-23-swing-web-app.md) specifies a Dockerized Django + Inertia + React interface with mandatory login. Use the CLI or MCP until release. For any web UI task, use Anthropic’s `frontend-design` skill, review design tokens and wireframes first, then verify responsive screenshots, accessibility and authenticated access.

**Staged paper test.** `staged-paper-update` maintains baseline/staged/dynamic paper books over retained bars (fake money, no orders), lease-guarded and idempotent per session. The pass bar (Plan 94 §3.5) is frozen before forward data accumulates; status stays `IN_PROGRESS` until its minimums are met.

**Swing segment boundary (price-only).** Swing scan, signal policy, swing analysis, pass report sizing, premarket brief, paper tracking, and staged paper consume price-derived inputs only (bars, benchmark closes, universe snapshots, structure observations, corporate-action calendar facts, broker positions). Fundamentals live only in the future long-term segment (`docs/prd/2026-12-11-long-term-investment-segment-prd.md`) and must never enter swing gates, scoring, or sizing — enforced by `tests/market_data/test_swing_price_only_decoupling.py` (Plan 95).

**Descriptive structural levels.** `swing-analysis --levels` is a read-only
projection of existing support/resistance, ATR and stop facts. It returns
`research-levels@v1` with `not_a_target: true`; it is not a target,
recommendation, order, portfolio dependency or GTT mutation. See
[Plan 87](plans/87-research-level-evidence.md).

**Portfolio records.** `portfolio snapshot` returns every section the broker
adapter supports in one versioned envelope; the five section commands return
one section each. Positions, orders, trades, and GTT records preserve the
broker's reported status and timestamp text; only the common field names and
`BUY`/`SELL` side are normalized. A section failure is explicit
(`UNAVAILABLE`) and does not erase other snapshot sections. The connector is
read-only: only the login and five record endpoints are allowlisted. Do not run
two live commands against the same account concurrently; some brokers
invalidate an earlier session when a new login occurs.

**Portfolio heat.** `portfolio heat` performs exactly one read-only login and
fetches only holdings + GTT rules. It classifies each holding's stop coverage
(`PROTECTED`, `PARTIALLY_PROTECTED_GTT`, `UNPROTECTED_NO_GTT`,
`UNPROTECTED_UNKNOWN_GTT`; target-only GTTs never count as protection), reports
protected ₹ heat against an explicit equity basis (`TOTAL_EQUITY` when cash or
account equity is supplied, otherwise `HOLDINGS_VALUE_BASIS` with
`CASH_UNAVAILABLE`), live sector counts, held-symbol event alerts, shock
scenarios, and evidence freshness. Daily scan/pass-report paths never call the
broker: they consume an optional pre-captured `--portfolio-heat-json` artifact
(absent/unreadable ⇒ report unaffected) and label artifact age. Sizing output
is decision support only, with distinct `v3_causal_stop_inr` / `eval_stop_inr`
labels; it is not a recommendation or an order.

**Offline statement and contract-note evidence.** Offline importers and
reconciliation never touch a private `ledger.json`, never assign a strategy
allocation, and always classify non-equity rows `EXTERNAL` with
`allocation: null`. Pass secrets only through named environment variables
(`--password-env`, `--email-password-env`), never as literal CLI arguments.

- Parse one local password-protected contract-note PDF:
  `portfolio parse-contract-note-pdf --input STATEMENT.pdf [--password-env ANGELONE_CONTRACT_NOTE_PASSWORD] [--account-label LABEL] [--output REPORT.json]`.
- Offline ingestion (zero network): `portfolio ingest-contract-notes --offline-pdf STATEMENT.pdf` or `--offline-eml MESSAGE.eml` (repeatable; add `--store-dir DIR` for immutable `0600` reports and `--output FILE` for the result JSON).
- Read-only IMAP ingestion (requires explicit `--allow-network`; `EXAMINE` + `UID SEARCH`/`BODY.PEEK[]` only, default sender domains `angelbroking.com` and `angelone.in`): `portfolio ingest-contract-notes --imap --session YYYY-MM-DD --email-user-env EMAIL_USER_ENV --email-password-env EMAIL_PASSWORD_ENV [--password-env ANGELONE_CONTRACT_NOTE_PASSWORD] [--search-days 2] [--max-messages 20] [--allow-network]`.
- Feed ingestion output into reconciliation: `portfolio reconcile-statements --trades-report TRADES.json --contract-note-ingestion INGESTION.json [--output-dir DIR]` (module CLI `python -m swing_trading_ai_assistant.portfolio.statement_reconciliation` accepts the same flags). Ingestion exits `0` only for COMPLETE and `1` for non-complete statuses; reconciliation exits `0` when a reconciliation report is produced — check its JSON status. See the [contract-note ingestion PRD](prd/2027-01-01-broker-contract-note-ingestion-prd.md) and [statement PRD](prd/2027-01-01-broker-statement-reconciliation-prd.md). Real mailboxes and real encrypted statements remain owner-local reads; never paste their contents or credentials into public logs or reports.

## 4. Capability reference

### 4.1 Current research and screening (agent research path)

**`market-data research-current`** — one stock, versioned completed-session
research packet.
- Use for explicit question types (v2 `--question`): latest completed candle,
  price behavior, current structure, or the integrated research report.
- Needs: an existing owner-private root. Cold or `--refresh` runs contact the
  approved official calendar, Upstox BOD mapping and the configured current
  research provider. `research-current` remains the BharatStock path and has
  no `--provider` switch; use `research-run-current --provider nse-bhavcopy`
  for the live NSE dossier. Warm reuse revalidates retained identities, and
  BharatStock/NSE evidence is never mixed.
- Exits: `0` observed Price Action for the requested question; `1` structured
  unavailable/insufficient result; `2` invalid/internal.
- Boundaries: output carries feature-local facts, source/basis labels, actual
  knowledge times and scoped reasons — not raw bars, not trade eligibility.

**`market-data research-run-current`** — the compact agent dossier (V1–V6).
- Use when an external assistant needs one agent-ready per-stock packet. V2
  adds the documented completed-session fallback; V3 event notice and V4 cohort
  comparison are owner-private; V5 adds relative-strength/volume context
  (`--analysis-input-file`); V6 adds a caller-supplied hypothetical loss
  scenario (`--loss-scenario-input-file`). Live capture defaults to the official
  NSE bhavcopy path; pass `--provider nse-bhavcopy` explicitly in scripts and
  use `--provider bharatstock` only for rollback/historical reuse.
- Exits: `0` the dossier's required price facts are present; `1` at least one
  is missing (the JSON names it). V3–V6 context layers report their own
  readiness; for V5/V6, exit `0`/`1` still describes price availability only.
  `2` invalid/internal.
- Boundaries: V3/V4 output (and NSE-derived V5 context) is owner-private and
  **not authorized for hosted-AI disclosure**; V1/V2 output may be given to an
  agent only within the owner's approved disclosure scope. No implicit fallback
  beyond the documented rules.

**`market-data setup-research-current`** — current research plus causal
candidate facts from one observation.
- Use to bridge facts and the candidate projection in a single report; the
  candidate state is `MATCH`, `NO_MATCH` or `UNKNOWN` with its admitted anchor.
- Exits: `0`/`1`; `2` `request_invalid`/`setup_research_failed`.

**`market-data setup-research-selection`** — whole-list research for an exact
selection.
- Use for an exact retained Nifty 100 selection request (with
  `--selection-root`), or 1–100 explicit repeated `--symbol` values.
- Exits: `0`/`1`; `1` `selection_unavailable`; `2`
  `selection_research_failed`/`request_invalid`.

**`market-data setup-screen-current`** — latest causal Structure break screen.
- Use for 1–10 explicit stocks; each row is a factual `MATCH`/`NO_MATCH`/
  `UNKNOWN` candidate state with its confirmed anchor and observation identity.
- Exits: `0` all rows factual; `1` any row `UNKNOWN`; `2` invalid.
- Boundary: detection is not active signal confirmation, eligibility or advice.

**`market-data watchlist-screen-current`** — factual close-direction screen.
- Use for an explicit 2–10 symbol watchlist; it does not discover or verify
  list or index membership.
- Needs: an existing owner-private root; it may contact the authorized calendar
  and mapping sources and the BharatStock price source even without a refresh
  flag.
- Exits: `0` all rows factual; `1` any row `UNKNOWN`; `2` invalid/internal.

**`signal-decisions scan`** — candidate scan + briefing cards.
- Use to evaluate exactly one current official universe per run —
  `--nifty50` (50), `--niftynext50` (50), `--nifty100` (100), or `--nifty200`
  (200; keeps Nifty 100 priority and the conditional N200-ex-N100 tier-2 fill) —
  or 1–100 explicit symbols added with repeated
  `--symbol` (`--symbol A --symbol B`), and emit prompt-ready
  `swing-trade-brief@v1` cards for the
  external assistant. `--retain-decision-evidence` writes immutable decision
  evidence for later reads.
- Needs: the owner's credential injection for the V3 safety reads.
- Exits: `0` scan completed (including rows that end `UNKNOWN`); `1` redacted
  unavailability envelope; `2` invalid.
- Boundaries: two gate layers apply — the V3 safety screen and the scan's
  anti-manipulation stage (see §9 item 1). Use the scan document's prompt
  template and allowed-claims rules for the hand-off.

### 4.2 Decisions and observation records

**`stock-observations observe`** — record an immutable observation.
- Use first: V3 decisions consume retained 64-hex observation handles.
  `PRICE_BEHAVIOR` for price/scan facts; `CURRENT_STRUCTURE` for V3 checks.
- For a decision pair, record an earlier and a later observation; `--refresh`
  forces fresh provider reads where the contract allows them.
- Read: the handle is the immutable record id. `NOT_READY` with a
  `LATEST_SESSION_MISSING` reason means the latest completed daily row is not
  yet published — re-run after it is; never substitute an older row.
- Exits: `0` READY; `1` not ready / unavailable; `2` invalid.

**`signal-decisions check-eligibility-v3` / `evaluate-v3`** — automated V3
safety and causal decisions.
- `check-eligibility-v3` runs the 8-gate `stock-eligibility@v3` screen for one
  observation; `evaluate-v3` resolves the `stock-signal-decision@v3` causal
  decision from an earlier + later observation pair.
- Needs: the owner's credential injection; the gates read current quote and
  corporate-action sources (quote freshness is part of the gates).
- Exits: `0` `ELIGIBLE` / `RESEARCH_CANDIDATE`; `1` everything else with the
  reason recorded; `2` invalid.
- Boundaries: `ELIGIBLE` is a gate result at that moment, not a trade
  instruction; `NO_TRADE` is a valid supported outcome.

**`signal-decisions check-eligibility` / `evaluate` (V2)** — offline retained
decisions.
- Use only for explicit V2 compatibility: these read retained records only and
  always exit `1` with an `UNKNOWN`/`NO_TRADE` disposition; they run no live
  gates.

**`stock-observations read` / `compare`** — exact retained record access.
- `read` returns one record by handle; `compare` states whether two records are
  comparable and their admitted differences.
- Exits: `0` READY / COMPARABLE; `1` otherwise; `2` invalid.

**`signal-decisions read-decision-evidence` / `measure-decision-evidence`** —
retained scan decision evidence.
- `read` returns one immutable evidence record by handle; `measure` aggregates
  retained evidence (`--split-at`, `--execution-convention`,
  `--since`, `--dedupe-by-day`).
- Exits: `0`/`1`; `2` invalid.

**`signal-decisions grade-decision-evidence`** — report-only G09 opportunity
grading.
- Grades exactly one retained page: decision-day close, the first ten later
  official sessions, first-touch `+3.00%` gross, the 25 bp round trip, candidate
  buckets, and the page-denominator base rate.
- Reads only retained page, calendar, and capture evidence; retains nothing,
  makes no provider, network, credential, clock, or ledger-vault access, and
  gives no advice.
- Exits: `0` complete window with every row hit/no-hit; `1` pending/unavailable
  window or typed unavailable envelope; `2` invalid request.

**`signal-decisions track`** — paper observation registry.
- Records and updates paper observations from retained scans; descriptive only.
- Exits: `0`/`1`; `2` invalid.

### 4.3 Context facts

**`market-data volume-context-current`** — completed-session volume compared
with its prior-session baseline from retained evidence.
- Retained-only: no credentials, no provider call, no data acquisition.
- Exits: `0` all requested facts observed; `1` any non-ready state; `2` invalid.

**`market-data relative-strength-current`** — exact unadjusted price-change
difference against an explicit reference stock.
- Retained-only, same guarantees as above; exits `0`/`1`/`2`.

**`market-data loss-scenario`** — hypothetical loss arithmetic from caller
assumptions (request contracts v1–v3).
- Pure local arithmetic over the supplied request; no market evidence is read.
- Exits: `0` success; `2` invalid/internal.

**`market-data price-context-current`** — independent retained raw current-price
context (v1 default; v2 adds the bounded refresh contract).
- Needs: an existing owner-private root; `--acquire-missing` permits
  acquisition for v1 and is rejected together with `--contract-version v2`.
- Exits: `0` when the required features for the selected contract are
  observed; `1` otherwise; `2` invalid/internal.

**`market-data cohort-current`** — retained current facts for an owner-supplied
cohort file.
- The cohort file is closed canonical JSON (≤64 KiB) with `selected_at` and
  members; the command computes the cohort identity rather than trusting it.
- Exits: `0` COMPLETE; `1` INSUFFICIENT_EVIDENCE; `2` structural rejection.

**`market-data regime-current`** — one aggregate regime fact from the exact
21-ID input file and retained schedule evidence resolved under the same root.
- Retained-only, no network call. Its `--help` is deliberately rejected — use
  the Plan 20 invocation.
- Exits: `0` OBSERVED; `1` INSUFFICIENT_EVIDENCE; `2` structural rejection.

**`stock-safety-evidence inspect`** — inspect a fixed owner-staged NSE safety
evidence package without granting eligibility clearance.
- Exits: `0` STAGED; `1` UNAVAILABLE; `2` invalid.

## 5. Version labels are not one axis

Several unrelated version schemes share `v1…v6` labels. Read them per command:

| Label | Command | Meaning |
|---|---|---|
| V1–V6 | `market-data research-run-current` | Agent dossier generations: V1 base; V2 documented completed-session fallback; V3 owner-private event notice; V4 owner-private cohort comparison; V5 volume + relative-strength context; V6 adds a caller-supplied hypothetical loss scenario. |
| v1/v2 | `market-data research-current --contract-version` | Stock-research packet generations; v2 enables explicit `--question` types. |
| v1/v2 | `market-data price-context-current --contract-version` | Price-context request generations; v2 adds the bounded refresh contract. |
| v1/v2/v3 | `market-data loss-scenario --contract-version` | Loss-scenario request generations. |
| V2/V3 | `signal-decisions` | Decision contract generations: V2 is offline retained (always exit `1`); V3 is the automated safety/causal decision with provider reads. |

## 6. When a command does not return facts

- Exit `1` with structured JSON is a valid research output. Report the reason
  tokens exactly; do not retry blindly and do not look for the fact elsewhere.
- Only perform recovery actions the contract documents — for example re-running
  an observation after a `LATEST_SESSION_MISSING` publication delay, or using
  `--refresh`/`--acquire-missing` where the command defines it and the owner
  authorizes provider access.
- Exit `2`: fix the request (path, mode, schema, flags) and re-run. Never treat
  stderr as data and never present a partial guess.
- Exit `3`/`4`/`5`/`130` (download family): partial coverage, unavailability,
  failure and cancellation are operational states. Record what happened; do not
  substitute data.
- Never substitute another source, an older row, or a computed estimate for a
  fact the tool did not return.

## 7. Operator, capture and internal commands

Not the agent research path. Run these only with explicit operator authority;
several are credential-bound and mutate retained evidence.

| Command | Class | Purpose | Contract |
|---|---|---|---|
| `market-data download` / `coverage` / `query` | operator | persist / prove / query retained Nifty 50 scheduled-minute evidence; exits `0/2/3/4/5/130`; `download` contacts the provider, `coverage` and `query` are provider-free | [README](../README.md#downloader-v1-quickstart) |
| `market-data probe-upstox` | operator diagnostic | validate a master-catalog instrument without writing candle data | [README](../README.md#run-the-upstox-diagnostic) |
| `equity-data-download` | operator | configured-root structured daily OHLCV persistence; live NSE bhavcopy via `--provider nse-bhavcopy`, BharatStock rollback only | [README](../README.md#structured-daily-ohlcv-downloader) |
| `scripts/capture_provider_data.sh` / `scripts/daily_after_close_scan.sh` | operator | live NSE bhavcopy raw + adjusted capture and the single 16:45 IST daily pass | [NSE PRD](prd/2026-12-09-provider-neutral-nse-bhavcopy-market-data-prd.md) |
| `capture-forward-adjusted-ohlcv` | operator | historical immutable BharatStock V2 capture evidence (rollback/replay only) | [Plan 30](plans/30-capture-forward-adjusted-ohlcv-evidence-contract.md) |
| `efficient-current-nifty100-adjusted-capture` | operator | official Nifty 100 BharatStock V2 capture (installed script name; internal program name `current-nifty100-bharatstock-capture`) | [Plan 33](plans/33-efficient-continuous-nifty100-capture-contract.md) |
| `market-data historical-ohlcv-upstox-raw` / `historical-ohlcv-upstox-raw-read` | operator | complete / read one retained Upstox raw daily OHLCV revision | [Plan 28](plans/28-fixed-cohort-historical-ohlcv-revision-store-contract.md) |
| `market-data cohort-current` / `regime-current` | agent (retained) | see §4.3 — usable by the agent, plan-level contracts | Plans 19/20 |
| `historical-census` | internal | provider-free strict retained census; exits `0`/`3` | [Plan 10](plans/10-five-session-opportunity-census-contract.md) |
| `evidence-readiness` | internal | fail-closed prerequisite manifest; exits `0`/`3` (`--help` exits `3`) | [Plan 11](plans/11-prospective-evidence-readiness-contract.md) |
| `market-regime-acquisition-decision` | internal | acquisition-decision reducer (stdin JSON); `0` APPROVED_TO_ACQUIRE / `1` BLOCKED / `2` | [Plan 16](plans/16-market-regime-layer-b-acquisition-decision.md) |
| `historical-validation-gate` | internal | capability-aware historical validation gate; `0` APPROVED_TO_START_MARKET_STRUCTURE / `1` BLOCKED / `2` | [Plan 29](plans/29-capability-aware-historical-validation-gate-contract.md) |
| `point-in-time-snapshots` | operator — **in delivery, Issue #335; not yet on `main`** | bounded point-in-time research evidence snapshots (request/read modes); its contract (Plan 80) lands with the issue | [Issue #335](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/335) |

Several of these reject `--help` with the sanitized diagnostic by design
(§9 item 10); take invocations from this guide and the linked contracts.

## 8. Documentation index

### 8.1 `docs/workflows/` usage and contract documents

| Document | Audience | Purpose |
|---|---|---|
| [agent-current-research-run.md](workflows/agent-current-research-run.md) | agent | The agent dossier command (`research-run-current`) V1–V6, fallback rules, disclosure limits. |
| [automated-nifty100-scan.md](workflows/automated-nifty100-scan.md) | agent + operator | The scan workflow, briefing cards, prompt template, decision-evidence reads, credential injection. |
| [supported-signal-decisions.md](workflows/supported-signal-decisions.md) | agent | V2/V3 decision commands, the 8 gates, provider reads, exit codes. |
| [retained-stock-observations.md](workflows/retained-stock-observations.md) | agent | Observe/read/compare handles, comparability, exit codes. |
| [watchlist-factual-screen.md](workflows/watchlist-factual-screen.md) | agent | Explicit watchlist close-direction screen end to end. |
| [causal-setup-screen.md](workflows/causal-setup-screen.md) | agent | The causal Structure break screen and its limits. |
| [loss-scenario.md](workflows/loss-scenario.md) | agent | Loss-scenario request schemas and arithmetic. |
| [owner-staged-nse-safety-evidence.md](workflows/owner-staged-nse-safety-evidence.md) | agent + operator | The staged safety-evidence inspection package and claim limits. |
| [single-stock-research.md](workflows/single-stock-research.md) | agent | Explain-one-stock walkthrough and consumption rules for `research-current`. |
| [single-stock-research-observation.md](workflows/single-stock-research-observation.md) | agent | Observed single-stock explanation example. |
| [single-stock-research-comparison.md](workflows/single-stock-research-comparison.md) | agent | In-process comparison contract and boundaries. |
| [single-stock-research-comparison-observation.md](workflows/single-stock-research-comparison-observation.md) | agent | Observed comparison example. |
| [causal-setup-evidence.md](workflows/causal-setup-evidence.md) | agent + developer | Pair-fact continuity/evidence contract (library / injected CLI). |
| [causal-setup-interpretation.md](workflows/causal-setup-interpretation.md) | agent | Interpretation claim boundary for candidate responses. |
| [causal-setup-age.md](workflows/causal-setup-age.md) | agent | Descriptive age count; no validity/expiry claims. |
| [causal-setup-comparison.md](workflows/causal-setup-comparison.md) | agent | Pair comparison facts. |
| [causal-setup-event-continuity.md](workflows/causal-setup-event-continuity.md) | agent | Continuity facts across observations. |
| [causal-setup-invalidation.md](workflows/causal-setup-invalidation.md) | agent | Anchored contradiction (invalidation) facts. |
| [causal-setup-level.md](workflows/causal-setup-level.md) | agent | Level facts. |
| [causal-setup-level-interpretation-v2.md](workflows/causal-setup-level-interpretation-v2.md) | agent | Level interpretation boundary. |
| [causal-setup-level-range.md](workflows/causal-setup-level-range.md) | agent | Level-range facts. |
| [causal-setup-level-range-inclusion.md](workflows/causal-setup-level-range-inclusion.md) | agent | Range-inclusion facts. |
| [causal-setup-first-inclusion-close.md](workflows/causal-setup-first-inclusion-close.md) | agent | First-inclusion close facts. |
| [causal-setup-inclusion-interpretation.md](workflows/causal-setup-inclusion-interpretation.md) | agent | Inclusion interpretation boundary. |
| [range-aware-interpretation-v3.md](workflows/range-aware-interpretation-v3.md) | agent | Range-aware interpretation boundary. |
| [github-hosted-ci.md](workflows/github-hosted-ci.md) · [self-hosted-ci.md](workflows/self-hosted-ci.md) | developer | CI procedures (not tool usage). |
| [published-oci.md](workflows/published-oci.md) · [linux-native-and-oci.md](workflows/linux-native-and-oci.md) · [macos-docker-desktop.md](workflows/macos-docker-desktop.md) · [windows-wsl2-docker-desktop.md](workflows/windows-wsl2-docker-desktop.md) | operator | Install and run the released image on each platform. |

The `causal-setup-*` family (except `causal-setup-screen.md`) and the
interpretation documents are **library / injected-CLI contracts** — none of
them is an installed console script; consume them through the Python API or the
injected CLI exactly as their documents show.

### 8.2 Top-level documents

| Document | Audience | Purpose |
|---|---|---|
| [architecture-freeze-v1.md](architecture-freeze-v1.md) | everyone | Authoritative mission, boundaries and internal-error policy. |
| [volume-context.md](volume-context.md) · [relative-strength.md](relative-strength.md) | agent | The two retained context commands in full. |
| [notes/2026-09-23-swing-completed-session-fallback.md](notes/2026-09-23-swing-completed-session-fallback.md) | agent | The owner-accepted completed-session fallback rules for agent research V2. |
| `plans/*.md` | mixed | Normative contracts and records behind each capability; the capability blocks in §3–§4 link the specific plan. |

## 9. Known documentation conflicts and follow-ups

These are known; this guide states the authoritative reading. Where prose and
code disagree, the command output wins.

1. **Two anti-manipulation gate layers are easy to conflate.**
   `signal-decisions scan` applies the V3 safety screen
   (`stock-eligibility@v3`: ≥252 history sessions, ≥INR 20 price, ≥INR 1 Cr
   median turnover, 2% circuit distance and relative spread) **and** a separate
   anti-manipulation/asset-quality stage (INR 50 price floor, 120-session
   listing floor, INR 25 Cr median turnover). The README and scan document
   quote only the second set; read the failed-rule tokens in the command's own
   output.
2. **Scan example output is stale.** The `SWING TRADING CANDIDATE SCAN` tables
   shown in the README and the scan document predate the current columns
   (industry, age, RVOL, price-action body, relative strength, retest state);
   the JSON briefs are authoritative.
3. **`volume-context.md` trailing note is superseded.** Volume/relative
   strength agent integration is delivered as V5 (`research-run-current`);
   the older "separate work" note no longer applies.
4. **Older single-stock-comparison docs say record comparison is deferred.**
   `stock-observations observe/read/compare` is delivered; see
   [retained-stock-observations.md](workflows/retained-stock-observations.md).
5. **README "Current implementation status" predates recent sprints.** Use the
   live tracker and the plan documents for status.
6. **Standard scan universes are exact.** `signal-decisions scan`
   resolves exactly one current official universe per run (`--nifty50`,
   `--niftynext50`, `--nifty100`, `--nifty200`); `--nifty100` scans exactly the
   Nifty 100. The nightly diary uses `--nifty200`. Historical Nifty 500 evidence
   remains preserved. The separate [portfolio review](#portfolio-review)
   uses its own Nifty 500 evidence outside this command.
7. **Capture naming.** The live daily path is
   `scripts/daily_after_close_scan.sh`, which calls
   `scripts/capture_provider_data.sh` with `SWING_CAPTURE_PROVIDER=nse-bhavcopy`
   at 16:45 IST. The installed
   `efficient-current-nifty100-adjusted-capture` / internal
   `current-nifty100-bharatstock-capture` and Plan 33 are historical
   BharatStock rollback paths, not the live provider.
8. **Exit codes for the scan, tracking, capture and download families were not
   consolidated in prose before this guide**; §2.3 records them as implemented
   at this revision.
9. **`signal-decisions --help` lists subcommands without descriptions.** Use
   the tables in §3–§4 for their meanings.
10. **Some private launchers reject `--help`** with the sanitized diagnostic by
    design: `point-in-time-snapshots`, `capture-forward-adjusted-ohlcv`,
    `efficient-current-nifty100-adjusted-capture`, `historical-validation-gate`,
    `market-regime-acquisition-decision`, and `market-data regime-current` exit
    `2`; `evidence-readiness` exits `3`.
    Take their invocations from this guide and their contracts.

Follow-ups (not changes made by this guide): correct the stale scan example and
the superseded notes above in their own documents; reconcile the anti-manipulation
prose with the two implemented gate layers.

## 10. Keeping this guide current

When a consumer-facing capability is added or changed, update §3–§4 here and the
README pointer in the same change; normative detail stays in the linked
contracts. Documentation-only edits to this guide are verified with
`git diff --check`, direct inspection of every claim against the installed CLI
and code, and a proportionate independent review.
