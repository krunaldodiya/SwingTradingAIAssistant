# Default Rank-First daily paper reporting

**17 December 2026 IST · Research CLI**

The default Nifty 500 paper report uses one native Rank-First ranking and rotates one of four sleeves at every verified trading close. It reads the completed scan and dated EQ roster, checks the pinned closing archive and adjusted history, and seals the ranked watchlist. The same score pass supplies the complete ordered eligible pool with symbol, ISIN, industry and score. A separate shortlist carries up to ten names under the existing industry cap. A shortlist position carries no purchase authority.

The ranked watchlist is stored under `paper-observations-v1/rank-first-daily/ranked-watchlists/` in the dedicated data root. Morning reporting reads the original watchlist and receipt, checks the dated identities, archived closing prices and verified pre-open session, and displays the same pool and shortlist without rescoring. With custody, morning also verifies the evening reservation and the same inception and intervening no-order receipts. Missing custody can still yield a watchlist. It cannot yield or confirm a paper limit.

## Commands

From the project root, set the dates to the actual eligible IST close and following verified trading session. Each command emits JSON.

```sh
runner=research/rotation_challenger/portfolio_research.py
data="$HOME/SwingTradingAIAssistantData"
PYTHONPATH=.:src .venv/bin/python "$runner" --paper-evening "$data" YYYY-MM-DD
PYTHONPATH=.:src .venv/bin/python "$runner" --paper-morning "$data" YYYY-MM-DD
```

- Use `--paper-inception` in place of the evening command to explicitly start a new research account on a future verified close, earliest 18 December 2026. It opens four ₹2.5 lakh all-cash sleeves and seals the first daily custody assessment. With a previously sealed ranking on the same valid close, it reuses that ranking. It never imports old cash, holdings, or performance.
- Use `--paper-evening-forward` to request the optional bounded calendar plan when daily custody exists. It can use the existing December forward verifier on supported immediately adjacent dates. If the next trading session crosses an unsupported gap, including a normal weekend, it leaves the opening unplanned. The actual morning requires affirmative evidence for the intervening closures and the opening. Morning cannot add a limit absent from the evening.
- Use `--paper-confirm-no-orders` to retain a no-order pre-open confirmation for future cash continuity. It requires a matching evening custody record and zero confirmed limits. `--paper-morning` remains the read-only projection for a ranking without custody.
- Use `--paper-five-session-evening` or `--paper-five-session-morning` explicitly for the historical five-session control. Its receipt location and prior decisions are preserved. The existing `--paper-native-daily-*` commands remain the earlier isolated replay interface using its original retained watch source.

## Evidence and limits

A read-only replay of the 17 December inputs produced **154 scored names and the same ten-name shortlist** as the original retained watchlist. The full ordered pool digest was `f70dd21a27cc7d027172f5a6bd5fcfafc752f0db241163147f39c5043fe941e7`. The default CLI rejected a request to create a daily record for that historical close. All 149 retained paper receipt files matched their original hashes after the check.

Synthetic checks cover a single score pass, the industry cap, fresh inception, Friday-to-Monday pairing without a forward plan, morning reuse, missing archive or calendar evidence, and receipt replacement. Production forward readiness still depends on authoritative pre-open evidence. The retained corporate-action source authenticates its returned rows but cannot certify complete coverage. This limits real reports to watchlists and no-order confirmations. The workflow supports verified no-order cash carry. It stops if the book would require unsupported custody or fill reconciliation. Reporting here authorizes no execution or strategy promotion.

## Supplemental daily reporting · retired 25 December 2026 IST

The scheduled wrappers no longer accept `SWING_DAILY_PAPER`; both reject any
nonempty/nonzero value with exit `78` and write no legacy projection or
placeholder. The 17 December watchlist/forward behavior recorded above is
superseded for scheduled operation by the read-only owner-attested Rotation-4
readiness review of the verified private ledger (`docs/prd/2026-12-25-daily-scan-rotation4-review.md`).
The manual research CLI commands on this page remain available for research
replay and tests; the scheduled job no longer calls them, no longer writes
`rank-first-evening`/`rank-first-morning`/`rank-first-simulation-*` files and
never turns the sealed ranked watchlist into paper custody. Existing retained
legacy files are read-only history; `broker_now` ignores retired legacy evening
placeholders. The dedicated seal helper writes only the ranked watchlist.

## Failed retries · superseded 25 December 2026 IST

The 17 December retry behavior recorded above is retired for scheduled jobs.
The scheduled review removes any earlier same-date `rotation4-review-*` and
`rotation4-ranking-*` pointer before a retry, publishes a new pointer only
after the read-only review and strict checker pass, and writes no BLOCKED/null
placeholder on failure. Manual research commands keep their own immutable
receipts; the historical runner checks for those commands are unchanged except
for the retired scheduled wrapper.

## Timely calendar evidence · 17 December 2026 IST

The optional [preflight service](../../scripts/systemd/swing-calendar-preopen.service) and [weekday timer](../../scripts/systemd/swing-calendar-preopen.timer) are templates only. They require the same repository path substitution as the other units. Their sole job is to retain the current official schedule at 08:15 IST using the existing acquisition adapter and dedicated data root. The offline 08:30 brief stays independent. There is no second price scan, custody initialization or broker order. Missed timer events do not trigger a late catch-up. The weekday schedule alone cannot cover a special weekend session.

The [calendar command](../../scripts/retain_current_calendar.py) with `--preopen-only` accepts one explicit closure or one session before its actual opening. It checks the acquisition and retention times. A retention crossing the open may have persisted an archive, but returns failure without a success receipt. Never use that failure as pre-open proof. The reader must independently check the session, conflicting records, freshness and its own observation time. A calendar does not certify corporate-action coverage.

Before installation, verify a real prospective IST capture, service permissions, matching storage roots and the next morning projection from an immutable ranked evening. Block promotion until the applicable PRD controls pass. Templates were syntax checked with the local checkout substituted. No timer was installed.

## Public checks before portfolio assessment

Both watchlist projections now show each selected symbol, its dated identifier, decision close and action coverage. The evening check uses evidence available at the sealed ranking time. The pre-open projection reuses the same identities and closing prices and checks event coverage again for the confirmed session. No broker login or second ranking is involved.

In watchlist mode, portfolio_checked is false. Null shares, cash reserved and purchase count indicate that sizing never ran. Zero observed purchases counts recorded activity only. A verified close or absence of a notice cannot establish account eligibility. Keep the separate portfolio assessment and timely session evidence requirements.

The [paired audit](delivery_watchlist_audit.py) reproduces both public projections and permits the original December 18 evening receipt to omit this new section. All ten closes in that receipt were independently verified without changing the saved file. The first natural paired run remains outstanding. Keep prior simulator receipts pinned to their original sources.
