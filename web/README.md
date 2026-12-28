# Swing Research Desk — Phase 7A, 7B & 7C-1

Authenticated, local-only research browser and daily workspace for retained research sessions, reports, comparisons, owner watchlists, safe exports, read-only timer status, and read-only coverage/query snapshots. These slices are presentation-only and isolated from the engine wheel, CLI entrypoints, timers and OCI image.

## What 7A, 7B & 7C-1 include

- **7A — Sign in and browse:** Django 5.2 built-in user accounts and server-side PostgreSQL sessions; owner provisioning command with no default password; username or unambiguous-email login, generic failure messages, hashed per-identifier/client-address throttling, CSRF, session rotation and flush, POST-only logout, private `no-store` responses and security headers; Inertia + React + Vite + Tailwind UI with retained session timestamps in IST, candidate/watchlist filters preserving engine ranks, stock detail with explanation ledgers, and provenance/unavailable views.
- **7B — Daily workspace:** multi-session archive (`/sessions/`) surfacing malformed files as explicit gaps; sanitized premarket JSON and close Markdown report reader (`/session/<id>/reports/`) with full POSIX/Windows path & key redaction and non-finite JSON number rejection; cross-session company history (`/companies/<symbol>/`) disclosing archive truncation; side-by-side session comparison (`/compare/`) keyed by `(group, symbol)`; owner-isolated PostgreSQL watchlists and items (`/watchlists/`, `/watchlists/<id>/`, `0002_watchlists.py`); formula-safe CSV/JSON exports (`/exports/session/<id>/`, `/exports/watchlist/<id>/`, `no-store`, `nosniff`); and read-only status/timer snapshot view (`/status/`, never invokes `systemctl`).
- **7C-1 — Retained coverage and queries (read only):** protected GET-only pages `/coverage/` and `/query/` plus JSON endpoints `/api/coverage` and `/api/query`. `/coverage/` renders a table-first month evidence ledger with overall state, counts, request identity and per-month checksums, policy/schedule digests and validation/failure codes. `/query/` renders the retained request and rows in engine order with only requested fields, formatting prices/volume and timestamps in IST plus UTC, followed by the query payload's month coverage evidence. Each API returns `{status, reason, report}` where `report` is a validated `PublicCommandReportV1` snapshot. Missing or malformed snapshots render explicit unavailable states with reason codes and never show zero-filled quantities.
- Fail-closed read-only retained-session loader for `scan-decision-evidence-envelope@v1` / `swing-trade-scan@v3`. The default `fixtures/research/` directory holds sanitized synthetic fixtures (`scan-2026-12-23.json`, `scan-2026-12-24.json`, `premarket-2026-12-24.json`, `report-2026-12-24.md`), not market evidence.
- Read-only snapshot loader for fixed `coverage.json` and `query.json` files in `fixtures/data/` (sanitized synthetic `PublicCommandReportV1` fixtures). It rejects symlinked roots/files, non-regular or oversize files, duplicate keys, non-finite numbers, malformed or tampered report schemas, non-`NSE_EQ` segments, invalid symbols, dates before `2022-01-01`, inverted or >12-month date ranges, unsupported timeframes/fields/row bounds and any non-zero `provider_attempt_count`; private path markers are redacted in linear time with collision-safe keys. Optional query-string filters are validated against the same allowlists and must exactly match the retained snapshot or the route returns an explicit `*_NOT_RETAINED` unavailable result.
- Docker Compose with internal PostgreSQL and a localhost-bound production web container (non-root, read-only filesystem, dropped capabilities, no Docker socket, no private data root, no broker credentials).

Out of scope for 7A–7C-1: Phase 7C-2 bounded scan/custom-research/download jobs, Redis worker, job models/migrations, progress/cancellation/audit and provider effects; live providers; Phase 7D private portfolio; Phase 7E paper/backtest execution dashboard; Phase 7F monitoring/intelligence; and trading actions. The web image still ships no engine package dependency, shell/SQL/URL execution or browser-supplied filesystem path.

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

Open `http://127.0.0.1:8000/login` locally. Use `docker compose restart` to verify persisted PostgreSQL users/sessions and retained-session browsing, and `docker compose down` to stop (add `-v` only when intentionally deleting the local database volume).

Backup and restore (store backups privately; they may contain account/session data):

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

## Local verification

Backend (requires PostgreSQL; the Compose `db` service is internal-only, so start a throwaway local test instance):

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
# open http://127.0.0.1:8000/login (or SWING_WEB_PORT)
docker compose restart   # existing DB user/session survives; check protected page/API
docker compose down
```

## Security notes

- Only `/login` and static assets are anonymous. Anonymous pages redirect to login; API and Inertia partial requests return `401` with no data.
- Cookies are HttpOnly/`SameSite=Lax`; the included Compose stack is local HTTP-only. `DJANGO_USE_HTTPS=1` sets Secure cookie/CSRF, SSL redirect and HSTS flags for deployments where Django actually sees HTTPS. A TLS-terminating reverse proxy would need explicit trusted-proxy configuration outside Phase 7A.
- No admin URL, public signup, default password or external font/CDN request is present. Static assets are built locally and served by WhiteNoise.
- Protected responses set `Cache-Control: no-store`, `Pragma: no-cache`, a restrictive Content Security Policy, `X-Frame-Options: DENY`, `nosniff` and `Referrer-Policy: same-origin`. Protected Inertia page state is encrypted in browser history; logout/401 clears Inertia history and its encryption keys, browser back/forward navigations revalidate with a full server reload, and persisted back-forward cache pages reload. Server-side session flush and `no-store` prevent protected content from reappearing after logout or expiry.
- The web container runs as non-root with a read-only root filesystem, dropped capabilities and `no-new-privileges`; PostgreSQL is only reachable on the internal Compose network and the web port binds `127.0.0.1` only.
- The runtime never fetches network/provider data, never places orders, never touches broker/GTT/ledger state and performs no research calculations. The only network calls are PostgreSQL over the internal Compose network and the container-local health check.
