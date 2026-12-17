# Weak-market retention under the 0.5% daily delivery cap

17 December 2026 IST · Nifty 500 · ₹10 lakh · Historical research

## Comparison contract

The candidate uses the existing [weak-market retention rule](delivery_bear_hold.py)
unchanged. It starts from the native daily allocation and applies the original
retention overlay when the decision-close median is below −2. The execution
experiment leaves rank, industry and slot limits, exposure sizing, daily
review schedule, prices, corporate actions and the Angel One tariff unchanged.
It uses the exact [capacity v2 engine](delivery_reference_capacity_v2.md) and its
shared 0.5% budget based on the prior 20 exchange sessions' median EQ traded
value. Whole-share orders use pre-open cash and require an eligible opening
price. Unfilled sales remain queued. Their closing mark remains part of NAV
unless missing valuation or unresolved action evidence makes the replay invalid.

Both uncapped candidate runs must match the saved original NAV and fills as
well as the full account metrics and activation counts. Both capped native
controls must match the previous V2 accounts. Only then can the capped
candidate be compared against the capped native control at each cost.
Annual closing cash is reconstructed from trades actually executed and
charges actually debited. Marked holdings equal closing NAV less reconciled
cash. An order remaining in the queue is valued only at the final verified
session close. That value earns no sale proceeds and implies no realizable
liquidation price.

## Verified results · 2015 to 14 December 2026

All six accounts reconciled across 2,961 sessions. Both uncapped candidate
accounts and both capped original accounts matched their frozen NAV and fill
hashes and full metrics. Both capped candidate accounts had zero unpriced
holding sessions and no unresolved held action.

| Extra cost | Capped account | Net CAGR | Max drawdown | Closed-position win rate | Peak-to-recovery sessions | Mean exposure | Fees paid | Fills |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 0 bps | Original | 12.56% | 26.81% | 45.42% | 651 | 68.55% | ₹8.84L | 14,696 |
| 0 bps | Weak-market retention | 13.66% | 26.95% | 46.75% | 496 | 69.07% | ₹8.50L | 13,216 |
| 25 bps | Original | 9.77% | 30.40% | 43.74% | 705 | 68.43% | ₹12.12L | 14,746 |
| 25 bps | Weak-market retention | 11.22% | 29.66% | 45.15% | 546 | 69.02% | ₹12.06L | 13,204 |

The candidate improved net CAGR by 1.09 percentage points at base cost and
1.45 points with extra friction. Closed-position win rate rose by 1.33 and
1.41 points. Base drawdown increased by 0.14 points. Stressed drawdown fell by
0.73 points. Both drawdown changes fall within the one-point practical tie.
Through 2025, the candidate earned 12.89% versus 11.69% at base cost and
10.48% versus 8.86% at the higher cost. Both full-window candidate CAGRs fell
short of the 15% fallback and both drawdowns exceeded 25%.

The worst drawdown began later in the candidate, with a 7 September 2018 peak
versus 23 January 2018 for the original. Both bottomed on 23 March 2020. The
base accounts each took 119 sessions to recover from the trough. At the higher
cost, the candidate took 169 sessions from the trough versus 173 for the
original. Much of the shorter peak-to-recovery span came from the later peak.

### Cutoff queue and closing marks

No buy was clipped and no executed fill lacked a positive prior reference.
Every capped account saw 159 security-days of zero-reference sell attempts
and ended with four sleeve sale orders for one security. Every residual queue
was valued at a verified same-day EQ close of ₹178.08 per share. The marked
shares stayed in NAV and contributed no cash.

| Extra cost | Capped account | Sell security-days clipped | Partial sell attempts | Queued shares | Marked queue value |
|---:|---|---:|---:|---:|---:|
| 0 bps | Original | 162 | 3 | 798 | ₹142,107.84 |
| 0 bps | Weak-market retention | 162 | 3 | 882 | ₹157,066.56 |
| 25 bps | Original | 160 | 1 | 592 | ₹105,423.36 |
| 25 bps | Weak-market retention | 161 | 1 | 684 | ₹121,806.72 |

### Year-end balances

NAV / cash in ₹ lakh. Marked positions equal NAV less cash. December 2026
ends on the 14th. The [aggregate evidence](delivery_bear_hold_capacity_v2.json)
contains precise balances, regime metrics, and hashes for all six accounts.

| Year | Base original | Base retention | +25 bps original | +25 bps retention |
|---|---:|---:|---:|---:|
| 2015 | 10.09 / 0.58 | 10.28 / 0.62 | 9.88 / 0.58 | 10.09 / 0.60 |
| 2016 | 9.56 / 5.66 | 9.84 / 5.57 | 9.10 / 5.39 | 9.50 / 5.35 |
| 2017 | 11.42 / 1.44 | 12.01 / 1.73 | 10.53 / 1.55 | 11.26 / 1.84 |
| 2018 | 10.32 / 0.99 | 11.08 / 1.09 | 9.34 / 0.98 | 10.23 / 0.97 |
| 2019 | 10.49 / 2.49 | 11.44 / 2.99 | 9.24 / 2.21 | 10.25 / 2.64 |
| 2020 | 13.74 / 3.36 | 14.72 / 3.81 | 11.78 / 3.05 | 12.84 / 3.06 |
| 2021 | 21.99 / 3.51 | 24.04 / 3.95 | 18.43 / 3.13 | 20.73 / 3.14 |
| 2022 | 21.12 / 11.85 | 23.12 / 12.78 | 17.23 / 9.68 | 19.49 / 10.72 |
| 2023 | 33.13 / 3.24 | 36.83 / 3.53 | 26.40 / 2.56 | 30.47 / 2.97 |
| 2024 | 35.17 / 18.66 | 40.22 / 21.60 | 27.32 / 14.73 | 32.44 / 17.44 |
| 2025 | 33.74 / 18.83 | 37.95 / 20.19 | 25.45 / 14.26 | 29.94 / 15.88 |
| 2026 | 41.15 / 2.89 | 46.20 / 3.26 | 30.48 / 2.14 | 35.65 / 2.52 |

## Reproduction

Use the [research runner](delivery_bear_hold_capacity.py) from the versioned
delivery-capacity checkout. It checks the original uncapped candidate receipt
SHA-256 from parent commit `e5c0b57ba36ef365f611c5dc71d8b3e1776588a2` and
the retained V2 control and execution sources before loading the existing
Bhavcopy data. The verified benchmark files are referenced read-only from the
original checkout. The runner removes its temporary links after use.

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 PYTHONPATH="$PWD:$PWD/src" \
  "$ORIGINAL_REPO/.venv/bin/python" \
  research/rotation_challenger/delivery_bear_hold_capacity.py \
  --original-repo "$ORIGINAL_REPO"
```

The focused suite passed 42 tests, including the frozen decision rule, matched
NAV and fill evidence, year-end cash reconciliation and queue mark accounting.

Aggregate evidence SHA-256 `1bbdefc60957327b32844e390eb68008dcae6b1ec1bf31e169a7c39226f8d3c8`.
