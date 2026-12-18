# Capital exposure behind the capped daily delivery results

17 December 2026 IST · Nifty 500 · ₹10 lakh · January 2015 to 14 December 2026

## Measurement

This diagnostic uses the same four capped delivery accounts and the same
12 peak-to-trough episodes as the [drawdown study](delivery_capacity_drawdowns_v1.md).
It also rebuilds each complete 2,961-session account from the initial cash.
The full-window analysis assigns each buy to the cohort it entered under
and carries that cohort until the lot closes. In an episode, holdings at the
peak close form the carried cohort. Purchases after that close use the
same contemporaneous issuer test as the drawdown study. An issuer held in
any sleeve at the prior close is an existing-company add. All simultaneous
buys use that same snapshot. New-company activity can include an issuer that
the portfolio previously held and had since exited. An insufficiently known
identity remains separate.

**Opening rupee-sessions** sum pre-order shares times the same session's
verified EQ opening quote for each lot carried into each session. A holding
without an exact EQ open uses its previous verified closing mark, scaled for
any effective same-day split. The evidence separates exact and proxy values.
The proxy is an exposure approximation and creates no execution, NAV mark or
cash flow. Custody transfers carry the lot at the verified transition close.
A missing required closing mark or an unreconciled accounting event blocks
the diagnostic rather than filling a gap.

**Buy-day capital** counts each completed purchase's gross value once, in the
purchase cohort, in addition to the value carried into the open. An executed
sell still counts for that session's pre-order inventory. These are
session-level exposure measures. They do not estimate intraday holding hours,
time at which cash settled, or liquidity available for liquidation.
Gross turnover sums executed buy and sell value. A sale that consumes more
than one cohort is allocated by quantity using the same within-sleeve FIFO
convention.

Each rate is the cohort's gross price-and-trade P&L, net P&L, or paid fees
divided by opening rupee-sessions plus buy-day capital and multiplied by
10,000. Fee rates are positive costs. P&L rates are signed. The rates are
exposure-weighted contributions per rupee-session. They are not daily
portfolio returns, annualized performance, or causal estimates of replacing
one cohort with the other. Opening and buy-day capital are also retained
separately so the denominator can be inspected.

## What the normalization changes

Adds to held companies generated the largest absolute gross loss in 10 of
the 12 drawdowns. They carried **5.3–7.8 times**
the measured capital exposure of newly opened companies in those windows.
Per rupee-session, adds had a smaller gross loss in **7 of 12** and a
smaller net loss in **10 of 12**. Their paid fee rate was lower in every
drawdown. The 12 windows come from four related replays of three market
declines and are not independent observations.

Across the full backtest, the add cohort earned more net per rupee-session
in three of four accounts. The exception was the original strategy with
extra 25 bps round-trip cost, where new companies earned 6.40 bps versus
5.76 bps for adds. Both cohorts held opening inventory on almost every
session. The distinction is the value at risk and how long that value
stayed deployed, rather than simply the number of days on which the cohort
was present.

Verified prior-close proxies accounted for 3.9–5.9%
of full-window new/add opening capital. They accounted for up to
7.4% of either new/add opening cohort in an individual
drawdown, and up to 30.4% of the carried-at-peak cohort.
Using exact opens plus buy-day capital while leaving P&L fixed, a mechanical
denominator sensitivity, still leaves adds with smaller net loss in
10 of 12 drawdowns. That sensitivity does not isolate P&L
earned on exact-open exposures.

## Full backtest · all 2,961 sessions

Opening exposure is in ₹ crore-sessions. Buy-day and turnover are in ₹ crore.
Rates are bps per rupee-session, inclusive of buy-day exposure.

| Capped account | Extra cost | Cohort | Opening | Buy-day | Exposed days | Purchases | Turnover | Gross rate | Fee rate | Net rate |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Original | 0 bps | New | 52.62 | 3.661 | 2,960 | 1,571 | 7.332 | +9.26 | 3.00 | +6.26 |
| Original | 0 bps | Add | 352.10 | 16.496 | 2,959 | 6,262 | 33.000 | +9.44 | 1.94 | +7.50 |
| Retention | 0 bps | New | 60.86 | 3.646 | 2,960 | 1,350 | 7.307 | +9.96 | 2.46 | +7.49 |
| Retention | 0 bps | Add | 385.27 | 16.639 | 2,959 | 5,672 | 33.279 | +9.52 | 1.72 | +7.80 |
| Original | 25 bps | New | 44.27 | 3.023 | 2,960 | 1,575 | 6.063 | +11.22 | 4.83 | +6.40 |
| Original | 25 bps | Add | 289.42 | 13.604 | 2,959 | 6,297 | 27.233 | +9.01 | 3.25 | +5.76 |
| Retention | 25 bps | New | 53.17 | 3.174 | 2,960 | 1,362 | 6.369 | +10.02 | 4.05 | +5.97 |
| Retention | 25 bps | Add | 325.16 | 14.036 | 2,959 | 5,661 | 28.098 | +9.45 | 2.88 | +6.57 |

## Twelve drawdowns

Paired cells show **new / add**. Opening values are ₹ crore-sessions.
Buy-day and turnover values are ₹ crore. Rates are bps per rupee-session.
The [aggregate evidence](delivery_capacity_exposure_v1.json) includes
precise amounts, exposed-day counts and carried-at-peak attribution.

| Capped account | Extra cost | Trough | Opening | Buy-day | Purchases | Turnover | Gross rate | Fee rate | Net rate |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| Original | 0 bps | 2020-03-23 | 4.38 / 28.16 | 0.380 / 1.522 | 305 / 1,097 | 0.753 / 3.013 | -2.74 / -4.28 | 4.84 / 3.01 | -7.58 / -7.28 |
| Original | 0 bps | 2016-06-24 | 1.39 / 10.42 | 0.128 / 0.611 | 105 / 505 | 0.240 / 1.149 | -15.69 / -14.80 | 4.96 / 3.16 | -20.65 / -17.96 |
| Original | 0 bps | 2025-04-07 | 4.33 / 27.64 | 0.341 / 1.856 | 93 / 404 | 0.656 / 3.444 | -17.85 / -20.29 | 2.79 / 2.12 | -20.64 / -22.41 |
| Retention | 0 bps | 2020-03-23 | 3.54 / 20.98 | 0.264 / 1.110 | 188 / 710 | 0.517 / 2.194 | -12.87 / -3.96 | 4.01 / 2.82 | -16.89 / -6.78 |
| Retention | 0 bps | 2016-06-24 | 1.36 / 10.63 | 0.113 / 0.574 | 89 / 458 | 0.208 / 1.075 | -18.90 / -14.01 | 4.44 / 2.88 | -23.33 / -16.89 |
| Retention | 0 bps | 2025-04-07 | 5.69 / 30.54 | 0.355 / 1.808 | 75 / 336 | 0.673 / 3.325 | -23.77 / -19.98 | 2.03 / 1.77 | -25.79 / -21.75 |
| Original | 25 bps | 2020-03-23 | 3.84 / 25.41 | 0.333 / 1.369 | 304 / 1,087 | 0.661 / 2.712 | -2.20 / -4.40 | 7.09 / 4.39 | -9.29 / -8.78 |
| Original | 25 bps | 2016-06-24 | 1.36 / 10.17 | 0.124 / 0.598 | 106 / 499 | 0.231 / 1.125 | -14.69 / -14.86 | 6.93 / 4.49 | -21.62 / -19.35 |
| Original | 25 bps | 2025-04-07 | 7.05 / 43.19 | 0.495 / 2.460 | 159 / 647 | 0.974 / 4.719 | -4.29 / -8.51 | 4.25 / 3.27 | -8.54 / -11.78 |
| Retention | 25 bps | 2020-03-23 | 3.39 / 18.82 | 0.251 / 0.995 | 186 / 707 | 0.492 / 1.966 | -9.90 / -4.65 | 5.79 / 4.17 | -15.68 / -8.81 |
| Retention | 25 bps | 2016-06-24 | 1.31 / 10.42 | 0.107 / 0.566 | 89 / 459 | 0.199 / 1.061 | -18.49 / -14.04 | 6.24 / 4.13 | -24.74 / -18.16 |
| Retention | 25 bps | 2025-04-07 | 4.61 / 24.68 | 0.291 / 1.447 | 74 / 329 | 0.550 / 2.660 | -23.52 / -20.26 | 3.62 / 3.16 | -27.15 / -23.42 |

All four full accounts and all 12 prior drawdowns reconciled.

## Reproduction

The [new diagnostic](delivery_capacity_exposure.py) reads the original
drawdown receipt by SHA-256 and checks its source digest. It then confirms
all four frozen NAV and fill hashes, the existing cohort P&L, charges and
purchase counts on all 12 drawdowns, and the full-account net gain, fees,
gross turnover and purchases. The private retained Bhavcopy sources and
verified index backups are reused through the existing capacity runner.
Only aggregate evidence is persisted. Temporary files and read-only links
are removed after successful execution.

From the isolated checkout:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 PYTHONPATH="$PWD:$PWD/src" \
  "$ORIGINAL_REPO/.venv/bin/python" \
  research/rotation_challenger/delivery_capacity_exposure.py \
  --original-repo "$ORIGINAL_REPO"
```

All 49 focused checks passed. They included full-window cohort continuity,
prior-episode parity, buy-day capital, exact and split-scaled proxy opening
values, and independent turnover and cash reconciliation.

Aggregate evidence SHA-256 `c0f8dae3bfe22dee050a20baf535269020d20a2bf6f9fa94e3e1ed271e264ef9`.
