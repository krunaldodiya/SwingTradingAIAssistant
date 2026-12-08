# PRD: Unified Multi-Year Daily OHLCV Downloader and Hybrid 1D/1M Walk-Forward Realism

Status: **Proposed (Pending Owner Approval / Subagent Handoff)**  
Date: 2026-12-08  
Base Revision: `df00049` (`main`, post-PR #480)  
Owner: Repository Owner (`krunaldodiya`)  
Scope: Decoupled daily historical OHLCV acquisition (`DailyCandleProvider` for Upstox V3 `days/1` + corporate-action adjustment and BharatStock multi-year backfill), Parquet + DuckDB persistence, multi-provider `walkforward_eval.py` support, INR (`₹`) / `%` reporting, overnight gap realism, and optional `1m` intrabar tie-breaking. Preserves existing `1m` Nifty 50 ingestion and keeps `portfolio/` strictly decoupled and portfolio-only. No autonomous order placement, live trading, or financial advice.  
Governing Policy: [`docs/mandatory-agent-instructions.md`](../mandatory-agent-instructions.md) and [`docs/architecture-freeze-v1.md`](../architecture-freeze-v1.md).  
Builds On: [`docs/prd/2026-12-08-discovery-quality-regime-gating-and-portfolio-eval-prd.md`](2026-12-08-discovery-quality-regime-gating-and-portfolio-eval-prd.md) and [`docs/workflows/multi-year-adjusted-ohlcv-backfill.md`](../workflows/multi-year-adjusted-ohlcv-backfill.md).

---

## 1. Problem Statement

An audit of `main` (`df00049`) and [`~/SwingTradingAIAssistantData`](file:///home/krunaldodiya/SwingTradingAIAssistantData) identified five architectural and data-coverage gaps blocking full-year **2025** and **multi-year (5–10 year)** swing-trading backtests:

1. **No Retained Pre-October 2025 Daily Bars in the Evaluator Store:**
   - `adjusted_daily/provider=bharatstock` currently spans `2025-10-01` through `2026-12-07` (`497` symbols, `45` Parquet files, `6.1 MB`).
   - Because [`walkforward_eval.py`](../../src/swing_trading_ai_assistant/historical_evaluation/walkforward_eval.py) requires at least `65` sessions (`len(bars) >= 65` for `sma50` and `ret60` warm-up), Q4 2025 is consumed as warm-up and calendar year 2025 produces `0` evaluable trades.
2. **Existing Backfill & Daily Capture Scripts Cannot Backfill Historical Years:**
   - [`capture_provider_data.sh`](../../scripts/capture_provider_data.sh), [`capture_adjusted_cohorts.py`](../../scripts/capture_adjusted_cohorts.py), and [`capture_bharatstock_current.py`](../../scripts/capture_bharatstock_current.py) only check each symbol's *newest* retained session and fetch forward (`retained[key] < stamp`).
   - [`backfill_bharatstock_gap.py`](../../scripts/backfill_bharatstock_gap.py) writes only to JSON session cache (`bharatstock-session-cache-v1`), not Parquet, and fails on any range before `2026-08-01` because `_sessions()` requires `calendar-schedules/sha256` coverage.
   - [`equity-data-download`](../../src/equity_data_downloader/cli.py) (`download_daily_ohlcv`) already fetches arbitrary `--start`/`--end` daily ranges into `adjusted_daily/provider=bharatstock` Parquet without needing exchange calendars, **but** lacks a resumable, rate-limited cohort backfill runner for 200+ symbols across multiple years.
3. **Upstox `days/1` Adapter Exists Unused While `1m` Must Be Preserved:**
   - [`UpstoxV3HistoricalClient`](../../src/swing_trading_ai_assistant/market_data/historical.py) already implements `unit="days", interval=1` on `/v3/historical-candle/{instrument_key}/days/1/{to_date}/{from_date}`, and [`corporate_actions.py`](../../src/swing_trading_ai_assistant/market_data/corporate_actions.py) fetches `/v2/fundamentals/{isin}/corporate-actions`.
   - However, `market-data download` ([`cli.py`](../../src/swing_trading_ai_assistant/market_data/cli.py)) and `upstox_canonical.py` hardcode `minutes/1` (`1m`) for Nifty 50 only. Reconstructing 10 years of daily data across 200 stocks from `1m` bars (~187M bars) is unnecessarily slow and storage-heavy, yet **the existing `1m` Nifty 50 audit pipeline must remain completely intact**.
4. **Portfolio Broker Layer Must Stay Decoupled from Market Data:**
   - [`portfolio/brokers.py`](../../src/swing_trading_ai_assistant/portfolio/brokers.py) (`BrokerConnector`, `BrokerAdapter`, currently `ANGEL_ONE` only) is tied to private user portfolio identity (`accounts.json`, holdings, positions, orders, trades, GTT) so future user brokers (e.g., Zerodha, Fyers) can plug in cleanly.
   - Market-data ingestion must **not** be coupled into `portfolio/brokers.py`; instead, daily market-data providers belong in a sibling `DailyCandleProvider` boundary under `market_data/`.
5. **Daily Backtest Execution Realism Gaps (`walkforward_eval.py`):**
   - In `_resolve_exit`, overnight gap-down / gap-up opening checks (`if cur.open <= stop: return k, cur.open, "GAP_STOP"`) currently run **only on `k == entry_idx`**. On subsequent holding days (`k > entry_idx`), if price gaps below `stop` (for example, stop at `₹215` and next day opens at `₹210`), `_resolve_exit` fills at `stop` (`₹215`) instead of `cur.open` (`₹210`), understating gap risk.
   - When both stop and target lie inside the same daily High–Low range, `walkforward_eval.py` applies conservative `stop_before_target` without optionally consulting retained `1m` Upstox partitions when available.

---

## 2. Product Goals & Non-Goals

### 2.1 Goals
1. **Decoupled `DailyCandleProvider` Boundary (`market_data/`):**
   - Define a clean, provider-neutral protocol for multi-year daily OHLCV retrieval keyed by canonical `(isin, exchange, symbol)` (`Issue #130`), completely independent of [`portfolio/brokers.py`](../../src/swing_trading_ai_assistant/portfolio/brokers.py).
2. **Upstox V3 Daily (`days/1`) + Corporate-Action Adjusted Parquet/DuckDB Pipeline:**
   - Add native multi-year (up to 10 years) Upstox daily OHLCV downloading using retained `NSE_EQ|<ISIN>` mappings from `instrument_snapshots`, adjusted for splits and bonuses via [`corporate_actions.py`](../../src/swing_trading_ai_assistant/market_data/corporate_actions.py), stored in Parquet (`adjusted_daily/provider=upstox/`) and indexed in `catalog.duckdb` (zero SQLite).
3. **Preserve `1m` Nifty 50 Pipeline & Unblock Multi-Year BharatStock Backfill:**
   - Keep `market-data download` (`1m` Nifty 50) and all `#184` BharatStock capture paths unchanged.
   - Add a bounded, checkpointed, resumable multi-year backfill runner supporting **both** BharatStock (via `equity_data_downloader` without pre-Aug-2026 `calendar-schedules` dependency) and Upstox `days/1`.
4. **Provider-Selectable, Realistic Hybrid `walkforward_eval.py`:**
   - Allow `--provider bharatstock|upstox`, `--start-date` / `--end-date`, and `--capital-inr` (reporting `₹` and `%` metrics alongside `R`).
   - Fix `_resolve_exit` overnight gap fills across **all** holding days (`k >= entry_idx`).
   - Add optional `--intraday-tiebreak-1m` resolution that queries retained `1m` Parquet/DuckDB partitions **only on ambiguous daily bars**, falling back cleanly to `stop_before_target` when `1m` data is absent.
   - Enforce honest membership-basis telemetry (`CURRENT_SNAPSHOT_SURVIVORSHIP_BIASED` vs `POINT_IN_TIME_SNAPSHOTS`).

### 2.2 Non-Goals
- Do **not** couple market-data downloads into `portfolio/brokers.py` or modify Angel One's read-only endpoints (`portfolio/angel_one.py`).
- Do **not** remove, replace, or alter `1m` Nifty 50 `market-data download` or `market-data query`.
- Do **not** add Angel One `getCandleData` unless explicitly requested later (Upstox + BharatStock are the active data providers covered by this PRD).
- Do **not** add LMDB or SQLite; retain Parquet + DuckDB + atomic JSON checkpoints.
- Do **not** fabricate missing OHLCV bars, missing corporate actions, or synthetic historical Nifty 200 constituent lists.
- Do **not** alter frozen trading signal logic (`swing_analysis.py`, `signal_decisions_scan_v3.py`).

---

## 3. Functional & Architectural Requirements

### Slice 1 — Decoupled `DailyCandleProvider` Contract & Storage Schema

1. **Provider Boundary (`src/swing_trading_ai_assistant/market_data/daily_candle_provider.py`):**
   - Define:
     - `DailyProviderBar`: `(isin, exchange, symbol, session, open, high, low, close, volume, source_open, source_high, source_low, source_close, adjusted_close, adjustment_factor)` using `Decimal` or canonical string representation at the provider boundary before float64 analytical projection (matching `equity_data_downloader/core.py`).
     - `DailyCandleProvider(Protocol)`: `provider_id: str`, `supports_native_adjustment: bool`, `fetch_daily_bars(instrument: CanonicalEquityInstrument, start: date, end: date) -> tuple[DailyProviderBar, ...]`.
     - Registry / factory resolving `"bharatstock"` and `"upstox"`.
   - **Strict Decoupling Check:** `portfolio/` must never import `daily_candle_provider.py`, and `daily_candle_provider.py` must never import `portfolio/`.

2. **Storage & DuckDB Catalog (`adjusted_daily/provider=<name>/` + `catalog.duckdb`):**
   - Store verified daily datasets under `<storage_root>/adjusted_daily/provider=<provider_id>/req=<sha256>/data.parquet` following the column schema in [`equity_data_downloader/core.py`](../../src/equity_data_downloader/core.py) (`isin`, `exchange`, `symbol`, `session`, `open`, `high`, `low`, `close`, `volume`, `source_open`, `source_high`, `source_low`, `source_close`, `source_adjusted_close`, `source_adjustment_factor`).
   - Add a read-only / ingestion ledger table or helper in [`catalog.duckdb`](../../src/swing_trading_ai_assistant/market_data/catalog.py) (migration-safe, preserving existing tables and zero-breaking existing readers) recording `provider`, `isin`, `symbol`, `from_session`, `to_session`, `row_count`, `adjustment_basis` (`"PROVIDER_REPORTED"` vs `"UPSTOX_RAW_SPLIT_BONUS_ADJUSTED"`), `corporate_action_sha256`, and `parquet_relative_path`.

---

### Slice 2 — Upstox V3 Daily (`days/1`) + Split/Bonus Adjustment & Multi-Year Backfill CLI

1. **Upstox V3 Daily Adapter (`market_data/upstox_daily.py`):**
   - Reuse [`UpstoxV3HistoricalClient`](../../src/swing_trading_ai_assistant/market_data/historical.py) with `unit="days", interval=1`.
   - Resolve `instrument_key` (`NSE_EQ|<ISIN>`) deterministically from retained [`instrument_snapshot.py`](../../src/swing_trading_ai_assistant/market_data/instrument_snapshot.py) records (or explicit `NSE_EQ|<ISIN>` validation if snapshot refresh is staged first), never assuming ticker symbol alone is durable identity.
   - Chunk multi-year requests (e.g., 1-year or bounded session windows up to the requested `--start`..`--end`, max 10–15 years) cleanly with `AccountRateLimiter` / backoff retry handling on HTTP 429 / 5xx.
   - Validate monotonicity, strictly positive OHLC, `low <= min(open, close) <= max(open, close) <= high`, `volume >= 0`, and IST session-date alignment.

2. **Corporate-Action Adjustment Pipeline (`corporate_actions.py` integration):**
   - Raw Upstox `days/1` candles are **unadjusted** for splits and bonus issues; multi-year technical indicators (`sma50`, `ret60`, `prior_60d_high`) require split/bonus continuity.
   - Fetch/read retained split and bonus events per ISIN via [`corporate_actions.py`](../../src/swing_trading_ai_assistant/market_data/corporate_actions.py) (`/v2/fundamentals/{isin}/corporate-actions`).
   - Compute deterministic cumulative backward price/volume adjustment factors for **splits and bonuses** strictly *after* each historical session relative to the latest `to_date` (dividing historical OHLC by cumulative split/bonus ratio and multiplying volume accordingly, while preserving raw `source_open..source_close` columns untouched).
   - **Dividend policy:** Do **not** fabricate dividend adjustments in Phase 1 unless explicitly configured; record `adjustment_basis = "SPLIT_AND_BONUS_ADJUSTED"` in Parquet metadata and DuckDB.
   - **Fail-closed splice check:** If an adjacent session close jumps `> 50%` and no corresponding split/bonus exists in `corporate_actions` (nor provider `ADJUSTMENT_EXPLAINED`), mark the instrument segment as `UNVERIFIED_SPLICE` rather than silently corrupting backtests.

3. **Bounded Multi-Year Backfill CLI / Script (`scripts/backfill_daily_ohlcv.py` or subcommand):**
   - Support:
     - `--provider bharatstock|upstox`
     - `--universe-snapshot <path>` (e.g., `nifty-universe-v3.json`) or `--symbols` / `--isin-list`
     - `--start YYYY-MM-DD --end YYYY-MM-DD`
     - `--checkpoint <path>` (atomic JSON progress per ISIN + date chunk; resumable on rate limit or interrupt)
     - `--delay <seconds>` and `--limit <N>` (bounded batch execution per run)
     - `--dry-run` (zero network requests; counts missing ranges/chunks)
     - `--probe` (queries 1 symbol across `--start`..`--end` and prints exact earliest/latest available session returned by the provider before full cohort download)
   - Must **not** depend on `calendar-schedules/sha256` covering historical dates prior to `2026-08-01` (fixing the blocker observed in [`backfill_bharatstock_gap.py`](../../scripts/backfill_bharatstock_gap.py)).
   - Keep `equity-data-download` (`equity_data_downloader/cli.py`) fully backwards-compatible for existing `capture_provider_data.sh` callers.

---

### Slice 3 — Multi-Provider `walkforward_eval.py`, Historical Range Filtering & `₹` / `%` Reporting

1. **Provider & Window Selection (`walkforward_eval.py`):**
   - Add CLI and function parameters:
     - `--provider bharatstock|upstox` (default `"bharatstock"`): reads `adjusted_daily/provider=<provider>/` (with automatic deduplication per `(symbol, session)` preferring newest `retrieved_at` / exact adjusted Parquet partitions).
     - `--start-date YYYY-MM-DD` and `--end-date YYYY-MM-DD` (optional filters applied *after* indicator warm-up, so indicators such as `sma50` and `ret60` warm up using prior bars—e.g., Q4 2024 bars warm up Jan 2025 trades—while trades and P&L are scored strictly inside `--start-date..--end-date`).
     - `--capital-inr FLOAT` (default `1_000_000.0` optional display anchor): emit concrete Rupee (`₹`) P&L, final equity (`₹`), and max drawdown (`₹` and `%`) in portfolio output alongside `%` returns and `PF` (`Profit Factor`), matching owner readability preferences.

2. **Survivorship-Bias & Data-Integrity Provenance:**
   - Emit explicit `data_provenance` block in JSON/table reports:
     - `provider`, `adjustment_basis`, `raw_bar_range` (`min_date..max_date`), `evaluation_window` (`start..end`), `symbol_count`.
     - `membership_basis`:
       - `"POINT_IN_TIME_SNAPSHOTS"` only if date-appropriate universe snapshots govern the entire evaluated window.
       - `"CURRENT_SNAPSHOT_SURVIVORSHIP_BIASED"` whenever evaluating dates before the retained universe snapshot `window_start` (`2026-09-09` for `nifty-universe-v3.json`), with a mandatory warning banner in `table` output.

---

### Slice 4 — Ultra-Realistic Hybrid Exit Engine (`_resolve_exit` Overnight Gaps + Optional `1m` Tie-Breaker)

1. **Fix Overnight Gap Handling on All Holding Sessions (`walkforward_eval.py`):**
   - In `_resolve_exit(...)`, update loop for **every** bar `k` in `range(entry_idx, end_idx + 1)`:
     - Check splice guard first (`abs(cur.close - prev_c) / prev_c > _MAX_SINGLE_DAY_MOVE` unless corporate-action adjusted).
     - Check opening gap against stop:
       ```python
       if cur.open <= stop:
           return k, cur.open, "GAP_STOP"
       ```
       (Applies for **all** `k >= entry_idx`, not just `k == entry_idx`, eliminating optimistic fills at `stop` after overnight gap-downs.)
     - Check opening gap against target:
       ```python
       if target is not None and cur.open >= target:
           return k, cur.open, "GAP_TARGET"
       ```
     - Next check armed trailing EMA gap (`if k > entry_idx` or same-session rules as specified) / intrabar stop & target as before.

2. **Optional Hybrid `1m` Intrabar Tie-Breaker (`--intraday-tiebreak-1m`):**
   - Preserve `stop_before_target` as default when `--intraday-tiebreak-1m` is disabled or when `1m` coverage is absent.
   - When `--intraday-tiebreak-1m` is enabled:
     - Detect **ambiguous daily sessions** during exit simulation: specifically, a session `k` where **both** `cur.low <= stop` **and** `cur.high >= target` (after `cur.open > stop` and `cur.open < target`), OR where `trail_ema` arming (`cur.high >= trail_arm_price`) and `cur.close < ema_value` happen on the same bar and intraday ordering matters.
     - Query retained `1m` verified Upstox partitions via [`catalog.duckdb`](../../src/swing_trading_ai_assistant/market_data/catalog.py) / [`public_query.py`](../../src/swing_trading_ai_assistant/market_data/public_query.py) for `(symbol, session)` only on those flagged dates:
       - Walk chronological `1m` bars (`09:15`–`15:30 IST`): exit at whichever threshold (`stop` or `target`) triggers in an earlier minute bar (if a single `1m` bar still spans both, retain conservative `stop_before_target`).
       - Record optional `exit_timestamp_ist` and `resolution_source` (`"1M_INTRADAY"` vs `"1D_CONSERVATIVE"`).
     - **Report exact audit telemetry** in evaluation output:
       - `intrabar_ambiguous_bars`: total daily stop-vs-target collisions encountered.
       - `intrabar_resolved_by_1m`: count actually disambiguated from retained `1m` partitions.
       - `intrabar_conservative_fallback`: count settled conservatively (`stop_before_target`) due to missing `1m` partitions (e.g., pre-Nifty-50 or non-Nifty-50 stocks).
     - Must **never** trigger live network API requests inside `walkforward_eval.py` (strictly offline against retained stores).

---

## 4. Non-Functional Requirements, Invariants & Safety Boundaries

1. **Zero Look-Ahead & Offline Determinism:**
   - `walkforward_eval.py` must remain 100% offline, deterministic across repeated runs against identical storage state, and zero-look-ahead (`signal_idx` indicators/signals use data `<= signal_idx`; entry occurs at `open[signal_idx + 1]`).
2. **Runtime Source Verification & Manifests:**
   - Any modified module governed by `runtime_source_verifier` (`*_runtime_identity_manifest.py`) must have its SHA-256 manifest refreshed cleanly if touched; private storage roots (`~/SwingTradingAIAssistantData`) keep `0700` directory and `0600` file permissions via `StorageRootLease` / atomic writes.
3. **Secret Hygiene:**
   - Credentials (`BHARATSTOCK_API_KEY`, `UPSTOX_ACCESS_TOKEN`) are injected only at execution boundaries (`doppler run`) and never logged, serialized into checkpoints, or embedded in error messages.
4. **Rate-Limit Safety:**
   - All multi-year backfill loops must stop cleanly or back off with persisted checkpoints on `RATE_LIMITED` (HTTP 429) without losing prior progress.

---

## 5. Acceptance Criteria & Verification Rubric (For Post-Implementation Code Review)

The implementing agent's PR will be accepted only when **all** of the following pass:

| # | Criterion | Verification Method |
|---|---|---|
| 1 | **Zero Coupling:** `portfolio/brokers.py` and `portfolio/angel_one.py` remain untouched/decoupled from `market_data/` daily downloading. | Diff inspection + `grep` on imports |
| 2 | **1M Preservation:** Existing `market-data download`, `market-data coverage`, `market-data query` (`1m` Nifty 50) tests pass unchanged. | Full `pytest` suite |
| 3 | **Upstox `days/1` + Corporate Actions:** Synthetic unit tests verify chunked `days/1` fetching, backward split/bonus adjustment accuracy (e.g., 1:5 split, 1:1 bonus preserving raw `source_*` columns), and fail-closed `UNVERIFIED_SPLICE` rejection on unexplained `> 50%` drops. | Unit tests (`tests/market_data/`) |
| 4 | **Resumable Multi-Year Backfill CLI:** `--dry-run`, `--probe`, `--limit`, checkpoint save/resume on simulated HTTP 429, and pre-`2026-08-01` date ranges (without `calendar-schedules`) verified for both `bharatstock` and `upstox`. | Unit tests (`tests/scripts/` or `tests/market_data/`) |
| 5 | **Overnight Gap Realism (`_resolve_exit`):** Discriminating test proves `k > entry_idx` overnight gap-down (`cur.open < stop`) exits at `cur.open` (`GAP_STOP`), NOT at `stop`, and gap-up (`cur.open > target`) exits at `cur.open` (`GAP_TARGET`). | Unit tests (`tests/historical_evaluation/test_walkforward_eval.py`) |
| 6 | **Hybrid `1m` Tie-Breaker:** Discriminating synthetic test with two identical `1d` stop+target collision bars where `1m` partitions show target hit at `10:15` vs stop hit at `10:05`, verifying exact exit resolution + fallback when `1m` data is missing + zero provider calls. | Unit tests (`tests/historical_evaluation/test_walkforward_eval.py`) |
| 7 | **INR (`₹`), `%`, & Provenance Output:** `--capital-inr` & `--start-date`/`--end-date` compute indicator warm-up before `--start-date`, score trades strictly within `[start_date, end_date]`, emit `₹`/`%` portfolio metrics, and tag `CURRENT_SNAPSHOT_SURVIVORSHIP_BIASED` when pre-snapshot dates are evaluated. | Unit tests + CLI JSON/table assertions |
| 8 | **Quality & CI Gates:** Full `uv run pytest` (>= 87% branch coverage), `uv run pyright` (strict, 0 errors), `uv run ruff check` & `ruff format --check` clean, `ensure_source_permissions.py` clean. | CI / local verification output |

---

## 6. Suggested Implementation Order for Subagent

1. **PR / Step A:** `DailyCandleProvider` contract + `upstox_daily.py` (`days/1` + `corporate_actions.py` split/bonus adjustments) + Parquet/DuckDB writer + unit tests.
2. **PR / Step B:** `scripts/backfill_daily_ohlcv.py` (supporting `--provider bharatstock|upstox`, `--probe`, `--dry-run`, checkpoint/resume without pre-Aug-2026 calendar dependency) + unit tests.
3. **PR / Step C:** `walkforward_eval.py` upgrades (`--provider`, `--start-date`/`--end-date`, `--capital-inr` `₹`/`%` output, `membership_basis` provenance, `k >= entry_idx` `GAP_STOP`/`GAP_TARGET` fix, and `--intraday-tiebreak-1m` hybrid resolver) + unit tests.
4. **Live Validation (Post-Review):** Run `--probe` on `RELIANCE` for both BharatStock and Upstox, run bounded backfill for `2024-10-01`–`2025-09-30` (for **2025 evaluation** with Q4 2024 warm-up) and extend deeper (5–10 years) on Upstox, then evaluate in `₹` and `%`.
