# Phase 7 — Private swing research web app

**Owner decision · 23 December 2026; implementation status synchronized 2026-12-30 IST against `main` `4977e095`.**
[Roadmap](../roadmap.md#delivery-roadmap) · [Web epic](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/457) · [Ten-milestone status](2026-12-29-beyond-16pct-cagr-roadmap-prd.md#current-ten-milestone-status-and-acceptance-checks).
This is the sole interactive product UI direction and supersedes plans 89 and 90. CLI, MCP and scheduled research remain supported. Retiring the previous client does not complete any web slice. The local-only Phase 7A–7F app is implemented on `main` (see the ordered-slice delivery note below); it is not a hosted/public service, and local engine execution stays disabled (`SWING_WEB_LOCAL_BACKTEST_ENABLED=false`) pending the Docker worker packaging/benchmark gate under [#637](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/637).

## User outcome

After signing in, the owner can answer “What changed since the last close, what evidence supports it, and what still needs my attention?” Start with the most recent verified research session, a ranked list and an evidence panel. Show request time, exchange session, ranking cutoff and price time separately in IST. Never silently substitute yesterday’s results when a newer scan failed. Label research, historical simulation, paper activity and private account review separately.

## Architecture and boundaries

- Use the long-term investment platform as a design and deployment reference only. Its Django session views, Inertia responses, React frontend and Compose workflow illustrate the pattern. Keep code, accounts, cookies, credentials, databases, storage, Compose project name, ports and business rules independent. No cross-project imports or shared login.
- Python Django serves authenticated Inertia pages and narrowly scoped JSON endpoints. React with Vite and Tailwind CSS presents engine results. Use server-side routes, forms and validation. Keep all prices, rankings, quantities, fees and risk calculations in the existing versioned Python services. Test browser results against retained CLI fixtures.
- Dockerize the app. Provide a Dockerfile, Docker Compose, a locked frontend build and reproducible Python environment, migrations, static assets and documented startup, provisioning, restart, backup and shutdown. Serve built assets without a development server in release mode. Use PostgreSQL for users, settings and job references. Add a Redis-backed worker when jobs ship. Keep web dependencies isolated from engine packaging, timers and the existing OCI release.
- Bind locally by default. Keep databases and queues internal. Run with least privilege, inject secrets at runtime, mount only approved research inputs read-only, separate generated results by owner and never mount the Docker socket, broker credentials or an entire private data root. No arbitrary shell, paths or remote URLs from a browser. The first slice needs no live provider.

## Simple authentication is required from the first page

1. Use Django built-in users, password hashing and server-side sessions. Provision the initial owner via a documented management command inside Compose. No default passwords, public registration or social login dependency. Login accepts username or an unambiguous email and password. Reject ambiguous email matches. Only login and necessary public static assets are anonymous.
2. Require authentication by default, including direct links, Inertia partial requests, JSON, exports, private files and job status. Redirect anonymous page visits to login with a validated same-origin return path. JSON returns 401 without data. Check ownership on each object and download. A signed-in user cannot read another account's results by guessing IDs.
3. Validate CSRF on login, logout and writes. Rotate sessions on login. Logout is POST-only and invalidates the session. Use HttpOnly and SameSite session cookies, Secure cookies under HTTPS, explicit hosts, generic failure messages, throttling and private no-store responses. Clear sensitive page state on logout or expiry, including Inertia history. Do not log passwords, tokens, private payloads or broker records.
4. Test anonymous access, valid/invalid credentials, unsafe redirects, CSRF failures, logout, expiry, disabled accounts, cross-user access and browser back after logout. Verify protected content never appears in initial props, history or public assets. Login grants no trading permission.

## Design acceptance

For every UI slice use Anthropic’s `frontend-design` skill (reference installation `~/.agents/skills/frontend-design/SKILL.md`). Record the user task, typography, spacing, color tokens and a wireframe. Critique against realistic swing data before building. Run the production frontend build, inspect screenshots on wide and narrow screens and resolve issues before acceptance.

Prioritize the decision table over decorative cards. Align rupees and percentages with tabular digits, mark gains and losses with signs and text, preserve rank while filtering, and provide keyboard navigation, visible focus, accessible labels and chart alternatives. Test loading, empty, blocked, stale, unavailable, error and long-symbol states. Explain unavailable quantities beside the affected rows. Never render missing data as zero. Use sanitized fixtures for screenshots.

## Ordered slices and completion evidence

| Slice | Operator outcome and proof |
|---|---|
| 7A — Sign in and browse | Start Compose cleanly, provision the owner, sign in and browse a retained session, shortlist, stock detail and provenance. Verify fixture parity, no broker/provider requests, restart persistence, logout and all access tests. |
| 7B — Daily workspace | Browse premarket and close reports, past sessions, company history, watchlists, filterable comparisons, timeline and exports. Verify watchlist edits cannot change scan eligibility. Show evidence gaps and timer status without installing jobs. |
| 7C — Data and jobs | Expose retained coverage and queries first. Separately allowlist scan, custom research and download operations with impact preview, explicit confirmation for provider effects, bounded parameters, duplicate protection, progress, cancellation, error recovery and audit logs. Prove a repeated request cannot start a second job. |
| 7D — Portfolio | Display authorized read-only holdings, allocation, P&L, risk, commitments and per-stock blockers only after Phase 1 gates. Compare to the same private report, keep manual holdings distinct and withhold unverified quantities. No order submission or GTT changes. |
| 7E — Evaluation | Implement the [backtesting dashboard](2026-12-16-web-backtesting-dashboard-prd.md) and separate paper views. Verify matching engine outputs, reproducibility, cost assumptions and partial periods. |
| 7F — Intelligence | Display dated evidence, alternative explanations, alerts and monitoring results only as Phases 4–5 qualify them. Mark missing capabilities unavailable. No promotion from the UI. |

Each slice requires a reviewed PR, appropriate hosted checks and operator instructions before being marked delivered. External G09 qualification is separate. Phase 6 never implicitly enables execution in this app.

**Delivery state (2026-12-30):** local-only Phase 7A delivered in PR #617; 7B in PR #620 (with hardening in PR #625); 7C-1 in PR #627; 7C-2 jobs/worker in PR #628; 7D–7F portfolio/evaluation/intelligence in PR #629; simulator UI/canonical reports in PR #641 via #649; isolated local-engine worker/validated envelope in PR #658. The default execution mode remains `SANDBOXED_FIXTURE`; `LOCAL_ENGINE` is wired but disabled by default and its live host benchmark exposed interpreter/dependency, stdout-envelope and latency/RSS blockers still open under [#637](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/637). See the [ten-milestone status](2026-12-29-beyond-16pct-cagr-roadmap-prd.md#current-ten-milestone-status-and-acceptance-checks).
