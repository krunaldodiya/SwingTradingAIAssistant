# Archived frozen-cohort backtest with verified corporate actions

For the latest figures, annual instrument counts and acceptance decision, see the [consolidated 2015–2026 audit](CURRENT_BACKTEST_AUDIT.md). This document preserves the earlier frozen-cohort research results.

This report supersedes the raw-only results for V3, V4, Fast, Defensive, Breadth and buffered Breadth. The old raw accounts remain comparison evidence. All results are retrospective research over 1 January 2015 to 14 December 2026. The comparison uses 2,960 scored sessions, two October 2026 constituent snapshots, and the identical per-name raw Bhavcopy histories on both sides of each action comparison. The six models run at ₹10 lakh and ₹25 lakh, with 25, 50 and 100 bps modeled round-trip costs. V3 remains the scheduled Nifty 200 reference.

## Frozen-cohort results

No corrected account reached the 15% fallback CAGR at any cost or starting balance. At 25 bps, the best Nifty 200 CAGR was Fast at 13.28% with −36.04% drawdown. The best Nifty 500 CAGR was buffered Breadth at 13.17% with −26.79% drawdown. Both exceed the drawdown ceiling. The 25–30% objective remains unproven.

| Universe | Profile | Capital | Net CAGR % | Win % | Max DD % | Mean invested % | Closed episodes |
|---|---|---:|---:|---:|---:|---:|---:|
| Nifty 200 | V3 | ₹10L | 5.56 | 38.70 | -51.27 | 69.2 | 863 |
| Nifty 200 | V3 | ₹25L | 5.71 | 38.26 | -50.90 | 69.1 | 860 |
| Nifty 200 | V4 | ₹10L | 4.38 | 38.64 | -38.35 | 61.8 | 748 |
| Nifty 200 | V4 | ₹25L | 4.69 | 39.12 | -38.09 | 61.8 | 749 |
| Nifty 200 | Fast | ₹10L | 13.28 | 45.39 | -36.04 | 68.8 | 716 |
| Nifty 200 | Fast | ₹25L | 13.01 | 45.53 | -36.23 | 68.9 | 727 |
| Nifty 200 | Defensive | ₹10L | 8.01 | 53.97 | -15.04 | 37.4 | 604 |
| Nifty 200 | Defensive | ₹25L | 8.02 | 53.92 | -15.89 | 38.8 | 612 |
| Nifty 200 | Breadth | ₹10L | 12.84 | 52.32 | -24.60 | 64.0 | 581 |
| Nifty 200 | Breadth | ₹25L | 12.88 | 52.29 | -24.21 | 64.5 | 589 |
| Nifty 200 | Buffered Breadth | ₹10L | 12.89 | 51.97 | -24.48 | 64.7 | 583 |
| Nifty 200 | Buffered Breadth | ₹25L | 12.92 | 51.94 | -24.63 | 65.2 | 593 |
| Nifty 500 | V3 | ₹10L | 9.22 | 38.90 | -31.37 | 69.4 | 851 |
| Nifty 500 | V3 | ₹25L | 9.24 | 38.99 | -31.18 | 69.3 | 854 |
| Nifty 500 | V4 | ₹10L | 6.54 | 38.14 | -47.07 | 61.6 | 784 |
| Nifty 500 | V4 | ₹25L | 6.24 | 38.24 | -48.06 | 61.7 | 782 |
| Nifty 500 | Fast | ₹10L | 11.50 | 45.54 | -30.61 | 66.5 | 784 |
| Nifty 500 | Fast | ₹25L | 11.35 | 45.67 | -30.78 | 66.5 | 786 |
| Nifty 500 | Defensive | ₹10L | 9.21 | 51.22 | -14.18 | 37.7 | 740 |
| Nifty 500 | Defensive | ₹25L | 9.24 | 51.07 | -14.53 | 38.7 | 746 |
| Nifty 500 | Breadth | ₹10L | 12.94 | 51.73 | -26.53 | 61.8 | 694 |
| Nifty 500 | Breadth | ₹25L | 12.94 | 51.51 | -26.73 | 62.3 | 695 |
| Nifty 500 | Buffered Breadth | ₹10L | 13.14 | 51.15 | -26.70 | 62.4 | 696 |
| Nifty 500 | Buffered Breadth | ₹25L | 13.17 | 51.08 | -26.79 | 62.8 | 693 |

The table is the 25 bps scenario. [Exact results for all costs](action_matrix.json) retain raw comparisons, matched V3/V4 gates, the separate buffered-versus-Breadth gate, annual returns, regime returns, downside, recovery, turnover, exposure and fee totals. [Monthly returns, holdings and new entries](action_matrix_monthly.csv) include the partial December 2026 month.

## Unbooked entitlements at ₹10 lakh and 25 bps

| Universe | Profile | Held share-action events | Held unresolved non-dividend events | Pre-ex dividend holdings | Indicated gross dividend ₹ | Event stress CAGR change, pp |
|---|---|---:|---:|---:|---:|---:|
| Nifty 200 | V3 | 5 | 3 | 99 | 70,340 | +0.98 |
| Nifty 200 | V4 | 3 | 3 | 90 | 75,353 | +1.18 |
| Nifty 200 | Fast | 9 | 16 | 219 | 67,009 | +3.74 |
| Nifty 200 | Defensive | 6 | 13 | 216 | 29,307 | +1.24 |
| Nifty 200 | Breadth | 5 | 13 | 209 | 59,963 | +2.16 |
| Nifty 200 | Buffered Breadth | 5 | 13 | 209 | 60,527 | +2.20 |
| Nifty 500 | V3 | 3 | 3 | 101 | 91,011 | +0.95 |
| Nifty 500 | V4 | 3 | 3 | 101 | 73,093 | +1.62 |
| Nifty 500 | Fast | 7 | 21 | 196 | 59,367 | +5.19 |
| Nifty 500 | Defensive | 7 | 19 | 217 | 31,364 | +1.56 |
| Nifty 500 | Breadth | 7 | 17 | 206 | 60,339 | +2.68 |
| Nifty 500 | Buffered Breadth | 7 | 17 | 205 | 60,863 | +2.74 |

The largest absolute CAGR sensitivity among all balances and costs was 5.19 points. These price stress figures are not cash entitlements and were excluded from the current results. The gross dividend column only sums held events with determinate amounts, so it does not cover every pre-ex-date holding. No amount was credited.

All 144 accounts reconciled daily and at the terminal mark. Seventy-two comparable earlier account results reproduced to numerical tolerance, including six prior action-aware Breadth results. Raw opening prices, bar bounds and action cancellations were checked on every fill. The 28 focused tests passed and the 10,368 monthly result rows matched the expected account count. [Fill ledger](action_matrix_fills.csv).

## Annual new instrument positions

Counts are instrument-level flat-to-long episodes. Adds to existing positions and same-open sleeve transfers do not create entries. The same instrument can enter again after a full exit. These are opened positions, which can include episodes still open on the cutoff. The 2026 row covers sessions through 14 December.

| Breadth year at ₹10 lakh and 25 bps | Nifty 200 | Nifty 500 | Change |
|---|---:|---:|---:|
| 2015 | 48 | 54 | +6 |
| 2016 | 48 | 58 | +10 |
| 2017 | 41 | 56 | +15 |
| 2018 | 43 | 63 | +20 |
| 2019 | 64 | 62 | -2 |
| 2020 | 47 | 57 | +10 |
| 2021 | 55 | 53 | -2 |
| 2022 | 57 | 65 | +8 |
| 2023 | 46 | 62 | +16 |
| 2024 | 36 | 62 | +26 |
| 2025 | 64 | 60 | -4 |
| 2026 (partial) | 46 | 55 | +9 |

| Profile at ₹10 lakh and 25 bps | Nifty 200 total | Nifty 500 total | Years up | Years down | Years tied |
|---|---:|---:|---:|---:|---:|
| V3 | 871 | 858 | 4 | 7 | 1 |
| V4 | 756 | 790 | 5 | 6 | 1 |
| Fast | 731 | 797 | 9 | 3 | 0 |
| Defensive | 617 | 754 | 11 | 1 | 0 |
| Breadth | 595 | 707 | 9 | 3 | 0 |
| Buffered Breadth | 597 | 709 | 9 | 3 | 0 |

The [annual trade CSV](action_matrix_annual_trades.csv) contains all six profiles at both capital levels and all three cost settings.

## Accounting and evidence

The integrated Bhavcopy reader validates raw archive bytes against the previous paired experiment. The strict action path requires matching ISIN, retained revisions that agree, and adjacent raw marks. Before the affected opening session, it multiplies held shares, maintains rupee basis, and cancels the pre-existing orders for that symbol. Rotation can replace them only through its next regular review. V3 and V4 rescale stop and target prices, suppress the action-session exit, and recompute their close decision on the new units. Prior closes drive sizing. Raw prints drive orders, fills, and marks. The adjusted series is used only for indicators, normalized forward on the verified event date. The raw price floor still applies.

The two samples admit 196 of 200 and 475 of 501 listed names. These are fixed survivor samples with coverage-based exclusions. No new prices were downloaded. Cash and positions reconcile to daily liquidation NAV within ₹0.01, and terminal instrument-level accounting reconciles across sleeves. Closed-position win rate includes simulated entry and exit costs and excludes still-open positions. All modeled open fills are checked against raw opening prices and intraday fills against the raw bar range.

The retained annual NSE notices contain ex-dates and, for some events, rupee amounts and record dates. They supply no verified payment date. The runner counts pre-ex-date shares and reports a gross indicated dividend amount only for unambiguous per-share terms, a record date on or after ex-date, an exact ISIN and agreeing revisions. It books zero dividend cash and does not count the gross estimate in NAV or win rates. Holdings exposed to unresolved non-dividend events are listed by symbol and day with prior quantity, prior market value and observed event-date price contribution. The fixed-fill stress removes that price contribution from daily returns. This scenario has no entitlement settlement model and can remove ordinary price moves. Bonus availability after ex-date, fractional claims, rights, reorganizations, tax and historical announcement timing remain unverified.

## PRD audit

| Requirement | Evidence and remaining work |
|---|---|
| D1 · History | Complete paired scored session grid plus 244 archive warm-up sessions. Coverage only for the admitted frozen cohorts. |
| D2 · Membership and identity | Exact ISIN raw joins and audited exclusions. Historical index membership, dated sector changes and every issuer transition remain unverified. |
| D3 · Eligibility | Same retained grid, price histories, raw price floor and modeled liquidity gates within each comparison. No certified historical membership, circuit, suspension or liquidity parity. |
| D4 · Prices and actions | Raw executable bars, causally normalized features, whole-share events, separate dividend and material-event exposure evidence. Settlement, missing entitlements and all anomaly reconciliations remain open. |
| D5 · Admission | Exploratory coverage available. Published thresholds for admissible historical membership and held entitlements are unmet. |
| E1 · Clock and sizing | Prior close, whole-share sizing, cash reservations and next-session entries. One additional session delay and contemporaneous publication evidence remain open. |
| E2 · Fill and exit | Raw-price and event-day checks, adverse ordering for ambiguous stop/target bars, no same-open sale reuse for new entries. The model lacks dated settlement, participation caps on actual orders, locking, partial fills and reliable suspension/bonus settlement. |
| E3 · Costs | Matched 25, 50 and 100 bps modeled costs. Calibrated all-in friction, tax and the proposed 35 bps sensitivity remain open. |
| E4 · Wealth | Daily reconstruction and terminal wealth check within ₹0.01. Pending entitlements with unknown value are excluded from reported NAV. |
| R1 · Controls | Frozen V3/V4 on both cohorts and balances. A comparable investable total-return benchmark, equal weight and cash reference are outside this matrix. |
| R2 · Structure | Fast, Defensive, Breadth and buffered Breadth use fixed prior rules. No optimization or novel parameter trials in this matrix. |
| R3 · Aggregate risk | Cash-only sleeves, industry caps by sleeve and portfolio risk statistics. Aggregate issuer/sector caps, heat, correlation and gap-shock tests remain open. |
| R4 · Regimes | Common prior-close rally, sideways and bear labels, annual returns, recovery and downside metrics. The expanded regime attribution and independent regime tests remain open. |
| R5 · Sector | Snapshot industry caps apply. The earlier static ranking experiment does not establish historical sector strength. |
| R6 · Signal gates | Earlier funnel evidence is retained. This action study does not rerun exhaustive gate or forward-quality ablations. |
| A1 · Reference reproduction | Compare the raw arms against retained paired and capital baselines. The corrected arms supersede only historical action handling. |
| A2 · Temporal event cases | Fixtures exercise ex-date timing, unchanged prior feature input, canceled orders, rescaled stops and conflicting notice revisions. Full dated membership, settlement and revision replay remain open. |
| A3 · Missing evidence | Session and input digests checked. Unresolved held-event exposure remains visible and blocks admission. |
| A4 · Fill, sizing and accounting | Focused tests and all-account reconciliation. Actual liquidity locks, partial executions and settlement remain open. |
| A5–A7 · Daily parity and outcome cases | Earlier shared-workflow evidence remains separate. This experiment validates neither all three operating paths nor realized forward outcomes. |
| A8 · Chronological validation | Walk-forward remains deferred. |
| A9 · Decision gates | Return bands, the one-point tie rule and absolute 25% drawdown ceiling applied to exact metrics. |
| A10 · Reproducibility | Existing offline command, source and input hashes, fill and monthly ledgers. No timer execution or promotion is part of the matrix. |
| M0–M3 · Review, evidence, replay, evaluation | Approved scope and current comparative evidence are recorded. Data admission, operational parity and walk-forward remain outstanding. |
| M4–M5 · Forward observation and release | No claim of forward or promotion evidence. |

Reproduce from the project environment with `PYTHONPATH=research/rotation_challenger:. .venv/bin/python research/rotation_challenger/portfolio_research.py <retained-data-root> --action-matrix`. See the [paired input manifest](universe_sources.json) and the prior [Breadth reconciliation](BREADTH_RECONCILIATION.md).
