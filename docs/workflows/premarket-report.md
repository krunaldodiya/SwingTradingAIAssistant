# Scheduled premarket report

The Python command and user timer operate independently of any UI.
On weekdays at 08:30 IST the wrapper projects the latest completed session as
a factual retained-evidence brief and records skipped exchange holidays. The
legacy Rank-First morning paper projection is retired: the wrapper no longer
writes `rank-first-morning` or `rank-first-simulation-*` files and rejects the
retired `SWING_DAILY_PAPER` setting with exit `78`. Scheduled quantities come
only from the after-close owner-attested Rotation-4 readiness review (see the
[automated scan workflow](automated-nifty100-scan.md)). The
[operator guide](../agent-usage.md) covers evidence. Check installed units with
`scripts/install_research_schedule.sh --check` and
`scripts/install_research_schedule.sh --status`. The installer owns these
templates. Refresh installed units with
`scripts/install_research_schedule.sh --refresh`, which atomically replaces
rendered unit files and runs only `daemon-reload`/status without enabling or
starting timers; the full installer remains the explicit enable path.

New briefs and logs use `daily-scan/premarket/premarket-YYYY-MM-DD.json`
and `daily-scan/premarket/premarket.log` under the configured storage root.
Existing files in the previous `daily-scan/desktop/` directory stay untouched.
Update custom readers to the new path. The optional watchlist remains at
`${XDG_CONFIG_HOME:-$HOME/.config}/swing-research/watchlist.json`.
Override the directory with `SWING_RESEARCH_CONFIG_DIR`. Previously installed
units using `SWING_DESKTOP_CONFIG_DIR` keep working as a fallback.

Use the following format for new watchlists. Existing `desktop-watchlist@v1`
files retain the same strict validation. Watchlists never change the scan universe.

```json
{"schema":"research-watchlist@v1","symbols":["TCS"]}
```

The wrapper validates the local environment and waits for the storage lease
within its configured budget. Inspect the private log for blocked or skipped
results. Do not substitute a previous report for a failed refresh. Keep files
owner-only and outside Git. No broker access or orders are needed.

## Research-default freshness (#667)

`research-default-YYYY-MM-DD.json` is evaluated separately from the factual
brief. The expected session is the last completed trading session from the
retained NSE calendar (weekends and exchange holidays do not create a missing
session); the actual session and both required profiles
(`GATE_RANK_NOVOL_PLUS_RETAIN` / `NOVOL25_RETAIN` and `BASELINE_R4`) are
reported independently. `status`/`freshness_state` distinguish current output
from `HISTORICAL_ONLY`/`STALE`, `PARTIAL`, `MISMATCHED`, and `NOT_COMPUTED`
failed or missing runs. Historical/reference profiles have
`current_eligibility: false`; a missing profile is never filled from another
profile, session, or legacy artifact. A `PARTIAL` run keeps only diagnostic
profile data (and a verified decision session when independently established)
while every profile remains non-current and `current_eligibility: false`; it is
never upgraded to current on reread. An invalid current brief overrides any
artifact with `MISMATCHED` and resets every profile status to `UNAVAILABLE`
with eligibility false. The wrapper removes an earlier
same-date output on a real retry, records an actionable failed state when
preflight or helper execution fails while preserving the original exit code,
and alerts once per distinct active failure with recovery clearing recorded in
`daily-scan/premarket/freshness-alert-state.json` and
`freshness-alerts.log`. Damaged alert state is never silently reset. Calendar
resolution uses only digest-verified retained NSE schedules, honors conflicts
and the session date cutoff, and never uses an older brief for the expected
date; the current brief's schema/status/session are validated separately.
