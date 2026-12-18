# Drawdown attribution for the capped daily delivery accounts

17 December 2026 IST · Nifty 500 · 1 January 2015 to 14 December 2026 · Historical research

## Scope and accounting

The comparison covers the original daily strategy and the unchanged weak-market
retention rule at the Angel One tariff and at the tariff plus 25 bps round-trip
friction. All four accounts use the same 0.5% participation constraint
and dated EQ price history. Each account's attribution requires a matching
NAV digest, fill digest, and full metrics from the
[capacity comparison](delivery_bear_hold_capacity_v2.json).

The report ranks each account's distinct high-water-mark excursions by
drawdown depth and takes the three largest. Each loss spans the peak close
through its trough close. Recovery means the first close that regains the
peak. Separate strategies may have different peak dates for the same market
decline. The rankings describe historical loss episodes.

Each sleeve keeps its own lots. Existing quantities are carried at the
episode's peak close. Opening sales consume the oldest lots in that sleeve
first. A later buy adds to an existing company if that issuer was held in
any sleeve at the previous close. All buys at the same open use the same
snapshot. A sale of the last old share at that open therefore does not turn
a simultaneous buy into a new company. Buys of a portfolio-flat issuer share
the new-company cohort, including re-openings. The evidence counts first
opening and re-opening issuer-days separately. If identity is insufficient
to assert absence, the buy qualifies only for the unresolved identity cohort.

Issuer binding uses the existing dated ISIN issuer-code lookup. A verified
share-unit adjustment scales lots exactly once. An independently verified
custody transfer changes the security key at the close and preserves the lots.
Market marks use exact EQ closes or the already verified valuation-only
close. Gross contribution is the change in marked inventory plus cash from
completed trades before fees. Actual paid charges are allocated to their lot
cohort. There is no assumed terminal liquidation, no cash from a queued sale,
and no credit for an entitlement absent from the frozen account.

The sleeve-overlap view uses a separate breakdown of the same NAV change by
the issuer's prior-close presence in multiple sleeves. It should not be added
to the purchase-cohort totals. Overlap and reopening figures describe
observed recurrent exposure. The accounting does not estimate the causal
benefit of barring repeat buys or pairing positions across sleeves.

## Verified results

The four capped accounts matched their stored hashes and full metrics. The
independent lot ledger reconciled cash plus marked holdings and the daily
change in NAV to within ₹0.01 on each of the 11,844 account-sessions. All
four accounts had at least three distinct drawdowns. The largest episode
for each matched its previously published peak, trough and depth.

Adds to companies already held were the largest gross drag in **10 of the
12 episodes**. The exceptions were the two weak-market retention accounts'
COVID drawdowns, where positions carried at the peak accounted for the
largest gross loss. Paid fees remained meaningful even in shorter episodes.

| Capped strategy | Extra cost | Peak → trough | Max drawdown | Carried | New companies | Adds | Paid fees | Net loss | Recovered |
|---|---:|---|---:|---:|---:|---:|---:|---:|---|
| Original | 0 bps | 2018-01-23 → 2020-03-23 | 26.81% | -0.80 | -0.13 | -1.27 | -1.16 | -3.36 | 2020-09-14 |
| Original | 0 bps | 2015-08-19 → 2016-06-24 | 26.59% | -0.76 | -0.24 | -1.63 | -0.45 | -3.08 | 2017-05-15 |
| Original | 0 bps | 2024-07-31 → 2025-04-07 | 24.10% | -2.05 | -0.83 | -5.98 | -0.80 | -9.67 | 2026-12-01 |
| Weak-market retention | 0 bps | 2018-09-07 → 2020-03-23 | 26.95% | -1.42 | -0.49 | -0.88 | -0.81 | -3.60 | 2020-09-14 |
| Weak-market retention | 0 bps | 2015-08-19 → 2016-06-24 | 26.04% | -0.80 | -0.28 | -1.57 | -0.42 | -3.06 | 2017-04-25 |
| Weak-market retention | 0 bps | 2024-07-31 → 2025-04-07 | 23.43% | -1.85 | -1.44 | -6.47 | -0.75 | -10.50 | 2026-11-30 |
| Original | 25 bps | 2018-01-23 → 2020-03-23 | 30.40% | -0.72 | -0.09 | -1.18 | -1.51 | -3.50 | 2020-12-01 |
| Original | 25 bps | 2015-08-19 → 2016-06-24 | 27.98% | -0.76 | -0.22 | -1.60 | -0.62 | -3.20 | 2018-01-23 |
| Original | 25 bps | 2024-02-08 → 2025-04-07 | 25.58% | -1.98 | -0.32 | -3.89 | -1.90 | -8.08 | Open at cutoff |
| Weak-market retention | 25 bps | 2018-09-07 → 2020-03-23 | 29.66% | -1.31 | -0.36 | -0.92 | -1.08 | -3.67 | 2020-11-24 |
| Weak-market retention | 25 bps | 2015-08-19 → 2016-06-24 | 27.28% | -0.79 | -0.26 | -1.54 | -0.58 | -3.17 | 2018-01-04 |
| Weak-market retention | 25 bps | 2024-07-31 → 2025-04-07 | 24.79% | -1.54 | -1.15 | -5.29 | -1.08 | -9.06 | Open at cutoff |

P&L columns are in ₹ lakh. Carried, new-company and add columns show gross
market-and-trade P&L. Paid fees are a separate deduction. Rounding may affect
rows by ₹0.01 lakh. There were no unbound held issuer-days or
unresolved-identity buy classifications in these episodes. The replay used
1,238 valuation-only sleeve marks across all 12 windows.

### Recurrent exposure and matched comparisons

Issuers already spread across multiple sleeves at the prior close represented
54.2–62.7% of mean episode NAV and contributed
83.9–99.5% of net losses. This view groups
the same losses differently from the purchase cohorts. Its concentration
reflects both where the portfolio invested and what those holdings earned.
The [aggregate evidence](delivery_capacity_drawdowns_v1.json) contains every
episode's repeated-sleeve purchase counts, company re-openings, and overlap
contributions.

The 2015–16 selloff is directly comparable on dates at both cost levels.
At the base tariff, retention reduced the loss from ₹3.08 lakh to ₹3.06 lakh.
The gross loss from adds fell by about ₹6,325 and paid fees by about ₹3,534.
Larger losses in carried and newly opened positions offset most of that.
The July 2024 to April 2025 base-cost windows also share dates. Retention
had a shallower percentage loss, 23.43% versus 24.10%, but lost more rupees,
₹10.50 lakh versus ₹9.67 lakh, on a larger starting NAV. The stressed
accounts began that episode at different peaks and were still below those
peaks at the cutoff.

The COVID episodes end on the same trough date but start 155 exchange sessions
later for retention. Retention paid ₹34,631 less at base cost and ₹43,133
less under stress over its shorter window. The totals do not isolate a fee
saving attributable to the rule on a common interval.

## Verification and reproduction

The [diagnostic](delivery_capacity_drawdowns.py) observes the existing offline
capacity replay and verifies both identities and daily marks. It reconstructs
each capped account's full-period cash and holdings as well as each episode's
daily and cumulative P&L. The evidence contains only account and episode
aggregates. A temporary runner receipt is removed after use. No private prices,
ticker-level rows, orders, or market datasets enter Git.

From the versioned checkout, use the original checkout for its interpreter
and digest-verified retained evidence:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 PYTHONPATH="$PWD:$PWD/src" \
  "$ORIGINAL_REPO/.venv/bin/python" \
  research/rotation_challenger/delivery_capacity_drawdowns.py \
  --original-repo "$ORIGINAL_REPO"
```

The focused checks passed 46 tests, including a synthetic case combining
simultaneous sales and buys, cross-sleeve additions, split scaling, custody
continuity, valuation-only closes, and exact NAV reconciliation.
