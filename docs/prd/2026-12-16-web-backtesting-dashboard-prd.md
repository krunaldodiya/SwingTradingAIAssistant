# Swing research web backtester

**Phase 7E requirements · UI and canonical fixture/replay delivered; live local-worker execution disabled.** The [web app PRD](2026-12-23-swing-web-app.md) governs authentication, deployment, navigation and design; the [ten-milestone status](2026-12-29-beyond-16pct-cagr-roadmap-prd.md#current-ten-milestone-status-and-acceptance-checks) records current status. Custom dates/capital/profiles and the canonical `backtest-performance@v1` metric views are implemented on `main` (PRs #641/#649/#658), while end-to-end `LOCAL_ENGINE` execution remains disabled (`SWING_WEB_LOCAL_BACKTEST_ENABLED=false`) pending Docker worker packaging/verification and benchmark gates under [#637](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/637). The original simulation requirements follow.

## User outcome

An authenticated owner can run a historical simulation in a browser, inspect the results and trades, and reopen the exact report later. The same inputs must give the same decisions as the existing command-line engine. No broker connections or orders.

## Architecture

Use the long-term platform as a reference only. Its frontend uses Inertia with React, Vite and Tailwind. Django serves its pages and JSON endpoints. No Next.js dependency was found in that checkout.

Provide Docker Compose support for local development with separate web, frontend, worker, PostgreSQL and Redis services. Mount the approved market data read-only and keep job output separate. Verify startup, restart recovery and shutdown without affecting scheduled scans.

Proposed swing implementation lives alongside the existing engine in this repository. Django handles access, forms, job submission and retrieval. React presents results. A worker calls the existing Python engine. PostgreSQL stores job and result references. Redis can queue work. Keep dependencies isolated from scheduled commands. Do not modify the long-term platform, research timers or active strategy.

The engine alone owns data validation, historical membership, corporate actions, signal generation, allocation, execution, fees, performance metrics and benchmark calculations. Never duplicate calculations in the browser or Django. Add any missing measures to the engine first.

## First backtesting release

1. Select inclusive exchange dates, one registered profile, positive starting cash in rupees and modeled round-trip cost. Default to Nifty 500. Include ₹10 lakh and ₹25 lakh presets. Show explicit profile versions, research labels and supported history. Exclude V5.
2. Show effective sessions and indicator warm-up separately. Start with cash, no inherited positions. Preserve the engine's review calendar. Reject unsupported ranges and missing required evidence with actionable explanations. Never silently shorten the requested evaluation.
3. Run Backtest queues a job. Show queued, running, completed, failed and cancelled states. Refreshing the page must recover the existing run. Prevent duplicate submissions. Isolate all simulations from the paper account.
4. Show net return, CAGR, win rate, trade counts, profit factor, winning and losing streaks, maximum drawdown, recovery time, fees, turnover, invested capital and benchmark returns. Include equity and drawdown charts, monthly and annual returns with partial periods marked, and regime breakdowns.
5. Show a searchable trade ledger with symbol, dates, prices, quantities, fees, net profit or loss, holding duration and entry and exit reasons. Link fills to positions. Separate open holdings and unfilled signals. Expose missing details as unavailable. Offer CSV export.
6. Save immutable runs. Compare only matching windows, initial conditions, data versions and cost settings unless the user explicitly chooses a labeled sensitivity comparison.

## Evidence and acceptance

- Bind each report to its engine revision, profile configuration, input fingerprints, calendar, actual sessions, capital, costs and accounting policy. Retain the engine's equity series, fills, closed positions, open holdings and exclusions. Keep historical reports available after upgrades.
- Count one closed trade per instrument from first purchase until fully sold. Keep partial sales within that trade. Define streaks in the engine with deterministic ordering for simultaneous closures and explicit treatment of flat results.
- Reproduce a matched Rank-first run and both control runs against the command-line engine. Compare ordered fills, fees, cash and ending equity to the paisa, and unrounded metrics before display. Any discrepancy blocks publication.
- Verify holiday boundaries, insufficient history, splits, empty trades, open positions, job failure, cancellation, duplicate requests, unauthorized access and restart recovery. A missing metric must never appear as zero.
- Keep backtest, walk-forward and paper results visibly separate. No automated portfolio management, live execution, or strategy promotion in this scope.
