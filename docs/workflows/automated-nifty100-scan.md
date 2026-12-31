# Automated Nifty Universe Scan & AI Assistant Briefing Workflow

The `signal-decisions scan` command provides a unified, 1-click scanning and research briefing workflow for human CLI analysts and external AI agent harnesses. It combines:
1. Automated **24/7 safety eligibility** screening (8 conservative rules).
2. Canonical **retained-observation pair policy** candidate evaluation: each symbol's exact previous/current `CURRENT_STRUCTURE` observation pair is evaluated by the Plan 70 policy; the scanner never invents a pair or a scanner-local causal candidate.
3. Prompt-ready **trade briefing cards** (`swing-trade-brief@v1`) with display-projected stop references, risk per share, and deterministic explanation ledgers.

---

## 1. Prerequisites and Credential Injection

The live path reads provider inputs lazily from the execution environment:
* **NSE bhavcopy**: official public archive for daily bars; no BharatStock
  subscription key is required for the live path.
* `UPSTOX_ACCESS_TOKEN`: live quotes, circuit limits, corporate actions, and
  the calendar/mapping evidence.
* `BHARATSTOCK_API_KEY`: only for an explicit BharatStock rollback or historical
  replay. Do not mix it with NSE evidence.

We use **Doppler** to inject credentials securely without exposing secrets on the command line or saving them to disk:

```bash
doppler run -- signal-decisions scan [OPTIONS]
```

---

## 2. Running the Scanner

### A. Scan an Exact Nifty Universe

With no universe flag or explicit list, `signal-decisions scan` uses Nifty 500 and NSE Bhavcopy. The evening timer uses the same scope. It retains the official constituent file retrieved on that IST session and binds the scan to its digest. All source rows are represented. Only EQ instruments are admitted to scan decisions and the breadth cohort. BE, RR and verified exchange placeholders remain visible with an unsupported-series reason. The source can contain 500 or 501 unique rows.

Explicit legacy scopes remain `--nifty50`, `--niftynext50`, `--nifty100` and `--nifty200`. These keep their original evidence and telemetry. The morning timer reads the prior evening's immutable V3 result and rejects a missing, stale, unbound or wrong-universe decision. It does not rescan.

**Candidate carry.** A confirmed upward `BOS` remains a research candidate for
one through five completed sessions while the event is unchanged, no later DOWN
`CHOCH` of the original supporting low was observed, the completed close stays
above the original broken high, the quote stays above the supporting low, safety
is eligible, and the price has not moved more than one structural risk unit
(`broken high − supporting low`) above the breakout. The policy identifier for
this behavior is `supported-signal-decision-policy@v2`.

**Timing.** Scans and research commands may be run at any time. The scheduled
nightly runner is `scripts/daily_after_close_scan.sh`, tracked in this
repository; install its systemd user timer with
`scripts/install_research_schedule.sh` (units are tracked under
`scripts/systemd/`, so a lost home directory is repaired by re-running the
installer; `--check` reports any unit missing from the running system). It writes
diary pages to
`$SWING_STORAGE_ROOT/daily-scan/` (default
`~/SwingTradingAIAssistantData/daily-scan/`), never to an ad-hoc home folder,
and injects credentials through an explicit Doppler project/config scope
(`SWING_DOPPLER_PROJECT`, `SWING_DOPPLER_CONFIG`) without mutating global
Doppler configuration. It carries a before-16:45-IST skip, a weekend skip, a
retained-calendar NSE closure skip, and a duplicate same-day page skip so the
diary does not capture intraday, not-yet-published, or duplicate data. After a
successful scan with at least one candidate it also runs the deterministic
`swing-analysis` artifact and `market-data research-run-current --contract-version v2`
for exactly those candidates, writing `analysis-YYYY-MM-DD.json` and
`research-YYYY-MM-DD.json` beside the scan page. Those post-scan stages never
alter the scan page or its decision, and a post-scan failure is logged in the
matching `.err` file without failing the scan. The guards apply to the scheduled
job only and do not restrict on-demand scans or `market-data` research commands.
Interpretation and prior-candidate tracking remain manual; the ledger entry and
its off-device copy are written by the runner.

**Moving or cloning the checkout.** A virtual environment is not relocatable:
console-script shebangs, the editable-install `.pth`, and `activate` embed
absolute paths. The runner derives its repository root from the script location
and reuses `SWING_REPO` only as an override; it resolves Doppler from
`DOPPLER_BIN`, then `PATH`. Before scanning it runs
`scripts/ensure_local_environment.sh`, which verifies that `.venv` belongs to
this exact directory and rebuilds it from `uv.lock` with `uv sync --frozen
--extra dev --python 3.11` when it does not. Run the same script manually after
a move or fresh clone, and re-run `scripts/install_research_schedule.sh`; its
`--check` now reports `STALE: <unit>` when an installed unit still names another
checkout.

The same preflight verifies source-at-rest permissions before any provider
work. The runtime identity verifier rejects group/other-writable source, and a
checkout written under `umask 002` can leave tracked `.py` files at `0664` after
`git pull` or a merge. The preflight removes only those write bits under
`src/swing_trading_ai_assistant` and records the repaired count in
`environment-<date>.log`. It never changes source content or runtime-identity
manifests, and it stops on a symlinked, hard-linked, foreign-owned, or otherwise
changing source path. A content/manifest mismatch is not repaired: the pass
still fails closed. `scripts/ensure_local_environment.sh --check` reports the
same condition as `environment_stale` without writing. A missing or
non-executable preflight stops the timer with `environment_unavailable`; it is
never silently skipped.

The OCI image is unaffected by host paths: it installs into `/opt/app` and
receives private storage through a bind mount.

```bash
doppler run -- signal-decisions scan \
  --storage-root /absolute/path/to/SwingTradingAIAssistantData \
  --nifty500 \
  --provider nse-bhavcopy \
  --output table
```

### B. Scan an Explicit List of Stocks

```bash
doppler run -- signal-decisions scan \
  --storage-root /absolute/path/to/SwingTradingAIAssistantData \
  --symbol TECHM \
  --symbol LTM \
  --symbol PFC \
  --symbol INFY \
  --symbol TCS \
  --provider nse-bhavcopy \
  --output table
```

### C. Output Formats

* `--output table` *(Default)*: Formatted ASCII/Unicode summary table for terminal display.
* `--output json`: Compact canonical JSON adhering to `swing-trade-scan@v3` for automated ingestion.
* `--refresh`: Admit a new `CURRENT_STRUCTURE` observation for each symbol so the retained pair state can advance. Without it, an existing state is replayed (or a retained observation bootstraps the first seed); a scan never pairs stale data or invents a new predecessor.

When no later completed session exists, the scan re-evaluates the stored
previous→current pair without advancing state. Re-running on the same session
therefore returns the same candidate result; `--refresh` on the same session
also re-evaluates that pair and does not advance. Only a genuinely later
observation advances the pair.

The scan timestamp is a research-run label, not a market session. Runs on
weekends and exchange holidays reuse the same last completed sessions, so their
candidate facts must match the prior run on those sessions even though the
research label differs.


### D. Retain exact decision evidence for later qualification

Use `--retain-decision-evidence` when a scan must be retained as an immutable
private input to later historical or AI qualification:

```bash
doppler run -- signal-decisions scan \
  --storage-root /absolute/path/to/SwingTradingAIAssistantData \
  --symbol INFY \
  --retain-decision-evidence \
  --provider nse-bhavcopy \
  --output json
```

The response is a `scan-decision-evidence-envelope@v1` containing the unchanged
`swing-trade-scan@v3` result and a `decision_evidence_handle`. Read that exact
record later without a provider call:

```bash
signal-decisions read-decision-evidence \
  --storage-root /absolute/path/to/SwingTradingAIAssistantData \
  --decision-evidence HANDLE \
  --output json
```

The readback rejects altered, missing, substituted, or incompatible retained
observations. It is evidence retention only—not historical replay, an AI-model
evaluation, a performance/profit claim, execution-cost evidence, or trading advice.

Aggregate the retained evidence into the reachable G09 measurement:

```bash
signal-decisions measure-decision-evidence \
  --storage-root /absolute/path/to/SwingTradingAIAssistantData \
  --output json
```

Optional `--split-at <instant>` partitions retained scans into earlier/later
subsets with an explicit no-future-leakage guard; optional
`--execution-convention` records the caller-named execution assumption.
`--since <instant>` selects an explicit runtime segment; records before the
boundary are reported as metadata-only `excluded_handles` and never admitted.
`--dedupe-by-day` keeps the latest page per scan date and reports older pages
as metadata-only `superseded_handles`. The
report measures the mandatory policy independently from optional context,
performs no AI evaluation, and always lists the external prerequisites that
remain hard final-qualification gates (per-decision-date historical backfill,
out-of-sample/walk-forward evidence, an approved execution cost/slippage
convention, named AI model/source with immutable prompt/output provenance, and
return/profitability evidence). It never simulates or invents those results.

Grade exactly one retained decision page against the frozen G09 opportunity
recipe (owner-accepted 2026-10-19):

```bash
signal-decisions grade-decision-evidence \
  --storage-root /absolute/path/to/SwingTradingAIAssistantData \
  --provider nse-bhavcopy \
  [--decision-evidence HANDLE] \
  [--output json|table]
```

`--provider` binds the capture revisions used for the ten forward sessions.
Pass `nse-bhavcopy` for live NSE pages; the default `bharatstock` remains only
for historical BharatStock pages. The closed scan-page schema does not carry a
provider field, so pass the same provider that produced the page; the grader
filters the revisions to that provider and records each row's actual
`bar_source.provider_source`.

Without `--decision-evidence`, the command grades the latest retained page by
`scan_timestamp` then handle; a second handle in one invocation is refused. It
re-admits the page and one capture revision per symbol, resolves the decision
session from the retained official calendar, and evaluates the first ten later
sessions only. It retains nothing and makes no provider, network, credential,
clock, or ledger-vault access. Missing bars are never backfilled: they remain
`PENDING` or `UNAVAILABLE`, and every page row stays in the base-rate
denominator. Pass-shape ingredients are printed only when the window is
complete, and no single-page report is a pass/fail, profitability, or advice
claim. The frozen contract, bounds, and interpretation notes are in
[Plan 81](../plans/81-g09-decision-opportunity-grading.md).

Aggregate the single-page reports over an explicit segment without changing the
recipe or inventing a completed window:

```bash
.venv/bin/python scripts/g09_series_report.py \
  --storage-root /absolute/path/to/SwingTradingAIAssistantData \
  --provider nse-bhavcopy \
  --since 2026-10-24T00:00:00.000000Z \
  --dedupe-by-day \
  --output json
```

The series report selects retained pages by `scan_timestamp`, keeps the newest
page per decision day when `--dedupe-by-day` is set, and grades each selected
page with the same grader. It is read-only and reports `series_state` as
`COMPLETE` only when every selected page has a completed ten-session window;
otherwise it is `PENDING`. `UNAVAILABLE` pages are reported separately. It does
not turn a partial series into a pass/fail, profitability, or advice claim.

### E. Retained pair state and daily progression

The scanner persists at most one new admitted pair transition per symbol per
scan under the private `scanner-pair-state-v1/` namespace:

1. The first admitted observation seeds the state and the symbol is reported as
   an explicit non-candidate (`OBSERVATION_PAIR_SEEDED_BOOTSTRAP`); no predecessor is
   fabricated. A runtime-identity change starts a new generation: its first
   `--refresh` scan is a bootstrap of this kind for every symbol and is not a
   no-candidate market result; eligible seed rows use
   `OBSERVATION_PAIR_SEEDED_BOOTSTRAP`, and the CLI writes a `BOOTSTRAP:` warning
   to stderr whenever any symbol seeded, independent of safety precedence. When
   the newest closed session's data is not published yet, the scan binds the
   latest available completed session and writes `LATEST_AVAILABLE`; when
   pair state is empty it seeds the prior completed session and evaluates the
   newest available pair in the same request (`BOOTSTRAP_PAIR`), so one command
   always yields a page. An explicit `--sessions-back N --refresh` still binds
   older sessions for historical runs and writes `SESSIONS_BACK`. A
   no-refresh first scan with an unreadable/stale retained handle reports
   `OBSERVATION_PAIR_BOOTSTRAP_REQUIRES_REFRESH`.
2. A later distinct admitted observation forms the exact previous/current pair,
   is evaluated by the canonical policy, and only then advances the state.
3. Re-scanning the same admitted observation replays the canonical policy result
   (`CAUSAL_REPLAY_HAS_NO_NEW_CONFIRMATION`) instead of recreating a candidate.

Malformed, foreign, race-conflicted, or runtime-mismatched state fails closed as
`OBSERVATION_PAIR_STATE_UNAVAILABLE` with an `UNKNOWN`/`UNKNOWN` row, and every
requested symbol still appears exactly once in `candidates` or `other_stocks`.

### F. Filling a missed completed session

A missed scheduled run is recoverable. Never say a completed session cannot be
researched, and never present the reconstruction as an as-published record.

1. **Download first.** Run `scripts/capture_provider_data.sh` with
   `SWING_CAPTURE_PROVIDER=nse-bhavcopy` for tail gaps, or
   `equity-data-download --provider nse-bhavcopy --start/--end` for an older
   range. Verify the target session exists in the NSE raw cache
   (`bhavcopy-raw/source=nse-cm/format=udiff/session=<date>`) and the adjusted
   store (`adjusted_daily/provider=nse-bhavcopy`).
2. **Fill oldest → newest.** Compute `N` as the number of completed official
   sessions between the target and the newest official close at run time, then:

   ```bash
   doppler run -- signal-decisions scan \
     --storage-root /absolute/path/to/SwingTradingAIAssistantData \
     --nifty200 --refresh --sessions-back "$N" \
     --retain-decision-evidence --provider nse-bhavcopy --output json \
     > daily-scan/scan-<target-session>.json \
     2> daily-scan/scan-<target-session>.err
   ```

   Require the `SESSIONS_BACK: 200 symbol(s) bound …` warning. Do **not** run the
   newest session first: pair state advances per scan, and a later backfill for
   an older session hits `current_session <= stored_session`, replays the stored
   pair, and labels newer facts with the old session.
3. **Run the deterministic post-scan stages** with the target date: breadth,
   benchmark freshness, paper tracking, `swing-analysis … --output json`,
   `swing-analysis --lifecycle … --output json`, and `scripts/pass_report.py`.
4. **Skip per-stock dossiers.** `market-data research-run-current` is a
   current-session command; running it now would attach later facts. State
   "dossiers not run: reconstructed session" in the report and answer. The filled
   2026-11-09, 11-11 and 11-12 passes follow this rule.
5. **Write the ledger entry** with
   `scripts/write_scan_ledger_entry.py --status recorded` (owner-requested) and
   include the exact `--sessions-back N` command. Do not use `--backfill`: that
   flag reconstructs an entry from an already-retained page, not a new
   retrospective scan.
6. **Sync and verify**: `rclone copy "$SWING_LEDGER_ROOT"
   gdrive:SwingResearchLedger --update`, then
   `scripts/check_ledger_coverage.py --handle <handle> --output table`.
7. **State the limitation** in the delivered answer: candidate structure and age
   bind the target session; safety quotes, circuit distance and turnover were
   fetched live at run time (`SESSIONS_BACK`). The pass is reconstructed after
   the fact and must not be described as the missed day's as-published decision.

Precedent: on 2026-11-13 the 2026-11-09, 2026-11-11 and 2026-11-12 sessions were
filled with `--sessions-back 3`, `2` and `1` respectively.

---

## 3. Terminal Table Output Example

```text
================================================================================
SWING TRADING CANDIDATE SCAN — EXPLICIT (2026-10-16T09:29:57Z)
================================================================================
Scanned: 5 | Candidates: 2 | Eligible: 3 | Ineligible: 2 | Unknown: 0
--------------------------------------------------------------------------------
CONFIRMED RESEARCH CANDIDATES:
SYMBOL     PRICE      SETUP    DATE         BROKEN HIGH  STOP REF   RISK/SH   
--------------------------------------------------------------------------------
LTM        INR 4387.4 UP CHOCH 2026-10-13   INR 4183.6   INR 3905.6 INR 481.8 
PFC        INR 335.0  UP CHOCH 2026-10-12   INR 332.25   INR 313.35 INR 21.65 
--------------------------------------------------------------------------------
FILTERED BY SAFETY POLICY (2 stocks):
  - TECHM: LOW_PRICE_AND_CIRCUIT_DISTANCE (Price: INR 1779.6)
  - TCS: SUPPORTED_CORPORATE_ACTION_BLACKOUT (Price: INR 2462.1)
--------------------------------------------------------------------------------
```

---

## 4. Understanding the Trade Briefing Card (`swing-trade-brief@v1`)

When `--output json` is selected, each candidate includes a prompt-ready `swing-trade-brief@v1` payload:

```json
{
  "schema": "swing-trade-brief@v1",
  "symbol": "LTM",
  "isin": "INE214T01019",
  "exchange": "NSE",
  "decision": "RESEARCH_CANDIDATE",
  "candidate_summary": {
    "current_price_inr": "4387.4",
    "setup_event": "CHOCH",
    "setup_direction": "UP",
    "event_session": "2026-10-13",
    "age_completed_sessions": 3,
    "broken_high_level_inr": "4183.6",
    "supporting_stop_reference_inr": "3905.6",
    "risk_per_share_inr": "481.8",
    "invalidation_condition": "Daily close strictly below supporting stop reference"
  },
  "safety_eligibility": {
    "status": "ELIGIBLE",
    "explanation_ledger": [ ... 8 safety rule entries ... ]
  },
  "ai_guidance": {
    "allowed_claims": [
      "State the display projection shows a CHOCH setup at level INR 4183.6 on session 2026-10-13; the canonical pair-policy result and evidence remain authoritative in policy_decision.",
      "State current quote price is INR 4387.4.",
      "State the display projection's supporting stop reference is INR 3905.6 (not a policy anchor; canonical relations are in policy_decision.causal_evidence).",
      "State the display-implied risk per share is INR 481.8 (current price minus the display stop reference).",
      "State the display projection's candidate age is 3 completed session(s) (within the 1–5 freshness window); the canonical candidate age is in policy_decision.causal_evidence.",
      "State all 8 conservative safety eligibility gates passed (turnover, history, circuit distance, book liquidity, and 7-day corporate action blackout)."
    ],
    "forbidden_claims": [
      "Do not predict future percentage returns or guaranteed profitability.",
      "Do not set speculative target prices, reward multipliers, or profit-taking exits.",
      "Do not issue automated broker orders, capital allocation advice, or position sizes."
    ]
  }
}
```

The full card also attaches `policy_decision` (the canonical pair-policy result with its `causal_evidence`) and `optional_context`; both are omitted from this display example.

---

## 5. External AI Assistant Integration (Outcome G06)

To have an AI assistant (ChatGPT, Claude, or a local harness) synthesize plain-English briefings for human traders:

### Canonical Prompt Template

```text
System: You are an objective financial research assistant. Your task is to explain
the following deterministic swing trading briefing card to a human trader.
You MUST adhere strictly to the allowed claims in ai_guidance. You MUST NOT make
any of the forbidden claims (no profit promises, no target prices, no broker instructions).

Briefing Card JSON:
{PASTE_SWING_TRADE_BRIEF_JSON}
```

### Expected AI Assistant Output

> **Candidate Briefing: LTIMindtree (LTM)**
> * **Status:** Confirmed Research Candidate (`RESEARCH_CANDIDATE`)
> * **Current Price:** ₹4,387.40
> * **Setup (display projection):** Upward Change of Character (`UP CHOCH`) shown on October 13, 2026 at level ₹4,183.60; the canonical pair-policy result and evidence are authoritative in `policy_decision`.
> * **Setup Freshness (display projection):** 3 completed sessions elapsed (within the 1–5 session freshness window); the canonical candidate age is in `policy_decision.causal_evidence`.
> * **Protective Stop Reference (display projection):** ₹3,905.60 (supporting swing low; not the policy's invalidation anchor).
> * **Display-Implied Risk per Share:** ₹481.80 (current price minus the display stop reference).
> * **Display Invalidation Note:** A daily close strictly below the display stop reference (₹3,905.60); canonical invalidation status is in `policy_decision.causal_evidence`.
> * **Safety Clearance:** Cleared all 8 safety screening gates: 287 completed history sessions, 20-day median turnover exceeding ₹1,000 Crore, quote within circuit limits, and zero corporate action blackout events in the next 7 days.

---

## 6. Candidate retention and ordering

The scan is a research screen, not a portfolio constructor. It retains every
member that satisfies the candidate policy; it does not choose a 5–10 stock
basket or drop candidates to fit a slot count. Rows are ordered by the current
ranking calculation so the owner can review stronger candidates first. A rank
is not an instruction to buy, size, or allocate a position.

For the explicit legacy Nifty 200 scope, the scan resolves one exact membership, evaluates each member
once, and tags whether it belongs to Nifty 100. It keeps qualifying candidates
from both tiers. The `priority_validated_candidate_count` and
`tier2_fallback_triggered` fields describe cohort state only; the five-candidate
telemetry threshold does not gate inclusion. Nifty 50, Nifty Next 50, and
Nifty 100 scans remain exact universe scans with no cross-universe fill.

---

## 7. Anti-Manipulation & Asset Quality Filter Stage

To prevent capital risk from operator pump-and-dump schemes, newly listed volatility, and illiquid small-caps, every candidate must clear this dedicated filter before admission:

| Anti-Manipulation Gate | Policy Threshold | Reason for Rejection |
|---|---|---|
| **Newly Listed Stocks (IPOs)** | History $\ge 120$ trading sessions ($\ge 6$ months) | Rejects untested IPOs with anchor lock-in risk (`NEWLY_LISTED_EXCLUDED`). |
| **Penny / Low-Priced Stocks** | Price $\ge \text{INR } 50.00$ | Rejects sub-50 operator-dominated penny stocks (`PENNY_STOCK_EXCLUDED`). |
| **Illiquid Small-Caps** | 20-day Median Turnover $\ge \text{INR } 25.0\text{ Crore / day}$ | Rejects thinly traded small-caps prone to syndicates (`ILLIQUID_SMALLCAP_EXCLUDED`). |
| **Circuit Band Buffer** | Distance to Upper/Lower Circuit $\ge 2.0\%$ | Rejects circuit-locked stocks where exits are trapped (`CIRCUIT_PROXIMITY`). |

Industry labels for the scan come from the retained
`.nifty200-industry-mapping-v1` artifact: a closed manifest with the official
NSE source URL, retrieval time, SHA-256, and exactly 200 rows, plus the raw CSV.
The loader requires a regular file opened without following symlinks, bounds the
read, verifies the hash, the exact CSV header, symbol syntax/uniqueness, and
non-empty bounded industry labels before use. It falls back to the older Nifty
100 mapping only when the Nifty 200 artifact is absent or invalid, and verifies
that fallback file's content-addressed hash too. Missing or invalid labels remain
`Unknown`; industry is context and never changes a candidate decision.

## Candidate analysis (post-scan)

The scan remains the decision layer. The missing price-action/SMC facts are a
separate, additive analysis artifact; they do not change candidate status or the
scan schema:

```bash
doppler run -- swing-analysis \
  --scan-json ~/SwingTradingAIAssistantData/daily-scan/scan-YYYY-MM-DD.json \
  --storage-root ~/SwingTradingAIAssistantData \
  --provider nse-bhavcopy \
  --output json
```

The artifact schema is `swing-analysis@v2`. Per candidate it reports ATR20,
ATR-percent, event-session volume versus the prior 20-session average and
median, completed-bar retest state, 252-session swing support/resistance
clusters with nearest levels and ATR distances, weekly trend, a real
last-bearish-candle demand zone, ATR-normalized extension and risk, and explicit
flags.

It also evaluates `swing-analysis-policy@v1` and returns a deterministic
`members[].policy.outcome` (with report-level `policy.outcome_counts` and
`policy.gate_counts`):

| Outcome | Rule |
|---|---|
| `QUALIFIED` | Every gate `PASS`. |
| `WATCH` | No `FAIL` or `UNAVAILABLE`; at least one `PENDING` gate. |
| `NOT_QUALIFIED` | At least one gate `FAIL`. |
| `INSUFFICIENT` | No `FAIL`, but at least one gate `UNAVAILABLE`. |

| Gate | Pass rule |
|---|---|
| `ATR_AVAILABLE` | ATR20 is present. |
| `VOLUME_EXPANSION` | Event volume $\ge 1.50\times$ the prior 20-session average. |
| `CANDLE_BODY_QUALITY` | Bullish event body $\ge 60\%$ of the event range. |
| `RETEST_CONFIRMED` | Completed-bar state is `RETEST_CONFIRMED`; `TESTING`, `NO_RETEST`, and `NO_SESSIONS_AFTER_EVENT` are `PENDING`; `BELOW_LEVEL` is `FAIL`. |
| `WEEKLY_TREND_UP` | Weekly trend is `UPTREND`; `RANGE_OR_TRANSITION` is `PENDING`; `DOWNTREND` is `FAIL`. |
| `DEMAND_ZONE_VALID` | A demand zone exists and the latest close is at or above its low. |
| `EXTENSION_WITHIN_2_ATR` | Latest close is at most $2.00$ ATR above the broken high. |
| `RISK_POSITIVE` | Latest close is strictly above the structural stop. |

The policy is `PROVISIONAL_RESEARCH`: the thresholds are explicit, versioned,
and owner-directed, but have not been shown by baseline/out-of-sample evidence
to improve a trading outcome. The report preserves every scan candidate and
reports outcome and gate counts; it does not suppress, reorder, or reclassify
the scan candidate set. Flags remain available for research filtering.

### Additive research watchlist (provisional)

The strict `swing-analysis-policy@v1` outcome is unchanged. An additive
`swing-analysis-research-tier@v1` object gives a broader research watchlist:

```bash
swing-analysis --research-tier \
  --analysis-json "$HOME/SwingTradingAIAssistantData/daily-scan/analysis-YYYY-MM-DD.json" \
  --provider nse-bhavcopy --output json
```

- `RESEARCH_QUALIFIED` — critical and structural gates pass, all three soft gates strong.
- `RESEARCH_WATCH` — critical and structural gates pass, at most one soft gate weak.
- `NOT_QUALIFIED` — a critical/structural gate fails, or two soft gates are weak.
- `INSUFFICIENT` — a critical gate is unavailable or pending.

Critical gates are ATR availability, extension ≤2 ATR, positive risk and risk ≤3.5 ATR.
Structural gates are retest and demand zone: an explicit failure blocks; a pending
retest or unavailable structural fact is a flag, not a blocker. Soft gates are
volume versus prior 20-session median (strong ≥1.5x, moderate ≥1.0x), weekly
(UPTREND strong; RANGE above the 20-week average moderate), and candle body
(bullish ≥60% strong, 40–60% moderate).

The table output also prints the strict `swing-analysis-policy@v1` gate matrix
(`ATR`, `VOL`, `CANDLE`, `RETEST`, `WEEKLY`, `DEMAND`, `EXT`, `RISK`) with
`PASS` / `FAIL` / `PEND` / `UNAV` per symbol. The JSON report includes the same
facts under `members[].policy_gates` and `members[].policy_outcome`. The daily
pass report prints the matrix under `### Strict policy gates`. These are copies
of the existing policy facts; the matrix never re-evaluates or changes a gate.

### Descriptive structural levels (Phase 1a)

`swing-analysis --levels` projects the support/resistance, ATR and stop facts
already calculated by `swing-analysis@v2` into a standalone
`research-levels@v1` report. It does not change the analysis or scan schema.

```bash
swing-analysis --levels \
  --scan-json ~/SwingTradingAIAssistantData/daily-scan/scan-YYYY-MM-DD.json \
  --analysis-json ~/SwingTradingAIAssistantData/daily-scan/analysis-YYYY-MM-DD.json \
  --provider nse-bhavcopy --output table
```

The report exposes the nearest admitted resistance/support, distances in INR
and ATR, the broken high, structural stop, risk per share and risk/extension in
ATR. Status is `AVAILABLE`, `PARTIAL` or `UNAVAILABLE`; every member carries
`not_a_target: true`. These are descriptive structural levels, not target
prices, forecasts, recommendations, orders or GTT instructions. If a level or
the exact current price is unavailable, the report says so instead of guessing.

The tier is `PROVISIONAL_RESEARCH`: a research watchlist, not a strict finalist,
trade eligibility, target or recommendation. The daily report and private ledger
show the watchlist alongside the unchanged strict policy outcome.

### Full per-stock lifecycle

To project every scan member through the actual lifecycle, run:

```bash
swing-analysis --lifecycle \
  --scan-json /absolute/scan.json \
  --storage-root /absolute/storage-root \
  --provider nse-bhavcopy \
  --analysis-json /absolute/swing-analysis.json \
  --output json
```

The artifact schema is `swing-lifecycle@v1`. Each member carries ordered stages:
`UNIVERSE`, `DATA`, `SAFETY`, `STRUCTURE`, `POLICY`, `CANDIDATE_ANALYSIS`, and
`BASKET`. Statuses are `PASS`, `FAIL`, `UNKNOWN`, `INSUFFICIENT`,
`NOT_EVALUATED`, `NOT_APPLICABLE`, or `NOT_REACHED` as applicable.

The command is read-only: it reads the retained scan and pair-state
observations, makes no provider call, and mutates no state. A safety or data
stop is recorded as terminal; later stages are `NOT_EVALUATED` and are not
fabricated. Candidate analysis is attached only to policy candidates from the
scan's candidate list. The `BASKET` stage is a legacy stage name for the
candidate-analysis outcome in this projection; it does not allocate positions
or impose a fixed scan slot limit. Omitting `--analysis-json` leaves candidate
analysis stages at `NOT_EVALUATED`.

When `--analysis-json` is supplied, the report is bound to the exact scan result
identity, its report identity is recomputed and recorded, and its candidate
coverage must match the selected candidate set.

## Research delivery gate

A scan is not a delivered research result until its private-ledger entry is
written and synced (or the owner explicitly says skip). The answer must name the
entry path and state which layers ran. Reporting candidates before persistence is
a protocol violation.

The scheduled runner satisfies the write automatically:
`scripts/write_scan_ledger_entry.py` derives the entry from the artifacts the run
already produced and appends it once per retained handle, under
`$SWING_LEDGER_ROOT/entries/<year>/<session>-<handle8>-nifty500-scan.md`. Set
`SWING_LEDGER_ROOT` in the service unit (the installer defaults it to
`~/SwingTradingAIAgentLedgerVault`). The completed session comes from the scan
field, then from an admitted candidate ledger, then from the retained record's
admitted observation (basis `retained_evidence`), so a zero-candidate page is
still dated. If none of those establish it, the entry says `unestablished` rather
than inferring a session from the run label. Unattended writes are marked
`status: unconfirmed`; the owner confirms them in place.

Immediately after writing, the runner pushes the ledger to
`gdrive:SwingResearchLedger` with one `rclone copy --update`. That makes the
off-device copy part of the pass rather than a later hope. The runner resolves
rclone from `SWING_RCLONE_BIN`, then `PATH`; it does not assume
`/usr/bin/rclone`. Set `SWING_RCLONE_BIN`, `SWING_LEDGER_REMOTE` or
`SWING_SYNC_LOG_DIR` to override the defaults. The installer resolves the same
absolute rclone path into the tracked ledger-sync unit, so a fresh install does
not need a machine-local drop-in.

### Scheduled Rotation-4 review from the verified ledger · 25 December 2026 IST

The scheduled after-close job publishes no legacy paper projection. After the
scan page, pass report, scan ledger entry, off-device sync and coverage gate,
`swing-daily-scan.service` runs the read-only Rotation-4 readiness review with
`SWING_ROTATION4_REVIEW=1`, `SWING_ROTATION4_ADMIT_RECOVERED_REFERENCE=1` and
the explicit owner-private `SWING_OWNER_ATTESTATION` file rendered by the
installer (`SWING_OWNER_ATTESTATION` defaults to
`${XDG_CACHE_HOME:-$HOME/.cache}/swing-trading-ai-assistant/tmp/private/rotation4-owner-attestation.json`;
the file must exist, mode `0600`, when the pass runs). The runner first seals
the current session's ranked Nifty 500 watchlist with
`scripts/seal_rotation4_ranking.py` (ranking evidence only; no paper account,
inception marker, projection or custody state). It then invokes
`python -B -m research.rotation_challenger.rotation4_readiness review` inside
the explicit Doppler scope with
`PYTHONPATH="$REPO:$REPO/research/rotation_challenger:$REPO/src"`,
`--data-root`, `--ledger` (default
`$STORE/rotation4-readiness/ledger.json`), `--owner-attestation`, and
`--admit-recovered-reference` only when the explicit opt-in env is `1`. It
never passes `--record` and never writes a broker order, GTT or ledger state.
The review report stays in the validated private cache (`0600`); the daily log
receives only a sanitized pointer summary `rotation4-review-<date>.json` and
the seal receipt `rotation4-ranking-<date>.json` (both mode `0600`).

The seal receipt remains a mode-`0600` temp file until the review completes; before either pointer is published, `scripts/check_rotation4_daily_review.py`
requires `OWNER_ATTESTED_REVIEW` with zero blockers, the report digest and
review-id bound to the summary, a fresh `AFTER_CLOSE` ranking session matching
the run and sealed receipt, applied owner attestation with its declared
reserve (owner attestation currently binds `cash_reserve_bps=500`: 5% reserve /
95% deployment; usable cash must equal the exact ceiling-minus-reserve
arithmetic), four reconciled ledger cash allocations summing to settled cash,
verified strategy/external custody and external GTT rows, no unresolved
activity, manual-entry rows only for the active allocation, and zero submitted
orders. Any failure, missing/unreadable attestation, blocked review, stale
session or receipt mismatch fails the pass with sanitized diagnostics, removes
prior same-date pointers before a retry and leaves no BLOCKED/null placeholder.
Missing evidence never degrades into simulated quantities. The legacy
`SWING_DAILY_PAPER` mode, `rank-first-evening`, `rank-first-morning`,
`rank-first-simulation-*` writers and `scripts/daily_delivery_simulation.sh`
are retired (the wrapper exits `78` and writes nothing); existing retained
legacy files remain read-only history, are never treated as current quantities,
and `broker_now` ignores retired legacy evening placeholders.

The after-close research-default projection (`research-default-YYYY-MM-DD.json`)
is evaluated separately from the Rotation-4 review and consumes only the
canonical sealed ranked watchlist produced by the ranking seal (never the
retired `rank-first-evening` file). It records expected versus actual session,
independent primary/comparison profile status, `current_eligibility`, and
deduplicated freshness alerts with recovery clearing; a failed or closed-day
retry removes an earlier same-date output, while dry runs preserve retained
files. The projection validates the sealed ranking envelope and binds it to
the session, universe, input identity, and exact shadow ledger entry, preserving
a durable nonprivate `research-default-evidence-YYYY-MM-DD.json` reference
instead of a deleted temporary summary. That evidence reference and all
current eligibility are reserved for a complete `COMPUTED` run: `PARTIAL`
outputs clear evidence references and hashes, mark every profile non-current
(`current_eligibility: false`), retain only diagnostic profile data plus a
verified session when independently established, and remain `PARTIAL` (never
upgraded) when read by the next morning pass. Preflight and helper failures record
failed state, preserve original exit codes, and use the same deduplicated
alert/recovery discipline; corrupt alert state is never silently reset. A valid
Rotation-4 ranking or review pointer does not imply default-profile success.

The same installer enables `swing-premarket.timer` at **08:30 IST** for the
factual retained-evidence premarket brief only. The legacy Rank-First morning
paper projection and its `rank-first-morning`/simulation outputs are retired
with `SWING_DAILY_PAPER`; the brief wrapper remains independent and reads no
broker data. The primary research timer remains `swing-daily-scan.timer` at
**16:45 IST**; capture is the first stage of that pass and the scan/research
target is **17:30 IST**. Refresh installed units with
`scripts/install_research_schedule.sh --refresh`, which renders each unit to a
private temp file, atomically replaces it and runs only `daemon-reload` and
status (it never enables or starts a timer). Full installation remains the
explicit `scripts/install_research_schedule.sh` path.
The separate 20:00 capture head-start unit has been removed. This does **not**
disable capture: `swing-daily-scan.service` runs `capture_provider_data.sh` as
its first stage, waits for an active capture, retries an incomplete receipt,
and fails closed before the scan. `--check` requires the pre-market, scan,
ledger-sync and backup timers to be enabled. The capture stage runs
`scripts/capture_provider_data.sh`, which warms the provider raw evidence and
updates the adjusted benchmark store for the selected scope. The evening runner
first captures the official membership source. The raw and adjusted stages
carry the same constituent-source identity and the adjusted planner uses a
verified session calendar. An incomplete or inconsistent capture receipt
blocks the scan. Legacy Nifty 200 research can be restored by setting
`SWING_SCAN_UNIVERSE=nifty200` for both the evening and morning units and
reloading the user systemd configuration. Existing evidence stays under its
original scope.

The default provider profile is `nse-bhavcopy`: the raw stage warms the
immutable NSE bhavcopy source cache, the adjusted stage writes
`adjusted_daily/provider=nse-bhavcopy`, and the scan reads the same provider
directory. Set `SWING_CAPTURE_PROVIDER=bharatstock` and
`SWING_SCAN_PROVIDER=bharatstock` together to roll back to the legacy profile;
the two profiles never share a request identity or a dataset directory.

Capture is incremental and additive. The raw stage reads each member's newest
retained `bharatstock-session-cache-v1` session and requests only the newer
range; a member that already reaches the requested end makes no provider
request. When that successor range has no provider session yet (a weekend,
holiday, or unpublished close), the member is recorded as `NO_NEWER_SESSION`
with the retained session kept as the latest fact, not as a data failure; a
non-trading run therefore does not look like a capture failure. An empty history
for a member with no retained session is still a failure. A valid cache record is accepted only when it matches the client's full
reader: identity, record digest, OHLC and volume constraints, response digest
tuple, and a UTC retrieval instant. Returned session files are verified after
the client write; a missing or invalid write fails the member instead of being
reported as captured.

The adjusted stage works per 100-member cohort. It reads the retained
`adjusted_daily` store per instrument using the production `isin`, `exchange`,
`symbol`, and `session` columns, skips a cohort only when every one of its
instruments already has the requested session, and otherwise requests only that
cohort's still-missing members from the range after its oldest missing
instrument's latest session. Because one start serves the cohort, a missing
member whose own gap begins later re-fetches that bounded overlap (at most the
stage window, never a fully current member, and never a whole cohort that is
current). After each batch it re-reads the store and requires the whole cohort
to be current; a partial or member-local failure leaves that cohort `INCOMPLETE`.
When the only requested session is the stamp itself, the raw stage's completed
capture observed no member session at the stamp, every missing member already
has a retained prior session, and the downloader reports no valid requested
member history, the cohort is `NO_NEWER_SESSION`: the same typed no-op the raw
stage uses for a weekend, holiday, or unpublished close, not a data failure. A
stamp with an older multi-day gap, or a raw stage that failed and cannot
corroborate the stamp, is still a failure. The
adjusted stage is `COMPLETE` only when every cohort is `COMPLETE`, `SKIPPED`, or
`NO_NEWER_SESSION`. Existing sessions and request stores are reused; no retained data is
deleted, and a fully current cohort makes no provider request.

The 16:45 research runner performs the same capture as its first step, before
any scan, research, or analysis, so a later calendar or research failure cannot
discard the day's provider data. It reads the capture unit state with
`systemctl --user show -p ActiveState --value` and treats `activating`,
`deactivating`, and `reloading` as busy, so a starting or stopping head start is
never duplicated. It also probes the storage-root `.ingestion.lock` without
waiting or creating state, so a manually started capture is detected even when
no unit is involved. An unknown or failed probe is treated as busy rather than
free. Busy is checked before a complete receipt is accepted, so an older receipt
cannot let the scan start beside a capture still writing the root. If the unit
or the lease is busy it waits; if free and the receipt is complete it skips; if
the head start timed out or failed it resumes from the checkpoint. It never
kills, discards, or duplicates the active capture. The raw capture script holds
the same lease for its run, so a raw-only manual capture is visible to the
probe; the separate `scripts/backfill_bharatstock_gap.py` operator tool does not
participate in that lease.

One 2700 s preflight deadline covers the unit wait, the lease wait, and the
capture resume. If the holder is still busy at the deadline, the pass fails
closed (exit 75) and does not start the scan, because capture and research must
not run concurrently. When the preflight instead finishes capture, the scan runs
and reuses the receipt. The preflight capture is bounded with `timeout
--kill-after` so a terminated capture leaves no provider child behind. The full
pass fits `swing-daily-scan.service` (`TimeoutStartSec=11400`). The Nifty 500
budget is 2700 seconds for preflight, 30 for capture kill grace, 7200 for scan
and 600 for post-scan, leaving 870 seconds of margin. The legacy Nifty 200 scan
keeps its 3600-second default. The new Nifty 500 runtime budget still needs
readback from an actual scheduled pass.

`$SWING_LOG_DIR/capture-<date>.json` (`provider-capture@v3`) records per-symbol
status, failed ISINs, per-cohort adjusted status, quota per stage, the latest
session, the universe snapshot identity, runtime identity (raw script, adjusted
cohort planner, downloader core, and composite script), and timestamps. Quota
is never summed across unlike units: the raw stage reports actual provider
requests including failed attempts, and the adjusted stage reports the
downloader's own request count with an explicit completeness flag plus a
separate submitted-instrument count and configured budget. Only a complete
receipt makes the scan reuse the captured terminal session; an incomplete one is
recorded as `CAPTURE_INCOMPLETE` in the scan error log and the scan fetches
without that reuse flag.

The same installer also enables `research-ledger-sync.timer`, an hourly one-way
`rclone copy` for entries written outside a scheduled run (backfills, manual
passes). Both paths copy new and changed files only and never delete anything on
the Drive side. The installer requires an executable regular-file rclone (from
`SWING_RCLONE_BIN` or `PATH`) and renders its absolute path; a missing binary,
directory, relative path, or path with unit/sed-ambiguous characters fails the
install instead of writing an unusable unit. Keep all three schedules
installed together: a ledger written but never synced is still single copy. `scripts/install_research_schedule.sh --check` fails when any of the three schedules
is missing, so a vanished home directory is detected rather than assumed healthy.

The writer refuses a degenerate page because recording it would create a false
"no candidates" market record. The test is the page's shape, not a list of failure
codes: a genuine market result always admits at least one member to the safety
screen, so a page where no member reached a safety outcome means the pass stopped
upstream. This matters because the scan reports the first eligibility rule id,
and observation and safety use different providers: an allowlist of observation
codes would miss a rejected Upstox credential and record that failed pass as a
real zero-candidate day.

Check coverage over any segment:

```bash
python scripts/check_ledger_coverage.py \
  --storage-root /absolute/path/to/SwingTradingAIAssistantData \
  --ledger-root /absolute/path/to/SwingTradingAIAgentLedgerVault \
  --since 2026-10-19
```

It exits `1` and lists every session with a real retained page that no ledger
entry cites. Coverage is per retained page and matched by its exact handle: a
same-day note that shares only the date does not count, and every page that
admitted market facts needs its own entry. `DEGENERATE_ONLY` days are reported
separately and do not fail the check.

A pass fails, rather than reporting success, when the entry cannot be written or
the off-device copy fails. An unset `SWING_LEDGER_ROOT` is a configuration
failure for a scheduled run. Writers serialise on a lock outside the vault and
publish atomically: the entry is written, permissioned and flushed to disk as a
temporary file, then linked into place and the directory entry synced, so an
interruption can leave only a stranded temporary file, never a partial entry
that a retry would accept as existing. Staging names are excluded from both
`rclone` paths, so a stranded one never becomes a permanent remote object.
Backfill a missing day from its retained page without rerunning research:

```bash
python scripts/write_scan_ledger_entry.py \
  --scan-json "$ROOT/scan-decision-evidence-v1/<handle>.json" \
  --ledger-root "$LEDGER" --provider nse-bhavcopy \
  --status recorded --backfill
```

## When every member is unavailable

A rejected or missing provider credential surfaces per symbol as an unready
observation, which is indistinguishable from a market with nothing to report. Two
diagnostics close that gap without changing the scanner's identity contract:

- `signal-decisions scan` writes `PROVIDER_CHECK` to stderr when every evaluated
  member stopped at `OBSERVATION_STRUCTURE_NOT_READY`, naming the Doppler scope to
  verify (`SWING_DOPPLER_PROJECT` / `SWING_DOPPLER_CONFIG`).
- The pass report prints the same finding under data quality.

Neither turns the pass into a market verdict. A hand-run scan without the
explicit Doppler scope is the common cause; the scheduled runner sets it per
command.

## Deterministic pass report

Every pass writes `report-YYYY-MM-DD.md` beside its artifacts:

```bash
python scripts/pass_report.py --storage-root /absolute/path/to/SwingTradingAIAssistantData
```

It restates the recorded session, member counts, candidates with their gate
outcomes, breadth trend and data-quality notes. It copies values; it does not
rank, score, recommend or predict, and it marks a missing artifact as missing
rather than inferring one. The report exists so a pass is readable without an
agent, not to replace interpretation.

Exit codes: `0` rendered, `1` no scan page for the requested date, `2` invalid input.

The report distinguishes the run label from the completed session: the label is
the date the pass ran, while the session comes from the retained record's admitted
observation and renders `unestablished` when no evidence establishes it. A pass
that overwrites a same-date page replaces its derived artifacts — analysis,
dossiers and lifecycle — and a zero-candidate overwrite removes them, so an
earlier pass cannot be reported as the current one. The immutable prior scan
remains available by its retained evidence handle.

## Forward paper observation

Every pass registers its research candidates and follows them forward, so the
screen can be measured instead of argued about:

```bash
signal-decisions track --storage-root /absolute/path/to/SwingTradingAIAssistantData \
  --provider nse-bhavcopy \
  --log-scan /absolute/path/to/daily-scan/scan-YYYY-MM-DD.json --output table
```

The runner does this automatically after each scan and writes
`paper-tracking-YYYY-MM-DD.json`. There is no holding, no order, and no
performance claim: this is measurement only.

| Rule | Value |
|---|---|
| Entry | the candidate's event-session price |
| Stop | its display stop reference |
| Target | 2R |
| Horizon | 10 completed sessions, then `WINDOW_EXPIRED` |
| Data source | the record's explicit `price_provider`: BharatStock records use the scan's retained per-session bars; `nse-bhavcopy` records use `adjusted_daily/provider=nse-bhavcopy`. The two are never combined in one tracking report. |
| Integrity guard | a bar whose session range leaves ±25% of the previous close is discarded as an adjusted/unadjusted splice |

The data-source rule matters: entry price comes from a live quote, so evaluating
it against an adjusted series mixes bases and produces impossible multiples. For
NSE records the forward bars are explicitly read from the same
`adjusted_daily/provider=nse-bhavcopy` store, and the ±25% splice guard still
rejects an adjusted/unadjusted break. The guard exists because that failure was
observed (a `+40R` result for a stock that never moved 40 risk units).

A pass may be logged as an envelope (`{decision_evidence_handle, scan}`); the
command accepts either that or a bare scan result.

## When a pass fails

A stalled provider call used to consume the whole pass: the service hit its
one-hour systemd limit, an empty `scan-YYYY-MM-DD.json` survived, and nothing
reported the loss.

Three behaviours now make that loud instead of silent:

- **The scan is bounded.** `SWING_SCAN_TIMEOUT` wraps the scan. The default is
  7200 seconds for Nifty 500 and 3600 for legacy Nifty 200. A timeout exits
  `124`, logs `scan exceeded Ns; page discarded`, and fails the unit.
- **A failed scan leaves no page.** Any non-zero scan exit removes
  `scan-YYYY-MM-DD.json`, because a partial or empty page is not evidence and a
  later reader could mistake it for a no-candidate market.
- **The pass ends with a coverage check on this page.** The page's own evidence
  handle is checked (`check_ledger_coverage.py --handle`), not a date window: a
  scan can bind an older completed session, and a date filter would then pass
  vacuously. A gap fails the unit the same night and writes
  `coverage-YYYY-MM-DD.log`.

A transient network stall is still possible; it now costs one retry rather than a
silently missing research day.

## Gate friction report

A run of zero qualified candidates cannot by itself distinguish three causes: the
market produced no setups, a threshold is mis-specified, or a threshold is correct
but never met in this regime. This report separates them from evidence already
retained:

```bash
python scripts/gate_friction_report.py \
  --storage-root /absolute/path/to/SwingTradingAIAssistantData
```

It reads the `swing-analysis@v2` artifacts the runner already wrote and reports,
per gate, how often it `FAIL`s, stays `PENDING`, `PASS`es, or is `UNAVAILABLE`.

Three honesty rules shape the numbers:

- Only `swing-analysis@v2` documents with `swing-analysis-policy@v1` members are
  counted, so thresholds from different policy versions are never pooled.
- An unreadable or unsupported artifact is counted and reported, never dropped:
  the output prints `INCOMPLETE EVIDENCE` and exits `3`. Exit `1` means no gate row
  was counted at all, so an empty result can never read as a clean one.
- `CANDLE_BODY_QUALITY` is conjunctive (bullish **and** body at least 60%), so
  bearish observations are reported separately instead of inflating a "body
  percent" distribution that the 60% threshold cannot fix.

A gate that never passes across many sessions is a candidate for review — either
its threshold is unreachable in the prevailing regime or the policy is calibrated
for a different market. A gate that never fails is a candidate for tightening. The
report is descriptive: it does not decide, and a handful of candidate rows is not
evidence that a threshold is wrong.

## Market breadth trend

A zero-candidate week should be explainable, not mysterious. After every scan the
runner writes `breadth-YYYY-MM-DD.json` beside the diary page by running:

```bash
python scripts/breadth_trend_report.py \
  --storage-root /absolute/path/to/SwingTradingAIAssistantData \
  --sessions 20 --output json
```

It reads retained scan pages only: no provider call, no credential, no network.
Per completed session it reports the scanned universe's uptrend share, downtrend
share, regime label, cohort size and candidate count. It reports the first and
last shares plus their endpoint deltas, then labels the window `IMPROVING`,
`DETERIORATING`, `FLAT`, or `INSUFFICIENT_HISTORY` from the least-squares change
in uptrend share. Endpoint deltas are contextual facts, not the label criterion:
a series that peaked mid-window and has fallen since would otherwise read as
flat. `confluence` states whether the downtrend share moved the same way.

Two limits are stated in the output itself:

- **It is not an index.** Plan 81 records the Nifty 50 index context bar as
  deferred and admits no index source, and the scan benchmark is the median of
  the scanned stocks (Plan 74). Breadth here means member structure over the
  scanned universe.
- **It cannot reach beyond retained evidence.** The window is whatever sessions
  the store holds, and pages where no member reached a safety outcome are
  excluded, so a provider outage cannot appear as a flat market.

## Backing up the data root

Use the project-owned restic incremental backup and restore workflow in
[data-root restic backup and restore](data-root-restic-backup-restore.md).
The old full GPG archive procedure is retired.

## Benchmark freshness

The scan's `benchmark_median_return_20d` and every candidate's 20-session relative
strength are computed from `adjusted_daily/provider=nse-bhavcopy`, which the
16:45 capture maintains. Use `--provider bharatstock` only for historical
rollback comparisons. When that store lags the scanned session, those numbers
describe an earlier market.

After every scan the runner records the comparison as
`benchmark-freshness-YYYY-MM-DD.json`:

```bash
python scripts/check_benchmark_freshness.py \
  --storage-root /absolute/path/to/SwingTradingAIAssistantData \
  --provider nse-bhavcopy --output json
```

States are `FRESH`, `STALE`, and `UNKNOWN` (exit `0`, `3`, `4`). The runner
passes the page's own retained handle so the comparison binds to the session the
scan actually recorded, and wraps the stage in a 60-second deadline. The stage is
advisory: it never fails, delays, or blocks a pass, and on-demand scans remain
allowed at any time. The ledger entry restates the benchmark and relative-strength
values only on affirmative `FRESH` evidence; `STALE`, `UNKNOWN`, or a missing
advisory records them as `UNAVAILABLE`, naming both sessions where they are known.
The underlying defect is
[#397](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/397).

## Performance

The parsed instrument snapshot is cached in process memory by its immutable
content hash. The first lookup parses and validates the snapshot; later lookups
(including every other symbol in the same scan) reuse the parsed catalog. This
removes the repeated multi-second parse that previously dominated a 200-symbol
run.

NSE bhavcopy evidence is retained as raw session files under
`bhavcopy-raw/source=nse-cm` and as adjusted datasets under
`adjusted_daily/provider=nse-bhavcopy`. The capture pass warms the raw cache
first; the adjusted downloader reuses those sessions when exact, and a corrupt
or missing member fails the batch instead of silently shrinking a series.
Recent calendar-backed sessions are exact; older provider-published sessions
feed only the 252-session listing-age count, so an older gap can only fail that
count closed.

For a deliberate historical gap, use the NSE capture/download path for the
target range and verify the target session is present. The installed
`efficient-current-nifty100-adjusted-capture` and
`scripts/backfill_bharatstock_gap.py` are historical BharatStock rollback tools,
not the live path.

This is a data-acquisition tool, not a scan or research decision. It does not
reconstruct as-published point-in-time history across corporate actions.

