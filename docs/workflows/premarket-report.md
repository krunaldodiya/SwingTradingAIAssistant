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
