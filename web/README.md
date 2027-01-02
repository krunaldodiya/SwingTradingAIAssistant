# Swing Research Desk — Complete Phase 7 (7A–7F)

Authenticated, local-only research browser covering retained research sessions, daily workspace, read-only coverage/query snapshots, bounded internal jobs, read-only private portfolio display, reproducible sandboxed backtests/separate paper reports, and qualification-gated intelligence/monitoring. These slices are isolated from the engine wheel, CLI entrypoints, timers and OCI image.

**Current status (2027-01-02):** Phase 7A–7F are implemented locally; there is no hosted service. `SWING_WEB_LOCAL_BACKTEST_ENABLED` defaults to `false` and `SANDBOXED_FIXTURE` remains the default execution path. The isolated `LOCAL_ENGINE` worker, strict error envelope, supervised subprocess, unified interpreter/dependencies and Docker/Compose packaging are implemented in PR 1 of 2 for [#637](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/637); the vectorized ranking kernel, warm Parquet/Arrow cache, parameterized replay mirror and benchmark closeout remain PR 2. See [the closeout PRD](../docs/prd/2027-01-02-milestone-b-local-engine-closeout-prd.md) and the [ten-milestone status and acceptance checks](../docs/prd/2026-12-29-beyond-16pct-cagr-roadmap-prd.md#current-ten-milestone-status-and-acceptance-checks).

## What Phase 7A–7F includes

- **7A — Sign in and browse:** Django 5.2 built-in user accounts and server-side PostgreSQL sessions; owner provisioning command with no default password; username or unambiguous-email login, generic failure messages, hashed per-identifier/client-address throttling, CSRF, session rotation and flush, POST-only logout, private `no-store` responses and security headers; Inertia + React + Vite + Tailwind UI with retained session timestamps in IST, candidate/watchlist filters preserving engine ranks, stock detail with explanation ledgers, and provenance/unavailable views.
- **7B — Daily workspace:** multi-session archive (`/sessions/`) surfacing malformed files as explicit gaps; sanitized premarket JSON and close Markdown report reader (`/session/<id>/reports/`) with full POSIX/Windows path & key redaction and non-finite JSON number rejection; cross-session company history (`/companies/<symbol>/`) disclosing archive truncation; side-by-side session comparison (`/compare/`) keyed by `(group, symbol)`; owner-isolated PostgreSQL watchlists and items (`/watchlists/`, `/watchlists/<id>/`, `0002_watchlists.py`); formula-safe CSV/JSON exports (`/exports/session/<id>/`, `/exports/watchlist/<id>/`, `no-store`, `nosniff`); and read-only status/timer snapshot view (`/status/`, never invokes `systemctl`).
- **7C-1 — Retained coverage and queries (read only):** protected GET-only pages `/coverage/` and `/query/` plus JSON endpoints `/api/coverage` and `/api/query`. `/coverage/` renders a table-first month evidence ledger with overall state, counts, request identity and per-month checksums, policy/schedule digests and validation/failure codes. `/query/` renders the retained request and rows in engine order with only requested fields, formatting prices/volume and timestamps in IST plus UTC, followed by the query payload's month coverage evidence. Each API returns `{status, reason, report}` where `report` is a validated `PublicCommandReportV1` snapshot. Missing or malformed snapshots render explicit unavailable states with reason codes and never show zero-filled quantities.
- Fail-closed read-only retained-session loader for `scan-decision-evidence-envelope@v1` / `swing-trade-scan@v3`. The default `fixtures/research/` directory holds sanitized synthetic fixtures (`scan-2026-12-23.json`, `scan-2026-12-24.json`, `premarket-2026-12-24.json`, `report-2026-12-24.md`), not market evidence.
- Read-only snapshot loader for fixed `coverage.json` and `query.json` files in `fixtures/data/` (sanitized synthetic `PublicCommandReportV1` fixtures). It rejects symlinked roots/files, non-regular or oversize files, duplicate keys, non-finite numbers, malformed or tampered report schemas, non-`NSE_EQ` segments, invalid symbols, dates before `2022-01-01`, inverted or >12-month date ranges, unsupported timeframes/fields/row bounds and any non-zero `provider_attempt_count`; private path markers are redacted in linear time with collision-safe keys. Optional query-string filters are validated against the same allowlists and must exactly match the retained snapshot or the route returns an explicit `*_NOT_RETAINED` unavailable result.
- **7C-2 — Bounded jobs, preview/confirmation, Redis worker and audit trail:** owner-scoped `ResearchJob` / `JobAuditEvent` models and migration `0003_jobs.py`; protected pages `/jobs/` and `/jobs/<uuid>/` plus `/api/jobs`, `/api/jobs/<uuid>`, `POST /api/jobs/preview`, `POST /api/jobs`, and `POST /api/jobs/<uuid>/cancel`. Allowlisted operations are `coverage_refresh` (no provider impact; retained coverage snapshot inspection), `bounded_scan`, `custom_research`, and `bounded_download` (provider-impact flag; bounded profile/`NSE_EQ` symbol/dates/timeframe, <=12 touched months, strict server-side validation and canonical parameters). Preview reports duplicate status, deterministic idempotency key and impact summary and issues a short-lived HMAC-signed confirmation token bound to owner and canonical parameters for provider-impact operations. Creation requires explicit `confirm_provider_impact=true` plus a matching unexpired token, enforces duplicate protection with a database unique constraint, and fails closed with `503 QUEUE_UNAVAILABLE` (no job queued) when Redis is unreachable. The internal Redis-backed `run_job_worker` management command uses `BRPOP`/DB leases, step progress updates, cooperative cancellation, sanitized failure recovery, stale-lease restart recovery, requeue-on-start for queued jobs and the complete `PREVIEWED`/`QUEUED`/`DUPLICATE_REJECTED`/`STARTED`/`PROGRESS`/`CANCEL_REQUESTED`/`CANCELLED`/`COMPLETED`/`FAILED`/`RECOVERED` audit trail. The deterministic executor adapter is explicitly `SANDBOXED_FIXTURE`: it never imports engine packages, performs no live provider HTTP request, broker action, order or GTT change, and labels every result accordingly. The Jobs/JobDetail UI provides table-first history, impact preview, required confirmation panel, progress bar, cancellation, IST+UTC timestamps, execution-mode badge, result summary and audit timeline.
- **7D — Private read-only portfolio:** protected GET `/portfolio/` and `/api/portfolio`; fail-closed `portfolio_source.py` loads fixed `portfolio.json` from `SWING_WEB_PORTFOLIO_DIR` (`O_NOFOLLOW`/`O_NONBLOCK` descriptors, bounded reads, duplicate-key/non-finite rejection, sanitized synthetic fixture `fixtures/portfolio/portfolio.json`). UI separates verified strategy holdings, external/manual holdings (distinct read-only), commitments/GTTs (read-only), per-stock blockers and withheld quantities; Phase 1 (#561) evidence-gate status banner; null/unverified quantities are rendered explicitly as Withheld/unavailable and never zero-filled. Zero broker calls, order submission or GTT edit controls.
- **7E — Reproducible backtesting and separate paper reports:** protected `/backtests/`, `/backtests/<uuid>/`, `/paper/`, `/api/backtests`, `/api/backtests/<uuid>`, `/api/paper` and owner-scoped CSV export `/exports/backtest/<uuid>/?profile=<profile>`. `ResearchJob` admits allowlisted `backtest_run` with a canonical non-empty, duplicate-free `profiles[]` list (1–4 registered profiles excluding V5, including `BASELINE_R4`, `GATE_RANK_NOVOL_PLUS_RETAIN`, `NOVOL25_RETAIN`, `NOVOL15_CL10_WEEKLY5D_B42C30` and shadow candidates), custom bounded `starting_cash_inr` (`₹50,000..₹10,00,00,000`, retaining ₹10L/₹25L presets), strict inclusive ISO dates (`from_date < to_date`, 15-year max span, bounds `2000-01-01..2035-12-31`), bounded cost bps, `provider_impact=False` and explicit execution-mode handling through the existing preview/idempotency/duplicate-protection/Redis-worker lifecycle. `evaluation_source.py` fail-closed loads `backtest-performance.json` (canonical `backtest-performance@v1` synthetic suite with engine-exact `metrics`, `series`, `provenance`, canonical six-field `period_returns` rows, canonical `benchmark_relative` blocks carrying `metadata` plus all `BENCHMARK_FIELDS` (`UNAVAILABLE` with `BENCHMARK_UNAVAILABLE`), engine-owned `monthly_drawdowns` and explicit null reasons), while legacy `backtest.json`/`load_backtest_report()` remain read-only compatibility surfaces; `paper.json` remains separate. The simulator UI exposes capital/preset input, date validation and bounded multi-select profile checkboxes; detail pages compare profiles, show the full canonical metrics table including Alpha/Beta with explicit null reasons, monthly drawdown table, accessible SVG equity/drawdown charts, period returns with partial markers, regime breakdown, searchable trade ledger, open positions, unfilled signals and profile-aware formula-safe CSV export. The unified profile registry resolves aliases and marks unsupported profiles explicitly. `SWING_WEB_LOCAL_BACKTEST_ENABLED` defaults to `false`; `SANDBOXED_FIXTURE` stays the default. When explicitly enabled, `LOCAL_ENGINE` requests run through the isolated local worker subprocess with scrubbed environment, supervised timeout/RSS/stdout bounds, lease/cancellation heartbeat and a validated `LOCAL_ENGINE` report envelope with no fixture fallback; failures carry explicit sanitized `LOCAL_ENGINE_*` error codes. Slice 1 local domain is `BASELINE_R4` and `GATE_RANK_NOVOL_PLUS_RETAIN`/`NOVOL25_RETAIN`, window `2015-01-01..2026-12-14`, `starting_cash_inr=1000000`, and `cost_bps` 25 or 50; Clenow profiles stay unsupported with explicit reason because no committed settled-cash account replay oracle exists yet. It remains disabled by default and the PR 2 vectorized/cached latency and warm-cache closeout is still pending (see [Local engine worker status and limits](#local-engine-worker-status-and-limits)). Paper page is visibly separate from backtests/walk-forward reports, shows shadow-tracker profiles (`BASELINE_R4`, `GATE_RANK_NOVOL_PLUS_RETAIN`, `NOVOL15_CLENOW10_BREADTH42_CAP30`, `NOVOL15_CL10_WEEKLY3D_B42C30`) marked `promotion: NONE`, and never blends returns or promotes profiles.
- **7F — Qualification-gated intelligence and monitoring:** protected `/intelligence/`, `/monitoring/`, `/api/intelligence`, `/api/monitoring`; `intelligence_source.py` optionally loads `intelligence.json`/`monitoring.json` from `SWING_WEB_INTELLIGENCE_DIR` with the same fail-closed snapshot rules. Events/news/conditions (#571) and regime/signal-decay monitoring (#567) default explicitly to `UNAVAILABLE` with reason codes; only qualified dated evidence, alternative explanations, alerts and monitoring statuses are ever displayed (unqualified/gate-blocked items are withheld and counted). No promotion actions exist in the UI.
- Docker Compose with internal PostgreSQL, internal Redis (`redis:7-alpine`, append-only volume, no published host port, healthcheck) and a localhost-bound production web container plus hardened read-only non-root worker (`read_only`, `/tmp` tmpfs, dropped capabilities, `no-new-privileges`, no Docker socket, no private data root, no broker credentials).

Out of scope for Phase 7A–7F: live provider effects through the web app; live broker/GTT writes or order submission; strategy promotion from the UI; engine research logic changes; and installing scheduled timers or OCI release changes. The Docker image now packages the read-only engine source/artifacts under `/app/engine` and unified Python dependencies (`pyarrow`, `numpy`, `polars`) for the gated local worker, while the default path still uses only deterministic **SANDBOXED_FIXTURE** or synthetic retained snapshots and never performs live provider execution. No shell/SQL/URL execution or browser-supplied filesystem path is exposed.

## Start, provision, stop

```bash
cd web
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # set DJANGO_SECRET_KEY and POSTGRES_PASSWORD in .env
docker compose up -d --build
docker compose ps
```

Provision the owner without putting a password in shell arguments or environment files:

```bash
docker compose run --rm web python manage.py provision_owner \
  --username owner --email owner@example.test
```

The command prompts twice for a password and validates it with Django's password validators. For scripted local setup only, `--password-stdin` reads one line from stdin; never pass passwords via argv or environment.

Open `http://127.0.0.1:8000/login` locally. Compose starts `db`, internal `redis`, `web`, and the hardened `worker` service (`python manage.py run_job_worker`). Use `docker compose restart` to verify persisted PostgreSQL users/sessions and retained-session browsing, and `docker compose down` to stop (add `-v` only when intentionally deleting the local database/Redis volumes). Redis is persistent via `--appendonly yes` on the `swing_web_redis_data` volume and has no published host port.

Backup and restore (store backups privately; they may contain account/session/job data):

```bash
docker compose exec -T db pg_dump -U "${POSTGRES_USER:-swingweb}" "${POSTGRES_DB:-swingweb}" > swing-web-backup.sql
docker compose exec -T db psql -U "${POSTGRES_USER:-swingweb}" "${POSTGRES_DB:-swingweb}" < swing-web-backup.sql
```

## Retained research input

- Default: the sanitized fixture in `fixtures/research`, mounted read-only into `/app/fixtures/research`.
- Approved real retained scan extracts may be placed in a dedicated directory and selected with `SWING_WEB_RESEARCH_HOST_DIR` in the gitignored `web/.env`. It is mounted read-only only at `/app/fixtures/research`; the container's `SWING_WEB_RESEARCH_DIR` remains `/app/fixtures/research`. Never mount the entire private data root, broker credentials or the Docker socket.
- The loader reads only direct regular files named `scan-*.json` from an absolute, non-symlink research directory, rejects symlinks/non-regular newest entries, oversize files, malformed/non-finite JSON, missing decision-session fields and unsupported schemas, and never falls back to an older file when the newest entry is malformed or rejected. Universe provenance preserves the retained source URL/digest pairs for every supported v3 universe (including both `NIFTY_200` sources). `storage_root_sha256`, private markers and sensitive keys are omitted/redacted before props reach the browser.
- The fixture is synthetic and labelled `SANITIZED_SYNTHETIC_FIXTURE`; it is not market evidence.

### Retained coverage and query snapshots

- Default: sanitized fixtures in `fixtures/data/` (`coverage.json`, `query.json`), mounted read-only into `/app/fixtures/data` by Compose and copied into the image for unpinned local runs.
- To supply an approved retained snapshot extract, put the fixed files in a dedicated directory and set `SWING_WEB_DATA_HOST_DIR` in the gitignored `web/.env`. Compose mounts that host directory read-only only at `/app/fixtures/data`; `SWING_WEB_DATA_DIR` remains `/app/fixtures/data`. Never mount the private data root, credentials or the Docker socket. `SWING_WEB_DATA_MAX_BYTES` bounds each snapshot read (default `8388608`).
- Only the exact fixed filenames `coverage.json` and `query.json` are opened from the absolute, non-symlink root using `O_NOFOLLOW` no-follow descriptors and bounded reads. Browser query parameters never become paths, SQL, URLs or shell arguments. Both loaders validate the full public v1 report envelope, request allowlists, month evidence, row ordering/windows for query snapshots, `provider_attempt_count == 0`, and no zero-fill of missing months. API and page responses keep `Cache-Control: no-store`, CSP/`nosniff` headers and encrypted Inertia history.
- `GET /api/coverage` and `GET /api/query` return `{"status":"AVAILABLE","reason":null,"report":<PublicCommandReportV1>}` on success. Invalid allowlisted filter parameters return `400` with an unavailable wrapper and reason code; valid filters that do not exactly match the retained snapshot return `404` with `COVERAGE_NOT_RETAINED` or `QUERY_NOT_RETAINED`; missing, unreadable or malformed snapshots return `503` with an explicit reason code. Pages render the same states in the UI, and the API/pages are protected GET-only routes (`401` for anonymous API/Inertia partial requests, `302` to login for anonymous pages, `405` for non-GET).

### Retained portfolio, evaluation, intelligence and monitoring snapshots

- `SWING_WEB_PORTFOLIO_DIR` (default `/app/fixtures/portfolio`, host override `SWING_WEB_PORTFOLIO_HOST_DIR`): fixed read-only `portfolio.json` containing only sanitized synthetic snapshot data in this repository. `SWING_WEB_PORTFOLIO_MAX_BYTES` bounds reads.
- `SWING_WEB_EVALUATION_DIR` (default `/app/fixtures/evaluation`, host override `SWING_WEB_EVALUATION_HOST_DIR`): fixed read-only `backtest-performance.json` canonical `backtest-performance@v1` synthetic multi-profile suite, legacy compatibility `backtest.json`, and separate `paper.json` evaluation snapshots. `SWING_WEB_EVALUATION_MAX_BYTES` bounds reads. Backtests are labeled `SANDBOXED_FIXTURE` / `SANDBOXED_FIXTURE_REPLAY`; paper reports are a separate shadow family with promotion `NONE`.
- `SWING_WEB_INTELLIGENCE_DIR` (default `/app/fixtures/intelligence`, host override `SWING_WEB_INTELLIGENCE_HOST_DIR`): optional fixed `intelligence.json` / `monitoring.json` snapshots; missing files still expose explicit `UNAVAILABLE` gates for #571 and #567 with clear reason codes. `SWING_WEB_INTELLIGENCE_MAX_BYTES` bounds reads.
- All snapshot directories are mounted read-only into `/app/fixtures/...` by Compose for both web and worker. Only fixed filenames are opened from an absolute non-symlink root using `O_NOFOLLOW` + `O_NONBLOCK` descriptors, bounded reads, duplicate-key and non-finite rejection, strict schema validation and linear-time path redaction. Never mount the private data root, broker credentials or the Docker socket; never commit real user cash/holdings/quantities or private snapshots.

### Bounded jobs and worker

- Operations are fixed to `coverage_refresh`, `bounded_scan`, `custom_research`, `bounded_download`, and `backtest_run`; unknown operations, extra keys, shell/path/URL values, non-finite numbers and duplicate JSON keys are rejected. `backtest_run` accepts only a canonical non-empty unique `profiles[]` list (1–4 registered profiles excluding V5; legacy singular `profile` is rejected), bounded inclusive ISO dates with `from_date < to_date` (<=15 years, 2000-01-01..2035-12-31), custom `starting_cash_inr` in ₹50,000..₹10,00,00,000 (₹10L/₹25L presets retained) and bounded round-trip cost bps; it never carries provider impact. `SWING_WEB_LOCAL_BACKTEST_ENABLED` defaults to `false` (safe `SANDBOXED_FIXTURE` default). When explicitly enabled, `backtest_run` uses `LOCAL_ENGINE`; jobs run the isolated worker and fail closed with explicit `LOCAL_ENGINE_*` errors instead of falling back to fixture reports. Provider-impact operations require `POST /api/jobs/preview` first and an explicit `confirm_provider_impact=true` plus matching, unexpired `confirmation_token` on `POST /api/jobs`; tokens are stored only as SHA-256 hashes. Each request gets a deterministic owner-bound `idempotency_key` with a database unique constraint; duplicate submissions return `409` with the existing safe job reference/status and append `DUPLICATE_REJECTED`. If Redis enqueue fails, the job row/audit are removed and the API returns `503 QUEUE_UNAVAILABLE`; it never claims a job is queued without an enqueue.
- `SWING_WEB_REDIS_URL` defaults to `redis://redis:6379/0` (internal Compose network). The worker (`python manage.py run_job_worker`, optional `--once`/`--poll-timeout`/`--worker-id`) consumes the bounded queue with `BRPOP`, holds DB leases, recovers stale `RUNNING` leases to `QUEUED` with a `RECOVERED` audit event and requeues queued jobs on restart. `SWING_WEB_JOB_LEASE_SECONDS`, `SWING_WEB_JOB_CONFIRMATION_TTL_SECONDS`, `SWING_WEB_JOB_POLL_TIMEOUT_SECONDS`, `SWING_WEB_JOB_QUEUE_TIMEOUT_SECONDS`, `SWING_WEB_JOB_MAX_LIST`, `SWING_WEB_JOB_REQUEST_MAX_BYTES` and `SWING_WEB_JOB_STEP_DELAY_SECONDS` are optional runtime bounds; `SWING_WEB_LOCAL_BACKTEST_ENABLED` defaults to `false` and the local worker remains disabled by default pending PR 2 benchmark verification.
- The default executor adapter runs deterministic `SANDBOXED_FIXTURE` behavior and labels `execution_mode=SANDBOXED_FIXTURE`; `coverage_refresh` inspects the retained coverage snapshot read-only, `backtest_run` filters the validated canonical `backtest-performance.json` suite to the requested profiles and stores immutable `backtest-performance@v1` reports as `SANDBOXED_FIXTURE_REPLAY` in the job result summary without executing a live engine, while scan/research/download fixtures record bounded parameters and safe sandbox completion without pretending a live provider fetch occurred. When explicitly enabled, `LOCAL_ENGINE` jobs invoke the isolated local-engine worker subprocess with a validated `backtest-engine-report@v1`/`LOCAL_ENGINE_JOB_SCHEMA` envelope and concrete `LOCAL_ENGINE_*` failure codes; there is no fixture fallback, and the flag stays disabled by default. Intelligence/monitoring snapshots are qualification-gated and default to explicit `UNAVAILABLE` #571/#567 gates until qualified evidence is retained.

### Local engine worker status and limits

- PR #658 added strict fixture-integrity recomputation, a separate validated `LOCAL_ENGINE` report envelope with job/profile/profile-alias/date/capital/cost/digest bindings, bounded exact-count pagination, an isolated worker subprocess with scrubbed environment/timeout/RSS/stdout limits and lease/cancel checks, and nullable cold/warm benchmark telemetry. PR 1 of 2 on #637 adds unified Python dependencies (`pyarrow`, `numpy`, `polars`) in both root and web locks, strict `local-engine-error@v1` stdout errors with exit codes `2`/`3`, stderr isolation, supervised `Popen` polling with timeout/RSS/stdout/heartbeat and kill-group cleanup, truthful `python-reference-local@v1` kernel provenance, fixture-exact monthly drawdowns, O(N) unfilled-signal lookup, and Docker/Compose packaging under `/app/engine` with worker-only read-only data mount and private cache volume. `SWING_WEB_LOCAL_BACKTEST_MAX_RSS_KB` default is `7_340_032` KiB (7 GiB) to cover the measured `5.91 GiB` peak RSS with bounded headroom.
- The live host benchmark on `main` @ `0fb2e0b8` verified exact metrics for `BASELINE_R4` (`14.8326%` CAGR, `-26.1853%` max DD) and `GATE_RANK_NOVOL_PLUS_RETAIN` (`16.1770%` CAGR, `-26.0717%` max DD), but measured `684.00 s` cold / `651.61 s` warm (only ~`4.7%` warm speedup) and `5.91 GiB` peak RSS.
- PR 1 removes the interpreter/dependency split and stdout-envelope blockers and proves strict JSON/timeout/RSS/cancel/lease/report-substitution behavior with tests and in-container smoke checks. The remaining blocker is latency/RSS/interactive performance: PR 2 adds the bit-exact vectorized NOVOL25 ranking kernel, prepared-context Parquet/Arrow warm cache, parameterized replay mirror for custom capital/window, and measured cold/warm p50/p95 receipts against the [Milestone B closeout PRD](../docs/prd/2027-01-02-milestone-b-local-engine-closeout-prd.md).
- Slice 1 local-engine domain is `BASELINE_R4` and `GATE_RANK_NOVOL_PLUS_RETAIN` (alias `NOVOL25_RETAIN`), window `2015-01-01..2026-12-14`, `starting_cash_inr=1000000`, `cost_bps` 25 or 50. `NOVOL15_CLENOW10_BREADTH42_CAP30` and `NOVOL15_CL10_WEEKLY3D_B42C30` remain unsupported in local mode with explicit reason `LOCAL_ENGINE_PROFILE_REPLAY_NOT_WIRED`; V5 and non-profile strings are never admitted. No default switch or live engine claim is authorized while the flag is false.
- Worker-only Compose settings: `SWING_WEB_LOCAL_BACKTEST_DATA_ROOT=/data/local-engine`, `SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT=/app/engine`, `SWING_WEB_LOCAL_BACKTEST_CACHE_DIR=/cache/local-engine` (reserved for the PR 2 warm cache), read-only bind `SWING_WEB_LOCAL_BACKTEST_HOST_DATA_DIR:/data/local-engine:ro`, and named volume `local_engine_context_cache:/cache/local-engine`. The `web` service receives none of these mounts or added local-engine env vars.

## Local verification

Backend (requires PostgreSQL; the Compose `db` service is internal-only, so start a throwaway local test instance; app tests inject an in-memory fake Redis queue, while Compose smoke uses the real internal Redis):

```bash
docker run --rm -d --name swing-web-test-db \
  -e POSTGRES_DB=swingweb -e POSTGRES_USER=swingweb \
  -e POSTGRES_PASSWORD=testpass -p 127.0.0.1:55432:5432 postgres:17-alpine
uv sync --project web --frozen
cd web
DJANGO_SECRET_KEY=local-test-secret-only POSTGRES_PASSWORD=testpass \
  POSTGRES_HOST=127.0.0.1 POSTGRES_PORT=55432 \
  .venv/bin/pytest -q
cd ..
uv run --no-sync --extra dev pyright -p web/pyrightconfig.json
# stop the throwaway test DB: docker rm -f swing-web-test-db
```

Frontend:

```bash
cd web/frontend
npm ci
npm run lint
npm run typecheck
npm test
npm run build
```

Static checks from the repository root:

```bash
ruff format --check web
ruff check web
git diff --check
```

Hosted Quality CI runs the same backend tests, web type check, frontend lint,
type check, tests and production build alongside the existing repository gate.
The production build also audits built public assets for protected fixture
content. Web build/test installs are lockfile-backed; no Actions cache or
artifact upload is used.

Container smoke (release image, localhost only):

```bash
cd web
docker compose up -d --build
docker compose ps   # db/redis/worker healthy, web localhost-bound
# open http://127.0.0.1:8000/login (or SWING_WEB_PORT), then /jobs/
docker compose restart   # existing DB user/session and job state survive; check protected page/API
docker compose down
```

## Security notes

- Only `/login` and static assets are anonymous. Anonymous pages redirect to login; API and Inertia partial requests return `401` with no data.
- Cookies are HttpOnly/`SameSite=Lax`; the included Compose stack is local HTTP-only. `DJANGO_USE_HTTPS=1` sets Secure cookie/CSRF, SSL redirect and HSTS flags for deployments where Django actually sees HTTPS. A TLS-terminating reverse proxy would need explicit trusted-proxy configuration outside Phase 7A.
- No admin URL, public signup, default password or external font/CDN request is present. Static assets are built locally and served by WhiteNoise.
- Protected responses set `Cache-Control: no-store`, `Pragma: no-cache`, a restrictive Content Security Policy, `X-Frame-Options: DENY`, `nosniff` and `Referrer-Policy: same-origin`. Protected Inertia page state is encrypted in browser history; logout/401 clears Inertia history and its encryption keys, browser back/forward navigations revalidate with a full server reload, and persisted back-forward cache pages reload. Server-side session flush and `no-store` prevent protected content from reappearing after logout or expiry.
- The web and worker containers run as non-root with a read-only root filesystem, `/tmp` tmpfs, dropped capabilities and `no-new-privileges`; PostgreSQL and Redis are only reachable on the internal Compose network, Redis has no published host port, and the web port binds `127.0.0.1` only.
- Jobs are owner-isolated (cross-owner detail/cancel/API returns `404`), parameter/token inputs are strictly allowlisted and bounded, confirmation tokens are short-lived HMAC-signed values stored only as hashes, idempotency is protected by a database unique constraint, and job/progress/error/audit/result values are sanitized with linear-time private-path redaction. All mutating API routes require session auth and CSRF; pages/API keep `no-store`, CSP/`nosniff` and encrypted Inertia history.
- The runtime never fetches live provider data, never places orders and never touches broker/GTT/ledger state. The default `SANDBOXED_FIXTURE` path imports no engine package; the disabled-by-default `LOCAL_ENGINE` worker imports engine modules only inside its isolated subprocess with a scrubbed environment, read-only data root and no network calls, and remains under the #637 closeout gate. The portfolio view is strictly read-only with no broker/order/GTT mutation controls; intelligence/monitoring expose no promotion actions; paper stays visibly separate from backtests. The only network calls are PostgreSQL and Redis over the internal Compose network and the container-local health check; default jobs execute the explicit deterministic `SANDBOXED_FIXTURE` adapter only.
