# Milestone B local engine closeout PRD (Issue #637, PR 1 of 2)

Status: **FROZEN CONTRACT FOR PR 1 + COMMITTED CONTRACT FOR PR 2**
Date: 2027-01-02
Governing issue: [#637](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/637)
Refs: #637

## 1. Authority and references

This document freezes the two-PR closeout contract for Milestone B (#637). PR 1
(this PR) implements the slice 1 hardening, packaging and truthful provenance
contract. PR 2 implements the vectorized ranking kernel, warm Parquet/Arrow
context cache, parameterized replay mirror and measured performance closeout.
Both PRs are additive except for the explicitly listed web/runtime files.

Authority and prior evidence:

- Issue #637 and the roadmap PRD
  [2026-12-29-beyond-16pct-cagr-roadmap-prd.md](2026-12-29-beyond-16pct-cagr-roadmap-prd.md)
  section 4 (Milestone B, lines 165–216) plus the ten-milestone status and
  acceptance checklist, specifically milestone items 5–7 (local engine worker,
  packaging/verification and simulator closeout).
- [2026-12-25-backtest-simulator-metrics-and-benchmark-analytics.md](2026-12-25-backtest-simulator-metrics-and-benchmark-analytics.md)
  for canonical `backtest-performance@v1` metrics, daily series, monthly
  drawdowns, benchmark-relative and period-return contracts.
- [2026-12-16-web-backtesting-dashboard-prd.md](2026-12-16-web-backtesting-dashboard-prd.md)
  for the bounded simulator UI and immutable report display.
- [2026-12-27-forward-paper-shadow-tracker.md](2026-12-27-forward-paper-shadow-tracker.md)
  for shadow-tracked profile identity and `promotion: none` disclosure.
- Merged predecessors: PR #641, PR #648, PR #649, PR #657 and PR #658.
- Owner live benchmark receipt on #637 (2026-12-30): cold `684.00 s`, warm
  `651.61 s`, peak RSS `5.91 GiB`, with three recorded blockers: (1) split
  Python environments (root `.venv` had `pyarrow` but no `django`; web `.venv`
  had `django` but no `pyarrow`/`polars`), (2) debug stdout pollution from
  `rotation_allocations.corrected_context()` ahead of the JSON envelope, and
  (3) non-interactive latency/RSS without the vectorized/cached path.
- Global software-engineering handbook index is unavailable on this host. It is
  recorded as an unavailable source and is not silently skipped; repository
  instructions, the roadmap PRD, existing module contracts and executable gates
  govern this delivery.

## 2. Standing guardrails and non-goals

These boundaries apply to PR 1, PR 2 and final closeout:

- `SWING_WEB_LOCAL_BACKTEST_ENABLED` remains `False` by default and
  `SANDBOXED_FIXTURE` remains the default backtest execution mode after both
  PRs. Flipping the default evaluation tooling switch requires a separate
  explicit owner approval; completing #637 does not flip the default.
- Zero strategy-logic fork. The frozen reference Python modules and retained
  artifacts under `research/rotation_challenger/` are byte-unchanged: all 75
  files listed in `run_rotation_allocation_experiment.EXPECTED_SOURCE_FILES`
  plus `reference_parity_runner.py`, `polars_backtest_kernel.py` and
  `forward_paper_shadow.py` must remain identical to the base commit
  `f05d284a05143443685808bbc2fc5b39cf21806e`. `.github/workflows/**` is also
  unchanged in both PRs. All new engine code lives in brand-new additive
  modules not present in `EXPECTED_SOURCE_FILES`.
- No `unittest.mock` / `patch.object` in new production modules (frozen legacy
  modules keep their existing code untouched), and no `pickle` deserialization
  anywhere in local-engine worker or cache modules. Warm cache serialization
  uses typed Arrow/Parquet tables only.
- No broker/order/GTT/provider calls. The worker subprocess is read-only,
  performs no network access (proven in-container with `--network=none`), never
  mutates the private ledger, and never reads or writes private account data
  outside the explicit `data_root` read-only mount. Non-equity positions remain
  always `EXTERNAL` with `allocation: null`; the account replay remains
  equity-only corrected Nifty 500.
- No private data, private absolute paths, account quantities, cash balances,
  credentials or raw portfolio trades in Git, logs, stdout/stderr envelopes or
  public GitHub receipts. Public receipts contain only sanitized aggregate
  numbers, hashes, timings and hardware facts. No `Closes`/`Fixes`/`Resolves`
  closing keywords are used in commits or docs; commits use `Refs #637`.
- Local-engine profile and cost boundary:
  - Account replay is supported locally only for canonical `BASELINE_R4` and
    `GATE_RANK_NOVOL_PLUS_RETAIN` (web alias `NOVOL25_RETAIN`; canonical
    `GATE_RANK_NOVOL_PLUS_RETAIN` is shadow-tracked with `promotion: none` and
    is disclosed honestly as an exploratory in-sample challenger).
  - `NOVOL15_CLENOW10_BREADTH42_CAP30` and
    `NOVOL15_CL10_WEEKLY3D_B42C30` stay `local_engine_supported=False` with
    explicit API/UI reason `LOCAL_ENGINE_PROFILE_REPLAY_NOT_WIRED`: their
    published research numbers came from uncommitted scratch exact-cash
    target-exposure overlays, not from a committed settled-cash account replay
    oracle. No Clenow account simulator is invented.
  - V5 and non-profile strings (`NIFTY_500`, `RANK_FIRST_R4`,
    `NOVOL15_CL10_WEEKLY5D_B42C30`, `swing-growth-v5`) are never admitted to
    local-engine execution.
  - Locally supported `cost_bps` presets are `25` and `50` because frozen
    `DeliveryExecution` accepts `extra_bps in (0, 25)` with
    `EXTRA_BY_COST = {25: 0, 50: 25}`. Shared API `cost_bps` bounds `0..500`
    remain preserved for fixture and other modes.
- Issue #637 closes only after both PRs merge and release-verification is green,
  parity + measured latency targets are verified on the real local panel,
  in-container read-only `--network=none` checks pass, and all disclosed
  boundaries are recorded. If measured latency targets are not met after
  optimization, the flag stays `false`, the measured gap is reported honestly,
  and #637 stays open or explicitly reports the unmet target; targets are never
  silently relaxed and closeout is never faked.

## 3. Slice 1 (PR 1 of 2) — exact contracts

### 3.1 Unified interpreter and dependencies

- `web/pyproject.toml` adds runtime dependencies `pyarrow>=25,<26`,
  `numpy>=2.0,<3`, `polars>=1.30,<2` (exact floor adjusted only if required for
  the frozen Polars kernel tests under the `<2` ceiling; lock records resolved
  versions).
- Root `pyproject.toml` adds `numpy>=2.0,<3` and `polars>=1.30,<2` to existing
  `pyarrow>=25,<26`; existing dependencies including `pypdf[crypto]` are
  preserved.
- Root `uv.lock`, `web/uv.lock` and hash-locked `web/requirements.lock` are
  regenerated with pinned `uv==0.9.24` (same as CI). `web/requirements.lock`
  uses the exact existing autogenerated header command text; `uv lock --check`
  and `web` export match the committed files.
- One unified interpreter serves local web `.venv`, root `.venv` and the Docker
  runtime: worker subprocess runs `[sys.executable, "-m",
  "research_browser.local_engine_worker"]` from the same environment that
  contains Django and the engine dependencies. Polars-dependent root tests
  must actually execute and pass once Polars is installed.

### 3.2 Strict worker stdio, error protocol and closed codes

- Worker request schema stays `local-engine-request@v1` / job envelope
  `local-engine-job-report@v1`. Worker error envelope schema is
  `local-engine-error@v1`: stdout contains exactly one newline-terminated JSON
  object with exactly two keys:
  `{"code":"<closed code>","schema":"local-engine-error@v1"}` (sorted, compact,
  ASCII, no NaN), never raw exception text, paths or profile strings.
- Exit status is `2` for request/validation codes and `3` for data/runtime
  codes. `main()` captures `real_stdout = sys.stdout` and wraps stdin parsing,
  `run()`, timing/serialization and `json.dumps` inside
  `contextlib.redirect_stdout(sys.stderr)`, so any frozen research `print()`
  goes to stderr and never touches real stdout. Parent spawns the worker with
  `stderr=subprocess.DEVNULL` so stderr cannot accumulate, deadlock or leak
  into persisted job state.
- Closed worker validation/request codes:
  `LOCAL_ENGINE_INVALID_PARAMETERS`, `LOCAL_ENGINE_UNSUPPORTED_WINDOW`,
  `LOCAL_ENGINE_UNSUPPORTED_CAPITAL`, `LOCAL_ENGINE_UNSUPPORTED_COST_BPS`,
  `LOCAL_ENGINE_UNSUPPORTED_PROFILE`, `LOCAL_ENGINE_DUPLICATE_PROFILE`,
  `LOCAL_ENGINE_DATA_ROOT_REQUIRED` (exit 2) and data/runtime codes
  `LOCAL_ENGINE_DATA_UNAVAILABLE`, `LOCAL_ENGINE_WORKER_FAILED` (exit 3).
- Envelope/infrastructure codes owned by the parent supervisor:
  `LOCAL_ENGINE_DISABLED`, `LOCAL_ENGINE_TIMEOUT`, `LOCAL_ENGINE_RSS_LIMIT`,
  `LOCAL_ENGINE_OUTPUT_TOO_LARGE`, `LOCAL_ENGINE_CORRUPT_OUTPUT`,
  `LOCAL_ENGINE_WORKER_FAILED`, plus existing report-validation codes
  (`LOCAL_ENGINE_REPORT_INVALID`, `LOCAL_ENGINE_REPORT_SUBSTITUTION`,
  `LOCAL_ENGINE_UNSUPPORTED_PROFILE`, `LOCAL_ENGINE_INVALID_PARAMETERS`). Every
  code has a fixed sanitized message in `_LOCAL_ENGINE_ERROR_MESSAGES`. Parent
  `_LOCAL_ENGINE_ERROR_MESSAGES` also pre-registers
  `LOCAL_ENGINE_WINDOW_TOO_SHORT` with fixed message `"Local engine window has
  too few evaluated sessions; choose a wider date range."` so the PR 2 worker
  can emit it and the parent maps it to that exact code/message.
- Worker `data_root` never silently falls back to `Path.home()`. A missing,
  null, blank, non-string or oversized `data_root` fails with
  `LOCAL_ENGINE_DATA_ROOT_REQUIRED`. A nonexistent, non-directory or unreadable
  `data_root` (`PermissionError`/`OSError` from `is_dir()`) and an empty or
  unusable `data_root` (`OSError`, `ValueError` or `KeyError` raised during
  `_build_context`) fail closed with `LOCAL_ENGINE_DATA_UNAVAILABLE` (exit 3)
  and a sanitized error envelope only (`from None`: no exception chain, path or
  canary leakage on stdout or stderr).
- Worker top-level imports stay lightweight (no `pyarrow`/`polars` import) so
  request validation and error envelopes work before heavy engine imports.

### 3.3 Slice 1 supported domain and pre-validation

- Local-engine supported request domain for PR 1:
  - `profiles`: list of 1–4 profile strings resolving to non-duplicate,
    local-supported canonical profiles (`BASELINE_R4`,
    `GATE_RANK_NOVOL_PLUS_RETAIN` / alias `NOVOL25_RETAIN`; web job validation
    continues to deduplicate aliases by canonical id; the worker rejects
    duplicate canonical profiles with `LOCAL_ENGINE_DUPLICATE_PROFILE`).
  - `from_date="2015-01-01"`, `to_date="2026-12-14"` (the frozen canonical
    2,961-session window).
  - `starting_cash_inr=1_000_000` (integer; booleans/floats rejected).
  - `cost_bps in (25, 50)` (integer; booleans rejected).
- The same constants live once in `web/research_browser/evaluation_source.py`
  (`LOCAL_ENGINE_SLICE1_WINDOW_START`, `LOCAL_ENGINE_SLICE1_WINDOW_END`,
  `LOCAL_ENGINE_SLICE1_CAPITAL_INR`, `LOCAL_ENGINE_SUPPORTED_COST_BPS`) and are
  enforced in all four places:
  1. worker `_validate_request`;
  2. `job_executor.validate_local_engine_subprocess_parameters` called before
     spawning the subprocess (and `data_root` required check before spawn);
  3. `jobs.py` `_validate_backtest_parameters` when configured execution mode
     is `LOCAL_ENGINE`, returning explicit `INVALID_PARAMETERS` messages for
     out-of-domain window/capital/cost;
  4. `evaluation_views._backtest_form_options()["local_engine"]` and
     `Backtests.tsx` local-mode input bounds, presets, profile disabling and
     actionable validation messages.
- User-facing errors are explicit and actionable; bad bounds never surface as
  opaque `LOCAL_ENGINE_WORKER_FAILED`.
- Injected `LOCAL_ENGINE_RUNNER` unit-test seam keeps its one-argument signature
  and is not pre-blocked by subprocess-only pre-validation.

### 3.4 Truthful provenance and report identity

- `kernel_version` is `"python-reference-local@v1"` in PR 1 because the worker
  executes the frozen Python reference path (`compute_daily_reference`,
  `rotation_allocations.run_variant`, `reference_parity_runner._novol25_replay`).
  The worker never imports `polars_backtest_kernel` and never stamps
  `polars-backtest-kernel@v2` when the Polars kernel is not executing.
- `engine_version` is `"local-engine-worker@v1"`, consistent with default
  `SWING_WEB_LOCAL_BACKTEST_RUN_REVISION` and worker request `run_revision`
  (the worker passes request `run_revision` through into the envelope
  `engine_revision`, `profile_version` and `run_revision` binding).
- `starting_cash_inr` comes from the canonical `contract["series"]`
  (`int(round(float(series["starting_capital_inr"])))`), equals the requested
  capital, and `series` is required (`validate_backtest_engine_report` requires
  a complete daily series; a missing series fails closed before building an
  invalid report).
- `indicator_warmup_sessions` is `0` for the full canonical window in PR 1;
  PR 2 records real prior-context warm-up sessions for custom sub-windows.

### 3.5 Monthly drawdowns and unfilled signal efficiency

- `_monthly_drawdowns(days, curve)` receives ordered session dates and
  `curve = [NAV_0, *daily_navs]` (length `len(days) + 1`) derived in
  `_build_web_report` from canonical `series` (`starting_capital_inr`,
  `session_dates`, `nav_inr`). Algorithm:
  - Walk sessions chronologically starting with `running_peak_nav = NAV_0` and
    `running_peak_day = None`. Update the peak when `nav > running_peak_nav`
    (strict greater-than, first date reaching a peak value; fixture also
    passes with `>=` on the retained ties, strict first-peak convention
    matches the drawdown-episode convention).
  - Drawdown `dd = 100.0 * (nav / running_peak_nav - 1.0)` (non-positive).
  - Group by calendar month (`YYYY-MM`). For each month, `worst_dd` is the
    minimum daily drawdown in the month; the trough is the earliest session in
    the month achieving `worst_dd`.
  - Zero-drawdown month (`worst_dd == 0.0`): `peak_date = trough_date =
    recovery_date` = first session of the month in `days`.
  - Otherwise: `trough_date` is the trough session. `peak_date` is the governing
    running-peak session date; when the governing peak is initial capital
    (`NAV_0`, no session peak yet), `peak_date` is reported as the trough date,
    matching the retained `web/fixtures/evaluation/backtest-performance.json`
    contract. `recovery_date` is the first session strictly after the trough
    whose NAV is at least the NAV on the reported `peak_date` (when `peak_date`
    is a session peak this equals the governing peak NAV; in the initial-capital
    fallback case it equals the trough NAV), across month boundaries, or
    `None` when unrecovered.
  - `peak_to_trough_drawdown_pct` and `end_of_month_drawdown_pct` are rounded
    to 6 decimals (zero normalized to `0.0`); `partial` is `True` for the first
    and last month and `False` otherwise; `evaluated_sessions` is the month's
    session count.
- Exact fixture parity is asserted for every row of every report in
  `web/fixtures/evaluation/backtest-performance.json` (8 profiles × 24 months =
  192 rows, including the baseline/NO25 pair 48-row subset), plus synthetic
  edge cases: peak before month start, multi-month unrecovered
  (`recovery_date=None`), partial flags, initial-capital peak fallback,
  zero-drawdown month and curve/day length validation.
- `_unfilled_signal_rows` replaces repeated `replay.days.index(review)` O(N²)
  scans with one precomputed `{day: index}` lookup while preserving exact
  output rows, keys, ordering and fill-aggregation semantics.

### 3.6 Supervised subprocess contract

`job_executor._run_local_engine_subprocess(request, *, progress_callback=None,
poll_interval=0.1, heartbeat_interval=None)`:

- Pre-validates request parameters and required `data_root`; rejects invalid
  domain with specific `LOCAL_ENGINE_UNSUPPORTED_*` / `INVALID_PARAMETERS` /
  `DATA_ROOT_REQUIRED` errors before spawning.
- Spawns `subprocess.Popen` with fixed command
  `[sys.executable, "-m", "research_browser.local_engine_worker"]`,
  `cwd=str(WEB_ROOT)`, `shell=False`, `start_new_session=True`,
  `stdin=PIPE`, `stdout=PIPE`, `stderr=subprocess.DEVNULL`. No `preexec_fn`
  (thread-safe; avoids fork deadlock with the reader thread) and no
  `RLIMIT_AS` (address-space limits falsely kill pyarrow/polars virtual
  mappings). Existing `RLIMIT_CPU`/`RLIMIT_AS` helper is removed.
- Writes the request JSON to stdin and closes stdin, tolerating
  `BrokenPipeError`/early child exit without raising.
- Starts a daemon stdout reader thread draining chunks concurrently into a
  bounded buffer up to `SWING_WEB_LOCAL_BACKTEST_MAX_STDOUT_BYTES`; exceeding
  the bound sets an overflow flag while continuing to drain so the child never
  deadlocks on a full pipe.
- Parent monotonic poll loop checks in deterministic order each tick:
  1. stdout overflow → `LOCAL_ENGINE_OUTPUT_TOO_LARGE`;
  2. process exit (`poll()`);
  3. wall-clock elapsed > `SWING_WEB_LOCAL_BACKTEST_TIMEOUT_SECONDS` →
     `LOCAL_ENGINE_TIMEOUT`;
  4. `/proc/<pid>/status` `VmRSS` > `SWING_WEB_LOCAL_BACKTEST_MAX_RSS_KB` →
     `LOCAL_ENGINE_RSS_LIMIT` (helper skipped only where `/proc` status is
     unavailable on non-Linux);
  5. periodic heartbeat when elapsed since last heartbeat ≥ heartbeat interval
     (default `min(10.0, max(1.0, SWING_WEB_JOB_LEASE_SECONDS / 3.0))`,
     injectable for tests): invokes `progress_callback(50, "Running isolated
     local engine worker")`, which renews the job lease and raises
     `JobCancelled`/`JobLeaseLost`. Combined-failure precedence is therefore
     timeout/RSS/overflow before cancel/lease.
- On any failure, timeout, overflow, RSS breach, cancel/lease loss or exception,
  the process group is killed only when `proc.pid > 0` and `proc.pid !=
  os.getpgrp()` via `os.killpg(proc.pid, signal.SIGKILL)`, with `proc.kill()`
  fallback inside `try ... except OSError: pass` so cleanup never raises;
  reaped with `proc.wait(timeout=5)`, reader thread joined and pipes closed in
  `finally`; zero orphan processes remain.
- Non-zero exit parses stdout strictly with the existing strict JSON parser
  (object pairs duplicate rejection, finite numbers, bounded ints) for an exact
  two-key `local-engine-error@v1` envelope whose `code` is a known error code;
  maps to that exact `LocalEngineError(code)`; malformed/unknown output maps
  to `LOCAL_ENGINE_WORKER_FAILED`. Zero exit with empty stdout maps to
  `LOCAL_ENGINE_CORRUPT_OUTPUT`; oversized output maps to
  `LOCAL_ENGINE_OUTPUT_TOO_LARGE`.
- Scrubbed child environment contains exactly ten safe keys: `PATH`,
  `PYTHONPATH`, `PYTHONIOENCODING`, `PYTHONDONTWRITEBYTECODE`, `LC_ALL`,
  `LANG`, `TMPDIR` (default `/tmp`), `POLARS_MAX_THREADS="2"`,
  `OMP_NUM_THREADS="2"` and `SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT` set to the
  resolved absolute engine root — no `HOME`, no database/Redis/Django secret
  variables, no `AWS`/token variables. `_engine_root()` resolves configured
  `SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT` with `.resolve()` and defaults to
  `WEB_ROOT.parent.resolve()`. `PYTHONPATH` is the explicit order: resolved
  engine root, engine root `src`, engine root `research/rotation_challenger`,
  then `WEB_ROOT`; the worker `_repo_root()` resolves its configured engine
  root too so the child uses `/app/engine` directly instead of falling back to
  a path above the repository root.
- `run_local_engine_job` preserves the injected `runner`/`LOCAL_ENGINE_RUNNER`
  seam and passes `progress_callback` into the supervised subprocess path so
  lease/cancel heartbeats operate during real execution.
- `SWING_WEB_LOCAL_BACKTEST_MAX_RSS_KB` default is raised from `6_000_000` to
  `7_340_032` KiB (7 GiB) because the measured real-panel peak RSS is
  `5.91 GiB` (`6,194,572` KiB) which would exceed the old default; this keeps
  a bounded headroom on the 15 GiB host while preserving fail-closed RSS
  enforcement.

### 3.7 Docker and Compose packaging

- New root `.dockerignore` (mode 0644) creates a security-bounded build context
  excluding `.git`, `.gitignore`, `.github`, `**/.venv`, `.venv`, `**/.env`,
  `.env`, `**/__pycache__`, `*.py[cod]`, caches (`.pytest_cache`, `.ruff_cache`,
  `node_modules`), `web/frontend/dist`, `web/staticfiles`, coverage and logs.
  It never excludes `src/`, `research/rotation_challenger/`, `scripts/`,
  `web/frontend/` sources, `web/requirements.lock` or required artifacts.
- `web/Dockerfile` uses repository-root build context. Stage 1 (`node:24-alpine`)
  copies `web/frontend/package.json` and `web/frontend/package-lock.json`, runs
  `npm ci --no-audit --no-fund`, copies `web/frontend/`, runs `npm run build`.
  Stage 2 (`python:3.12-slim`) installs hash-locked `web/requirements.lock`
  (including `pyarrow`, `numpy`, `polars`), copies `web/manage.py`,
  `web/swing_web`, `web/research_browser`, `web/fixtures`,
  `web/docker/entrypoint.sh`, copies frontend build to `web/staticfiles`, and
  mirrors the engine source layout under `/app/engine`:
  - `/app/engine/src/swing_trading_ai_assistant` from `src/swing_trading_ai_assistant`;
  - `/app/engine/research/rotation_challenger/*.py` (all frozen Python modules);
  - `/app/engine/scripts/replay_shared.py` (imported by frozen `study.py` via
    `from scripts import replay_shared`);
  - explicitly enumerated non-Python repository artifacts required on the
    `corrected_context` path, copied to their exact relative paths:
    - `research/comparisons.jsonl`
    - `research/rotation_challenger/historical_membership_notices.csv`
    - `research/rotation_challenger/nifty500_legacy_timestamp_calendar_audit.json`
    - `research/rotation_challenger/universe_sources.json`
    - `research/rotation_challenger/historical_quote_announced_exit.json`
    - `research/rotation_challenger/historical_quote_recovery.json`
    - `research/rotation_challenger/membership_quote_coverage.csv`
    - `research/rotation_challenger/membership_sensitivity.json`
    - `research/rotation_challenger/nifty500_buffered_cost_audit.json`
    - `research/rotation_challenger/nifty500_retained_roster_bar_recovery.json`
    - `research/rotation_challenger/nifty500_membership_successor_replay.json`
    - `research/rotation_challenger/delivery_abbreviated_actions_v1.json`
    - `research/rotation_challenger/delivery_april_replay_v1.json`
  - Never copies the whole large `research/` directory, gitignored private
    `official_nifty500_tri.json`/`official_nifty500_price.json` (absence yields
    explicit `BENCHMARK_UNAVAILABLE`), or any private owner data.
  - `test_local_engine_packaging.py` asserts exact equality of the Dockerfile
    explicit research COPY sources with this allowlist and exact
    `/app/engine/<source>` destination mapping; derives required context-read
    artifacts from live module constants (`study.HERE`/parent
    `comparisons.jsonl`, `delivery_notice_supplement.COVER` and its
    `universe_sources.json`, `selective_corrected_comparison.PARITY`,
    `delivery_split_controls.AUDIT`) plus an AST literal scan of
    `portfolio_research.run_historical_quote_recovery` read expressions
    (`read_text`/`read_bytes`/`open`, including both branches of the line-22490
    ternary and resolved `prefix` f-string reads; write-only expressions
    excluded), asserts `historical_quote_recovery.json` is in that required set,
    every required path is a non-empty repository file in the allowlist and
    Dockerfile COPY map, and the private TRI files are absent from both.
- Dockerfile sets `ENV SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT=/app/engine`,
  preserves `TMPDIR=/tmp`, creates `/cache/local-engine` owned `swing:swing`
  mode `0700` (forward-ready private cache directory for PR 2), keeps
  non-root `USER swing`, `entrypoint.sh` semantics unchanged (`exec "$@"` for
  worker command), and preserves `HEALTHCHECK`.
- `web/docker-compose.yml` uses repository-root context
  (`context: ..`, `dockerfile: web/Dockerfile`) for both `web` and `worker`.
  Only `worker` receives:
  - env `SWING_WEB_LOCAL_BACKTEST_ENABLED: ${SWING_WEB_LOCAL_BACKTEST_ENABLED:-0}`
    (still `0` by default), `SWING_WEB_LOCAL_BACKTEST_DATA_ROOT: /data/local-engine`,
    `SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT: /app/engine`,
    `SWING_WEB_LOCAL_BACKTEST_CACHE_DIR: /cache/local-engine` (reserved for
    PR 2; not read in PR 1);
  - read-only bind
    `${SWING_WEB_LOCAL_BACKTEST_HOST_DATA_DIR:-./fixtures/research}:/data/local-engine:ro`;
  - named volume `local_engine_context_cache:/cache/local-engine` with
    `local_engine_context_cache:` added to top-level `volumes`.
  `web` receives none of these mounts/env additions. Existing `read_only: true`,
  `cap_drop: ALL`, `no-new-privileges:true` and `/tmp` tmpfs (worker
  `size=512m`) are preserved.
- Worker process-local data-root isolation: before context build, worker sets
  `os.environ["HOME"] = str(data_root.resolve().parent)`, imports
  `delivery_notice_supplement` and sets `delivery_notice_supplement.ROOT =
  data_root.resolve()`, and sets `selective_corrected_comparison.DATA_ROOT =
  data_root.resolve()` (plain module attribute assignments; no frozen files
  edited, no parent process mutation, no `unittest.mock`). This makes frozen
  path lookups against `Path.home() / "SwingTradingAIAssistantData"`, notice
  supplement coverage and corrected comparison data root resolve to the
  configured `data_root` even when the mount leaf is `/data/local-engine`. The
  `HOME` assignment is documented as paired with these explicit module
  rebindings because the context path performs zero `Path.home()` reads.
- `web/.env.example`, `web/README.md` and the Backtests UI are updated to state
  the accurate supported domain, worker packaging and remaining PR 2 scope;
  `LOCAL_ENGINE_NOT_WIRED` stale UI copy is removed. The operations metadata
  form options expose `local_engine` bounds/presets/profiles.

### 3.8 Slice 1 tests and verification

Hosted CI gates (deterministic, no private data):

- Root `ruff format --check .`, `ruff check .`, strict `pyright`, `vulture src
  --min-confidence 80`, full non-private root pytest suite (including Polars
  kernel tests now executing with Polars installed and frozen parity runner
  tests, rotation allocations tests and artifacts tests).
- Web backend pytest full suite against disposable PostgreSQL: worker
  validation/error-envelope tests, fixture-parity monthly drawdowns over every
  fixture row plus synthetic edge cases, unfilled signal row equivalence,
  supervised subprocess tests (timeout, RSS, overflow, stderr flood, broken
  pipe, cancel/lease heartbeat, kill-group/no-orphan, error JSON mapping,
  scrubbed env keys, pre-validation), jobs local-domain validation and UI form
  options, Docker artifact allowlist / `.dockerignore` consistency tests.
- Web frontend `npm ci --no-audit --no-fund`, `npm run lint`, `npm run
  typecheck`, `npm test`, `npm run build`, including local-mode UI validation,
  disabled unsupported profiles, banners and unchanged fixture behavior.
- `uv lock --check` for root and `--project web`, web export matches committed
  `web/requirements.lock` using `uv==0.9.24`.

Local/offline verification before merge:

- `docker compose --project-directory web -f web/docker-compose.yml config
  --quiet` with synthetic temporary env only (never touching owner's running
  stack).
- Local Docker image build from repository root and in-container smoke checks:
  1. `import django, pyarrow, numpy, polars` succeeds;
  2. non-root UID, read-only rootfs, engine imports resolve from
     `SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT=/app/engine`, and all explicitly
     copied research artifacts exist non-empty;
  3. real worker CLI with invalid window request over stdin emits strict
     2-key `local-engine-error@v1` JSON on stdout, exit code `2`, no traceback
     and no private path on stderr;
  4. in-container context artifact smoke against a read-only synthetic
     `data_root` mount: `historical_quote_recovery.json` exists with sha256
     byte-identical to the repository file and parses as JSON, and a context-path
     file-open spy over a synthetic read-only `data_root` records zero missing
     repository-file reads outside the mounted `data_root`;
  5. cleanup of the verification image only (never owner stack images).
- Full-diff privacy scan: zero home-directory path literals, zero credential
  URL literals, zero PAN-shaped tokens, zero closing keywords, zero secrets in
  new lines.

## 4. Slice 2 (PR 2 of 2) — frozen contract

PR 2 is implemented immediately after PR 1 merges/releases. No scope ambiguity:
PR 2 adds new modules only under `research/rotation_challenger/` (not in
`EXPECTED_SOURCE_FILES`), keeps zero edits to frozen files, uses zero
`unittest.mock` and zero `pickle`/`marshal` deserialization, and passes the
same privacy/CI guardrails.

### 4.1 Bit-exact vectorized NOVOL25 rankings

New additive vectorized ranking implementation using NumPy must reproduce
`reference_parity_runner._novol25_rankings(context)` exactly (dict equality):

- NumPy unrolled left-to-right sums for 100-bar SMA and 20-bar ranges so IEEE-754
  float results are bit-identical to Python `sum`.
- `statistics.median`-equivalent sort-middle average `(s[9] + s[10]) / 2`.
- Exact 100-bar validity cumulative-window mask, exact 40-session uncertain
  window cumulative mask, exact `bars[-1].session == day` and
  `bars[-40].session == days[idx - 39]` alignment checks.
- Exact `h > lo` CLV last-5 left-to-right sum over present bars with empty-CLV
  exclusion.
- Exact `idx >= 100` / `end_pos >= 100` / `med_range20 > 0` gates.
- Exact `risk_pct` mid-percentile denominator over ALL valid `base_list` `feats`
  (not only top-20), exact `top20` rerank formula
  `(1 - gw) * (1 - pos / (m - 1)) + gw * q_pct.get(sym, ...)` sorted by
  `(-score, top20_idx)` with `rest` appended unchanged; `m == 1` returns
  `top20 + rest`; exact Python `_mid_percentiles` tie semantics.
- Proven by `rankings_fast == runner._novol25_rankings(context)` exact equality
  on adversarial synthetic panels (ties, missing bars, 40-day uncertain
  boundaries, `idx`/`end_pos < 100`, `h == lo`, `med_range20 <= 0`, `m == 1`,
  duplicate candidates) AND on the owner-local real 2,961-session panel.

### 4.2 Prepared-context Parquet/Arrow warm cache

- Cache the prepared `RotationContext` fields required by replay/report builders
  plus all four `allocation.compute_daily_reference(context, cost_bps)` outputs.
  On a cold cache-miss build call existing
  `allocation.compute_daily_reference(context, cost_bps)` once per needed
  `cost_bps` and unpack its exact 4-tuple `(metrics, flags, diagnostics,
  ref_curve)` (rotation_allocations line 745); store and cache
  `daily_reference_metrics[cost_bps] = metrics`, `trigger_flags[cost_bps] =
  flags`, `trigger_diagnostics[cost_bps] = diagnostics` and
  `daily_reference_curves[cost_bps] = list(ref_curve)`. Precompute vectorized
  `novol25_rankings` once per context on cold build, assert exact equality with
  `reference_parity_runner._novol25_rankings(context)`, and cache the vectorized
  rankings for warm runs so reconstructed warm contexts populate all four
  reference dictionaries and `novol25_rankings` identically to cold builds.
- Parquet tables via `pyarrow.parquet`: columnar bars/symbol arrays and strict
  typed record tables for mappings using explicit type-tagged canonical JSON /
  typed columns supporting `None`, `bool`, `int`, finite `float`, `str`,
  `date`, `list`, `tuple`, `dict` with `str`/`int`/`date` keys, `DailyBar`,
  `SymbolSeries` with dataclass reconstruction and `date_to_idx` rebuilt and
  verified from bars (shortest-roundtrip float JSON repr exact); unknown types
  fail closed. No `pickle`, `marshal` or untyped eval.
- Content-addressed directory key = SHA-256 of canonical `(cache_schema_version,
  code_fingerprint_digest, context_sha256, data_sha256)`.
  `code_fingerprint_digest` includes `local_engine_worker.py` and every new
  mirror/vectorized/cache module file hash in addition to the relevant frozen
  engine files (`EXPECTED_SOURCE_FILES` / engine modules). Manifest JSON records
  SHA-256 of every file and canonical digests.
- Cache location and request contract:
  `SWING_WEB_LOCAL_BACKTEST_CACHE_DIR` is added in PR 2
  `web/swing_web/settings.py` using the same optional env pattern as
  `SWING_WEB_LOCAL_BACKTEST_DATA_ROOT` (`os.environ.get(...).strip() or None`).
  Worker request `parameters` stays the exact five keys (`profiles`,
  `from_date`, `to_date`, `starting_cash_inr`, `cost_bps`) so existing parent
  `validate_engine_job_parameters` passes; `cache_dir` is an optional TOP-LEVEL
  request key added to the worker top-level allowed set `{"schema", "job_id",
  "run_revision", "parameters", "data_root", "cache_dir"}`. When present
  `cache_dir` must be a `str`, non-blank after `.strip()`, `<= 1024` characters,
  NUL-free, and absolute (`Path(value).is_absolute()`); violations fail with
  `LOCAL_ENGINE_INVALID_PARAMETERS` (exit 2). Parent
  `job_executor.run_local_engine_job` populates top-level `cache_dir` ONLY from
  server setting `settings.SWING_WEB_LOCAL_BACKTEST_CACHE_DIR` (validated
  non-empty `str`), NEVER from user `parameters`. Absent `cache_dir` runs
  without persistent cache while still using in-process vectorized rankings.
- Atomic directory publish: never `os.replace` over an existing non-empty
  directory. Build in a unique private sibling temp directory (`0700`, files
  `0600`, fsync, best-effort cleanup in `finally`) under `cache_dir` and publish
  with atomic `os.rename(tmp_sibling_dir, target_dir)` ONLY when `target_dir`
  does not exist. On `FileExistsError` (or pre-existing `target_dir`) remove
  ONLY the worker's own temp sibling directory and verify the existing target
  manifest + every file SHA-256: a valid target is used as a cache hit; an
  invalid target is NEVER recursively deleted (another writer may own it) — the
  worker serves the freshly computed cold in-memory result without failing the
  job and leaves the corrupt target for operator cleanup (single-file atomic
  replacement allowed). Cache write failures are best-effort non-fatal.
- Cache reads verify non-symlink regular files, private `0600`/`0700` modes (or
  within private `0700` tree), manifest schema and every file SHA-256 BEFORE
  reading. Missing/corrupt/mismatch is a cache miss (cold rebuild), never
  fail-open with unverified data. `context_cache_hit: bool` is recorded only in
  report `provenance` (validated `_validate_provenance` permits extra keys when
  `metric_contract_version` is set), NEVER in `benchmark` telemetry stages
  (strict fixed key set).
- Reconstructed context round-trips byte-identical field canonical digests and
  identical `backtest-performance@v1` reports/hashes.

### 4.3 Parameterized local account replay mirror

- Parameterized mirror for `BASELINE_R4` and `NOVOL25_RETAIN` supporting custom
  `starting_cash_inr` (strict int `50_000..100_000_000`, presets `1_000_000`
  and `2_500_000`) and custom inclusive `from_date`/`to_date` bounded by loaded
  context sessions (`from_date >= context.days[0]`, `to_date <=
  context.days[-1]`, `from_date < to_date`), evaluated sessions
  `days = [d for d in context.days if from_date <= d <= to_date]`, minimum
  `MIN_WINDOW_SESSIONS = 20` evaluated sessions else
  `LOCAL_ENGINE_WINDOW_TOO_SHORT` (never silently shorten).
- Provenance records `requested_window = [from_date, to_date]`,
  `effective_window = [first_eval_day, last_eval_day]`,
  `indicator_warmup_sessions` = number of context sessions before the first
  evaluated session (real warm-up disclosure), partial-period flags
  engine-owned via existing `period_returns`.
- Validation code: `LOCAL_ENGINE_WINDOW_TOO_SHORT` must be in worker
  `VALIDATION_ERROR_CODES` (exit 2) and in parent `_LOCAL_ENGINE_ERROR_MESSAGES`
  with the fixed message `"Local engine window has too few evaluated sessions;
  choose a wider date range."` (parent entry already present from PR 1
  correction), so non-zero worker error envelopes map to that exact
  `LocalEngineError.code` and message.
- Mirror the exact `run_variant` and `_run_novol25_replay` loops:
  - Both mirrors call `_selected_context_data(context, days)` to source
    `panel_run`, `features`, selected `orders` (re-indexed by
    `context.orders_for(days)` for sub-windows), filtered `actions`, `locks`,
    `blocked`, `announced`, `transfers`, `bonus`; `schedule =
    research.daily_rank_first_schedule(days)`; `base_review =
    pooled.make_selective_review(context.regimes, rankings, context.indices,
    context.sectors, flags, announced=context.announced if context.panel_kind ==
    "corrected" else None)`; `DeliveryExecution(..., extra_bps=EXTRA_BY_COST[cost_bps])`,
    `AuditedBudget(context.prior_reference)`, `VerifiedMarks(context.marks or {},
    context.verified or {})`; `flags` is the full-context
    `context.trigger_flags[cost_bps]` mapping (never recomputed on sub-windows)
    so mirror and frozen reference consult identical per-day flags.
    `matrix_account` uses identical args except `capital=starting_cash_inr` in
    place of `allocation.CAPITAL` and selected `orders` for sub-windows.
  - BASELINE mirror copies the exact `run_variant` loop including
    `extra_kwargs["delivery_capacity_v2"] = True if days == context.days else
    bool(transfers)` (rotation_allocations `run_variant` lines 635–637, quoted
    verbatim). For sub-windows ending at `context.days[-1]`, the frozen
    reference is `allocation.run_variant(context, 4, cost_bps=cost_bps,
    flags=flags, start=from_date)`.
  - NOVOL mirror copies the exact `_run_novol25_replay` loop with
    `exit_retention.build_review_transform(..., "RETAIN_TOP20_REPLACEMENT")`
    and `delivery_capacity_v2=True` ALWAYS, matching frozen
    `_run_novol25_replay` (reference_parity_runner line 585) even on
    sub-windows, and passes selected `orders` from `_selected_context_data`
    (not full `context.orders`). `rankings` is the full-context
    `_novol25_rankings(context)` dictionary keyed by full day position
    `0..len(context.days)-1`; for sub-windows both
    `context.indices[day]` (`selective_pooled` line 225) and
    `exit_retention.day_index(context)[day]` (`phase3_exit_retention` lines 183
    and `reference_parity_runner` line 507) equal the full day position, so the
    mirror closures resolve the same per-day ranking list on the original
    context.
  - NOVOL projected frozen reference without editing frozen files: frozen
    `_run_novol25_replay` hardcodes `days = list(context.days)`,
    `_selected_context_data(context, days)` and `context.orders`, and indexes
    `rankings` by `context.indices[day]` / `day_index(context)[day]` (integer
    day positions into `context.days`). For sub-window
    `sub_days = [d for d in context.days if from_date <= d <= to_date]` with
    `full_index = exit_retention.day_index(context)` construct
    `projected = dataclasses.replace(context, days=sub_days,
    panel=(*context.panel[:-1], sub_days),
    orders=context.orders_for(sub_days),
    indices={d: i for i, d in enumerate(sub_days)},
    rankings={i: full_rankings[full_index[d]] for i, d in enumerate(sub_days)})`
    preserving `corrected_ctx`, `prior_reference`, `regimes`, `sectors`,
    `security_ids`, `features`, mappings and `cross`; call frozen
    `_run_novol25_replay(projected, projected.rankings,
    flags=context.trigger_flags[cost_bps], cost_bps=cost_bps)`. Both
    `indexes[day]` and `day_index(projected)[day]` then map to the same
    sub-window position and ranking list used by the mirror; projected
    reference still uses frozen `allocation.CAPITAL = 1_000_000`.
- Canonical full window + `capital == 1_000_000` may call existing
  `allocation.run_variant` / `runner._run_novol25_replay` directly or assert
  byte-identical curve/fills.
- Mandatory cross-check: on the owner-local real panel, parameterized mirror at
  `capital == 1_000_000` on the full window AND sub-windows
  `from_date="2018-01-01"..to_date="2026-12-14"` and
  `from_date="2020-01-01"..to_date="2026-12-14"` at both 25 and 50 bps must
  produce exact `nav_sha256`/`fills_sha256` equality with
  `allocation.run_variant(..., start=from_date)` for BASELINE and with the
  projected frozen `_run_novol25_replay` for NOVOL. At the four canonical
  combinations (2 profiles × 25/50 bps, `1_000_000`,
  `2015-01-01..2026-12-14`) the custom-capital `1_000_000` mirror reproduces
  all 8 frozen `DEFAULT_EXPECTED_CONTROLS` hashes
  (`cc12a6a1…`/`95ca2c92…`, `5e81465e…`/`24f7174c…`,
  `1f23f685…`/`9e63e2e7…`, `843d8751…`/`1475a5a7…`).

### 4.4 Report fields, domain expansion and UI

- `starting_cash_inr = int(round(series["starting_capital_inr"]))` equals
  requested custom capital; `actual_sessions = len(replay.days)`; provenance
  windows/warm-up as above; `kernel_version` set to the actual vectorized
  kernel version constant (for example `local-engine-vectorized@v1`) only when
  the vectorized rankings path executes, and `engine_version` bumped
  consistently with worker default (for example `local-engine-worker@v2`) so
  binding never mismatches.
- Update domain pre-validation in `job_executor`, `jobs.py`, worker
  `_validate_request` and `Backtests.tsx` to full slice 2 domain:
  `from_date`/`to_date` within `[2015-01-01, 2026-12-14]` with
  `from_date < to_date`, `starting_cash_inr` `50_000..100_000_000`, `cost_bps
  in (25, 50)`, same local profiles. `jobs.py` still validates API `0..500`
  bounds first then local-supported cost rule. Clenow profiles and V5 stay
  unsupported in local mode.
- Benchmark and receipt truthfulness: benchmark availability depends on locally
  retained gitignored `research/rotation_challenger/official_nifty500_tri.json`
  (never copied into the image); record `AVAILABLE` or explicit `UNAVAILABLE`
  with truthful reason and never fabricate benchmark numbers. Cold and warm runs
  on the same data/environment must produce identical `backtest-performance@v1`
  `benchmark_relative` blocks. Performance receipts record the actual measured
  interpreter version of the environment producing each receipt (for example
  host Python 3.11 vs container Python 3.12), never a hardcoded interpreter
  version for another environment.

### 4.5 Slice 2 verification, receipts and adversarial matrix

Hosted CI (deterministic synthetic):

- Vectorized rankings exact equality tests vs Python reference on synthetic
  adversarial panels.
- Parquet cache round-trip digest/report equality and tamper/symlink/wrong-mode
  /corrupt-manifest rejection tests.
- Parameterized replay exact hash parity tests vs `run_variant`/mirror on
  synthetic panels (full window and `start=` sub-windows, multiple capitals).
- Existing web supervision/envelope tests updated for slice 2 domain.

Owner-local real-panel receipts (sequentially only when load average < 1.5 and
enough free RAM; never parallel with heavy jobs; sanitize paths to
`<LOCAL_PRIVATE_ROOT>`, commit only approved aggregate metrics/hashes/timings):

- (a) Cold build + warm-cache runs proving 4/4 exact 64-hex NAV/fills parity
  vs `DEFAULT_EXPECTED_CONTROLS` for `BASELINE_R4` and `NOVOL25_RETAIN` at 25
  and 50 bps, identical canonical `backtest-performance@v1`
  metrics/series/monthly_drawdowns across cold/warm/repeated runs.
- (b) Measured cold/warm stage timings and p50/p95 (3–5 warm repetitions per
  config on documented hardware: CPU model/cores, 15 GiB RAM, measured actual
  interpreter version per environment, cache location/filesystem) for
  single-profile `NOVOL25_RETAIN` and
  `BASELINE_R4` (target warm `<= 60 s`, stretch `<= 15 s`) and bounded
  multi-profile `[BASELINE_R4, NOVOL25_RETAIN]` (target `<= 120 s`); report
  measured peak RSS and memory footprint (no fixed numeric RSS target).
- (c) Read-only `--network=none` Docker container run of `local_engine_worker`
  from the final PR 2 image (`--read-only --cap-drop=ALL --security-opt
  no-new-privileges`, private data mounted `:ro` only in the isolated worker
  test container, private cache mount `0700`, scrubbed env) verifying strict
  JSON stdout, valid envelope, exact hashes and timeout/RSS/cancel protections
  in-container; never touches owner's running compose stack.
- Closeout: if targets met and parity/reviews/CI pass, #637 closes after PR 2
  release verification with `SWING_WEB_LOCAL_BACKTEST_ENABLED` still default
  `False` and `SANDBOXED_FIXTURE` still default. If target not met, keep #637
  open or report the measured gap honestly; never fake-close.

Adversarial matrix:

- Positive canonical/custom runs; malformed non-JSON/duplicate-key/NaN/oversized
  stdin; bad types (`bool` as int capital/cost, float capital, `datetime`
  strings); out-of-range capital/window/cost; too-short window; profile
  duplicates/aliases/V5/unwired profiles; symlink/non-regular data/cache files;
  cache tamper/hash mismatch/truncated Parquet; stdout noise/stdout flood
  >limit/stderr flood (no deadlock); subprocess timeout/cancel/lease-lost/RSS
  limit mid-run (child ignores SIGTERM → SIGKILL group works); combined
  failures (deterministic precedence: overflow → exit → timeout → RSS →
  heartbeat cancel/lease); non-zero exit with malformed vs valid error JSON;
  repeated runs determinism; cold vs warm byte-identical metrics/NAV hashes;
  `ledger.json` sentinel untouched (no ledger access anywhere); non-equity
  `EXTERNAL` rule unchanged.
