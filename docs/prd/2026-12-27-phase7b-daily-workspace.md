# Phase 7B — Daily workspace, watchlists, comparisons, reports and exports

27 December 2026 IST · Status: **delivered & hardened** under web epic [#457](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/457) (initial delivery PR #620 merged as `353ab3d2`; automated-review hardening for full POSIX/Windows path & key redaction, non-finite JSON overflow rejection, and company-history truncation notice landed in the Phase 7B closeout PR; latest successful OCI publication before closeout was Phase 7A `sha256:6475fabf3120452f1b1db98efb038cdd60651cfe1d8e8b12d789464e2ae6b274`, and exact-main OCI refresh remains tracked with CI/release state)

Governing context: [roadmap](../roadmap.md), [Phase 7 web app PRD](2026-12-23-swing-web-app.md), [Phase 7A PRD](2026-12-27-phase7a-authenticated-research-browser.md) and the `frontend-design` skill.

## Outcome

Turn the authenticated single-session Phase 7A browser into a daily research workspace where the owner can:

1. Browse **all retained past sessions** on a chronological timeline (explicitly surfacing malformed or missing sessions without silent fallback).
2. Read **premarket and close reports** attached to a session as escaped structured/text views (no raw HTML injection).
3. Track **company history** across retained sessions (appearances, ranks, prices, decisions, gaps).
4. **Compare any two sessions** side-by-side (entered, dropped, rank deltas, industry shifts) while preserving original engine ranks.
5. Manage **personal owner watchlists** in PostgreSQL — strictly isolated so watchlist edits never mutate `SWING_WEB_RESEARCH_DIR`, engine code, or scan eligibility.
6. Download safe **CSV/JSON exports** (authenticated, owner-checked, formula-injection neutralized, `no-store`).
7. Inspect **evidence gaps and read-only timer status** without calling `systemctl`, installing timers, or running jobs.

## Design plan (`frontend-design`, two-pass check)

- **Subject & tokens (reusing Phase 7A identity):** editorial research ledger in cool mist `#EEF2EC`, pine `#10231C`, forest `#145C4A`, marigold `#B85312`, rosewood `#A62F4A`, and mineral line `#CAD5CB`; bundled Fraunces (display dates/session headings) + Archivo (body/controls/tabular numeric data). No external fonts, no SaaS card grid, no ALL-CAPS eyebrows, no gratuitous animations.
- **Layout:** left-led thin identity rail extended with compact workspace links (`Latest`, `Sessions`, `Compare`, `Watchlists`, `Status`); wide content ledger with tabular numeric columns aligned right; sticky comparison/evidence panel on desktop, horizontally contained scrollable tables on narrow screens.
- **Revision check against defaults:** avoided turning watchlists/sessions into identical rounded card tiles or adding decorative stat chips; instead each view uses a single ledger table with clear column rules, explicit sign/text gain-loss markers, and active-voice controls (`Save watchlist`, `Add symbol`, `Export CSV`, `Compare sessions`).

```text
WIDE
+-------+---------------------------------------------------------------+
| rail  | Sessions · Compare · Watchlists · Status           [Sign out] |
| Swing | ------------------------------------------------------------- |
| Desk  | Heading (Fraunces) + explicit IST timestamps                  |
|       | Filter / session selector (preserves original engine rank)    |
|       | Single editorial ledger table (tabular right-aligned nums)    |
+-------+---------------------------------------------------------------+
NARROW
[compact nav] -> [heading + timestamps] -> [controls] -> [scroll table]
```

## Architecture and boundaries

- **Zero engine/CLI/OCI coupling:** all changes stay inside `web/` (plus docs/CI if needed). No root `pyproject.toml`, trading engine, broker, provider, scheduler, or OCI image changes.
- **Read-only filesystem contracts (`session_source.py`):**
  - Enumerate only direct, regular, non-symlink `scan-*.json` files in `SWING_WEB_RESEARCH_DIR` (strictly capped count & file size). Malformed entries appear on `/sessions` and `/status` with explicit reason codes (`MALFORMED_RETAINED_SESSION`, `UNSUPPORTED_SCHEMA`, `OVERSIZE_FILE`) — never silently skipped or substituted.
  - Optional sibling reports: `premarket-YYYY-MM-DD.json` and `report-YYYY-MM-DD.md` inside `SWING_WEB_RESEARCH_DIR`, bound strictly to validated session date, non-symlink, size-bounded, sanitized via existing sensitive-key/private-path redaction (`_SENSITIVE_KEY_PARTS`, `_PRIVATE_MARKERS`), rendered as escaped text only (never `dangerouslySetInnerHTML`).
  - Optional read-only timer snapshot: `SWING_WEB_TIMER_STATUS_FILE` (absolute path, non-symlink, bounded JSON with schema `timer-status-snapshot@v1`). Missing or invalid file renders explicit `TIMER_STATUS_UNAVAILABLE` with plain guidance — **never** invokes `systemctl`, `cron`, or shell commands.
- **Database models (`research_browser/models.py`, new migration):**
  - `Watchlist`: `owner` (`ForeignKey(AUTH_USER_MODEL, on_delete=CASCADE)`), `name` (`CharField(max_length=80)`), `notes` (`TextField(blank=True, max_length=500)`), `created_at`, `updated_at`; unique constraint `(owner, name)` case-insensitive.
  - `WatchlistItem`: `watchlist` (`ForeignKey(Watchlist, on_delete=CASCADE)`), `symbol` (`CharField(max_length=32)` validated with `_SYMBOL` regex), `note` (`CharField(max_length=240, blank=True)`), `added_at`; unique constraint `(watchlist, symbol)`.
  - Strict owner isolation on every read/write/delete/export (`404` for another user's watchlist ID — never leak existence).
- **Exports:**
  - `GET /exports/session/<session_id>.csv` and `GET /exports/watchlist/<int:watchlist_id>.csv` (plus `?format=json`).
  - Neutralize CSV formula injection (prefix cells starting with `=`, `+`, `-`, `@`, `\t`, `\r` with `'`), enforce `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `Content-Disposition: attachment; filename="..."` with sanitized basename.
- **Auth & security:** reuse Phase 7A defaults — every new page/API/export requires login (`302` redirect to login for pages, `401` JSON for API/Inertia partial/export), CSRF on all watchlist mutations (`POST`), `encryptHistory: true` on protected Inertia pages, `no-store` headers, zero raw HTML, zero private-path/storage-hash leaks.

## Routes

| Route | Method | Purpose |
|---|---|---|
| `/sessions/` | GET | Past-sessions archive & chronological timeline (valid + malformed entries) |
| `/session/<session_id>/reports/` | GET | Premarket & close report reader for one session |
| `/companies/<symbol>/` | GET | Cross-session appearance, rank, price & decision history |
| `/compare/` | GET | Side-by-side comparison of two sessions (`?a=<id>&b=<id>`) |
| `/watchlists/` | GET, POST | Owner watchlists list and create (`name`, `notes`) |
| `/watchlists/<int:watchlist_id>/` | GET | Single watchlist detail (owner-scoped) |
| `/watchlists/<int:watchlist_id>/items/` | POST | Add validated symbol to watchlist (CSRF, owner-scoped) |
| `/watchlists/<int:watchlist_id>/items/<str:symbol>/delete/` | POST | Remove symbol (POST-only, CSRF, owner-scoped) |
| `/watchlists/<int:watchlist_id>/delete/` | POST | Delete watchlist (POST-only, CSRF, owner-scoped) |
| `/status/` | GET | Evidence gaps & read-only timer status snapshot |
| `/exports/session/<session_id>/` | GET | Safe CSV/JSON session export (`?format=csv\|json`) |
| `/exports/watchlist/<int:watchlist_id>/` | GET | Safe owner-scoped CSV/JSON watchlist export |
| `/api/sessions` | GET | Read-only JSON index of retained sessions |
| `/api/compare` | GET | Read-only JSON comparison (`?a=<id>&b=<id>`) |

## Fixture data & tests-first acceptance

1. Add a second sanitized synthetic retained fixture (`web/fixtures/research/scan-2026-12-23.json` plus matching `premarket-2026-12-24.json` and `report-2026-12-24.md`, all clearly labelled `SANITIZED_SYNTHETIC_FIXTURE`) so timeline, company history, session comparison, and report rendering work out-of-the-box with zero private data.
2. Backend tests (written before code): multi-session enumeration + malformed newest session visible; report missing/malformed/oversize/symlink/HTML-escaped/redacted; company history accuracy; session comparison deltas (new/dropped/moved/preserved ranks); watchlist CRUD, CSRF, duplicate/invalid symbol rejection, strict cross-user 404 isolation, and proof that watchlist edits leave `SWING_WEB_RESEARCH_DIR` and scan eligibility untouched; CSV formula-injection neutralization + `no-store` + auth 401; timer status missing/malformed/valid with zero subprocess calls.
3. Frontend tests & production build: all new pages, active-voice states, keyboard navigation, empty/error/unavailable states, narrow/wide responsive sanity, Vite build + public-asset audit clean.
4. Verification before merge: web pytest + Pyright, frontend lint/typecheck/tests/build, root `ruff`/`git diff --check`, local Compose smoke + wide/narrow screenshots, fresh independent reviews, hosted Quality CI, exact-tree main CI, private OCI receipt, and closeout docs.

## Non-goals

- No Phase 7C jobs/downloads/Redis worker, no live provider calls, no `systemctl` execution, no Phase 7D private broker holdings/quantities, no Phase 7E backtest runner/dashboard, no Phase 7F intelligence/alerts, and no trading or promotion actions.
