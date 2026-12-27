# Phase 7A — Authenticated sign-in and retained research browser

27 December 2026 IST · Status: planned (tracked in [#615](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/615) under web epic [#457](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/457))

Governing context: [roadmap](../roadmap.md), [Phase 7 web app PRD](2026-12-23-swing-web-app.md), [web backtesting dashboard PRD](2026-12-16-web-backtesting-dashboard-prd.md), [research findings ledger](../notes/2026-12-25-research-findings-ledger.md) and the existing [automated scan workflow](../workflows/automated-nifty100-scan.md).

## Outcome

Deliver the first working vertical slice of the private swing research web app. An owner can start a local-only Docker Compose stack cleanly, provision one owner without a default password, sign in through Django authentication, and browse one retained research session: ranked research shortlist, stock detail, and the evidence/provenance needed to understand what the session is and what remains unavailable. The browser is presentation-only: all prices, ranks, decisions, scores, risk facts and evidence remain engine-owned retained values.

## Design direction

- **Palette:** cool mist `#EEF2EC` paper, pine `#10231C` ink/header surface, forest `#145C4A` primary action, marigold `#B85312` attention/signal accent, rosewood `#A62F4A` loss, and mineral line `#CAD5CB`. Signal colour is used only where evidence or attention changes.
- **Type:** bundled Fraunces variable serif for the session date/display hierarchy and Archivo variable sans for controls/body; tabular numerals for prices, ranks and percentages. No external font request at runtime.
- **Layout:** an editorial market ledger, not a card grid. Desktop: a thin persistent identity rail, an oversized session header with separated IST timestamps, a shortlist table with a wide rank gutter, and a sticky right-hand evidence panel for the selected stock. Mobile: stacked header, horizontally contained shortlist, detail page/section. Alignment is left-led; numeric columns align right.
- **Interaction/motion:** one restrained signal-line draw on first session load; no per-row entrance animation; reduced-motion disables it. Focus is always visible, tables retain semantic headers/captions, and empty/error/unavailable states explain the next step.

```text
WIDE
+----+------------------------------------------------------+----------------------+
| id | After the close · 24 Dec 2026                        | Request     11:16 IST|
|    | [Retained research session]  [Fixture / provenance]  | Session     24 Dec   |
|    |                                                      | Ranking     24 Dec   |
|    | SHORTLIST  Candidates (4) | Leadership watchlist (4) | Price time  24 Dec   |
|    | ---------------------------------------------------  |                      |
|    | 01  ALPHATECH  Technology  ₹1,284.50  +18.4%  Strong | SELECTED STOCK       |
|    | 02  BRAVEWORKS Financial   ₹  842.10  +12.7%  Base   | ALPHATECH            |
|    | ...                                                  | thesis/evidence      |
|    | [search/filter preserves original rank]              | provenance + gaps    |
+----+------------------------------------------------------+----------------------+
NARROW
[header/timestamps stacked] -> [filter] -> [shortlist rows] -> [stock detail page/panel]
```

## Architecture and isolation

- Add `web/` as a self-contained application package with Django project `swing_web`, app `research_browser`, React/Inertia frontend in `web/frontend`, sanitized fixture in `web/fixtures/research`, backend/frontend tests, Dockerfile and Docker Compose. Do not add web dependencies to the engine wheel, CLI scripts, root `pyproject.toml`, scheduled timers or existing OCI image.
- Django serves authenticated Inertia pages and a narrow read-only JSON endpoint. React, Vite and Tailwind render the UI from server-provided Inertia props; no browser-side research calculations. A small in-repo Inertia response helper writes the standard Inertia page JSON protocol (`X-Inertia`, version, `Vary`) without adding a third-party Django adapter.
- Production Compose has `web` and `db` (PostgreSQL 17) only; no Redis/worker until 7C jobs. Postgres data is internal to a named volume; web binds `127.0.0.1:${SWING_WEB_PORT:-8000}` only. Release image builds frontend assets in a Node stage and serves them with collected Django static assets through Gunicorn/WhiteNoise as a non-root user. No Docker socket, host root, broker credentials or whole private data root is mounted.
- Required secret configuration (`DJANGO_SECRET_KEY`, database password) comes from runtime environment and fails closed when absent; `web/.env.example` contains non-secret placeholders and local instructions. No default owner password or public signup.
- Owner provisioning uses a Django management command (`provision_owner`) that requires username and email, reads passwords only from an interactive prompt or explicit stdin (never argv/env), enforces Django password validators, rejects duplicate/ambiguous accounts and creates a normal active owner account.

## Authentication, sessions and access

- Only `GET/POST /login` and necessary built static assets are anonymous. All pages, Inertia partial requests and API responses require authentication by default. Anonymous page requests redirect to same-origin validated `next` login; anonymous API/Inertia partial requests return `401` JSON without session/data content.
- Login accepts username or an unambiguous case-insensitive email. Zero matches, multiple matches across username/email, wrong password and disabled users all return the same generic failure message. Login rotates the session key through Django `login()`. Logout is POST-only with CSRF and flushes the session; GET returns 405.
- CSRF middleware protects login/logout and all writes. Session cookies are HttpOnly and SameSite=Lax, with Secure controlled for HTTPS deployment; explicit `ALLOWED_HOSTS`/`CSRF_TRUSTED_ORIGINS` come from environment. Protected responses set private `no-store` headers. Login throttling hashes normalized identifier plus client address and blocks repeated failures for a bounded window without storing raw identifiers or passwords; logs contain no passwords, tokens or private payloads.
- The retained-session catalog is shared read-only research input for an authenticated owner; no user-generated private result exists in 7A. Session isolation tests prove one login/logout/identity response cannot expose another user's session or JSON; future private objects must carry explicit ownership. `/api/me` returns only the current username. Cross-user/ownership enforcement is tested for session isolation and protected endpoints, and no admin or public signup route is exposed.
- Browser state on logout or session expiry clears protected Inertia history; the frontend reloads login for non-Inertia 401/redirect responses and `pageshow` persisted back-navigation cannot show protected content because protected responses are non-cacheable.

## Retained session input and fail-closed states

- Settings read an optional absolute `SWING_WEB_RESEARCH_DIR`; the container default is the baked read-only sanitized fixture directory. No path or URL from a request selects a file. The loader enumerates only direct, non-symlink `scan-*.json` files in that directory with a bounded file size and rejects malformed JSON/non-finite values.
- Accepted input is the existing retained scan envelope `scan-decision-evidence-envelope@v1` with nested `scan.schema = swing-trade-scan@v3`, or a direct `swing-trade-scan@v3` object. Required read-only display fields: scan timestamp, universe type, decision session (`market_regime.breadth_v2.decision_session`), counts, candidates, other stock rows and result identity. Optional fields render only when validated; unsupported shapes fail closed.
- The latest session is selected by sorted retained filename/timestamp. A newer malformed/unreadable file produces an explicit `MALFORMED_RETAINED_SESSION`/`UNAVAILABLE` state; it never silently falls back to an older scan. Missing directory/files produce `NO_RETAINED_SESSION`. Unknown session id or unknown stock produces explicit 404/unavailable pages/JSON.
- View model maps without recalculating research: request time is `scan_timestamp` converted to IST; exchange session and ranking cutoff come from the retained decision session; price time is the same retained decision session close and is labelled as such. Counts, ranks, prices, decisions, watchlist order, hashes and provenance strings are passed through as text/structured fields. `storage_root_sha256` is never sent to the browser. No network, provider, broker, order, GTT, ledger or market-data call exists in the web runtime.
- Sanitized fixture `web/fixtures/research/scan-2026-12-24.json` is explicitly marked `evidence_classification = SANITIZED_SYNTHETIC_FIXTURE` and contains fictional symbols/values shaped like the retained contract. Fixture-parity tests compare every rendered shortlist/detail/provenance value against this JSON and confirm the fixture envelope fields match the retained scan contract.

## User-facing 7A surface

- **Login:** username-or-email field, password field, generic error state, throttle notice, CSRF hidden input, next-target preservation; no protected content in HTML/props/history.
- **Session overview:** session identity, exchange session and four separated IST time facts, universe/session counts, regime summary, explicit fixture/synthetic banner when applicable, non-candidate count; no profit/advice claims.
- **Shortlist:** two engine-ordered groups — confirmed research candidates (order preserved, rank 1..n) and leadership watchlist (engine-provided rank preserved) — with search and setup/industry filter that never renumbers ranks. Rows show symbol, industry, price, setup/decision, and engine-provided excess return/performance score when present; missing fields render `Unavailable` with reason, never zero. Keyboard-accessible rows link to stock detail.
- **Stock detail:** symbol/ISIN/exchange/universe tier, decision/policy/safety status, engine candidate summary (setup, price, stop reference, risk per share, relative strength, volume, price action, breakout distance, sector, invalidation), safety/policy explanation ledgers when present, watchlist evidence when present, and explicit unavailable guidance for other-stock-only rows. All raw evidence values are escaped text; no calculations in React/Django.
- **Provenance:** source envelope/schema, universe evidence source/digest/retrieval time (safe fields only), runtime/result identity hashes, decision-evidence handle if safe, fixture classification, and loader status. Every unavailable/malformed state has a stable reason code and helpful plain-language message.

## Tests-first and acceptance

1. Write backend tests before code for login username/email/ambiguous/disabled/generic failure/session rotation/throttling; CSRF missing/invalid; POST-only logout and flush; anonymous redirect/401 for pages, Inertia partial, JSON and assets; explicit hosts/cookies/no-store headers; loader missing/malformed/non-finite/oversized/symlink/traversal/latest-malformed/no-fallback/sanitized-field/storage-hash omission; fixture parity; stock detail 404/unavailable and API ownership/session isolation.
2. Frontend tests and production build cover login errors, session timestamps/provenance, shortlist filter preserving rank, candidate/watchlist/stock detail rendering, missing/empty/error/unavailable states, logout clearing history behavior, keyboard focus and responsive layout hooks. Use deterministic sanitized fixtures only.
3. Docker Compose proof: build release image, start Postgres + web cleanly on localhost, run migrations, provision owner via stdin prompt, sign in and fetch protected page/JSON, inspect rendered browser screenshots wide/narrow with system Chrome/Playwright, restart services and verify retained session/user still works after restart, logout invalidates access, and verify no provider/broker/network call paths are invoked.
4. Static/security: Python format/lint/type/tests for web package, frontend type/lint/test/build, `git diff --check`, file modes `0644`, no-secret/private-path scan, dependency lockfiles, no engine wheel/source changes beyond CI/test integration, fresh independent functional/domain and security/privacy/provenance exact-candidate reviews, hosted Quality CI integration, exact-tree main CI, private OCI publication/verification and closeout docs. Preserve `#561`, G09 `#332`, V5 `#560` OPEN and PR `#577` untouched.

## Non-goals

- No Phase 7B–7F daily workspace, watchlist editing, reports/timeline, data coverage, controlled jobs/Redis worker, private portfolio quantities, paper/backtest execution/dashboard, monitoring/alerts or AI intelligence.
- No live provider requests, credential collection, market-data writes, broker/order/GTT/ledger operations, scheduled timer changes, engine strategy/policy/baseline changes, or promotion/trading claim.
