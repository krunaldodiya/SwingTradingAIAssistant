# Synchronized capped delivery · weak-close new-issuer sizing

17 December 2026 IST · Nifty 500 · ₹10 lakh · Historical research only

## Preregistered comparison

The PRD revision at `09d6b295c205691915c3e87c0c9d04469e23129c` predeclared
one change to daily weak-market retention. When the liquid cohort's
decision-close 20-session median is strictly below −2%, halve the originally
funded whole shares, rounding down, for issuers absent from all four
closing books and other pending purchases. Use the same opening limit,
sleeve, capacity budget, costs and original review cycle. Nothing is
reallocated after a quantity is reduced. No next-session prices or sales
proceeds enter the decision.

The new V3 observer receives copies of the four synchronized closing books
and pending reservations. Its only executable return is a subset of the
reviewed sleeve's funded buy orders with equal or lower positive whole
quantities and unchanged limit prices. The native engine retains direct
control of sales, actions, transfers, mark admission, fees and next-open
participation. Generic synchronized observation still raises the original V2
scope error. The [earlier scope probe](delivery_weak_new_issuer_scope_v1.md)
remains reproducible in the preserved V2 checkout. The V3 tests also
confirm the unchanged default rejection.

## Parity contract

The baseline is the authenticated [capped weak-market retention
receipt](delivery_bear_hold_capacity_v2.json) at both delivery costs. The
runner verifies the parent V2 engine source bytes from the archived local
commit and checks the unchanged retention rule and receipt hashes. Modified
engine files receive new V3 hashes. No existing receipts are rewritten.

For each cost, a fresh V2 sleeve-major replay must match its published
NAV, fill digest, metrics and terminal queue. The V3 no-op observer must then
match V2 for every daily NAV, every dated fill including exact charged fees
and sleeve ID, every executed sell reason, clipped sell attempts, final
deferred obligations and each sleeve's terminal state. Pure date versus
sleeve serialization differences are checked by canonical fill sorting
after execution. The unchanged V2-compatible serialization is used for
portfolio metrics. The half-size candidate runs only after both controls
pass. The reported new-company openings are distinct issuer/session events
from actual fills relative to the preceding verified close across all four
sleeves. An uncertain absence is counted separately.

The quantitative comparison covers the full 2,961-session account and the
complete calendar years through December 2025 as a continuous prefix.
The complete-year win-rate calculation terminates portfolio accounting at
the final 2025 close. Transfers and actions after that date cannot change
its position units or win rate.

## Verified comparison

The two synchronized controls matched their frozen V2 accounts exactly.
This included the canonical dated ledgers with charged fees and sleeve IDs,
every daily NAV and the published metrics. The control pairs also matched
572 and 570 clipped sell attempts at base and stressed costs respectively,
the dated executed exit reasons, terminal holdings and outstanding exits.
Both candidate accounts reconciled with verified valuation and no fill
without a positive participation reference. Maximum executed participation
was 0.49996% at both costs.

| Window | Extra cost | Capped account | Net CAGR | Max drawdown | Closed-position win rate | Mean exposure | Turnover | Fees | New issuer openings |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 2015–14 Dec 2026 | 0 bps | Retention control | 13.66% | 26.95% | 46.75% | 69.07% | ₹40.59Cr | ₹8.50L | 1,349 |
| 2015–14 Dec 2026 | 0 bps | Half-size new issuers | 13.76% | 26.91% | 46.35% | 68.91% | ₹40.48Cr | ₹8.48L | 1,354 |
| 2015–14 Dec 2026 | 25 bps | Retention control | 11.22% | 29.66% | 45.15% | 69.02% | ₹34.47Cr | ₹12.06L | 1,361 |
| 2015–14 Dec 2026 | 25 bps | Half-size new issuers | 11.33% | 28.77% | 45.10% | 68.83% | ₹34.18Cr | ₹11.98L | 1,355 |
| 2015–25 | 0 bps | Retention control | 12.89% | 26.95% | 46.88% | 69.14% | ₹35.08Cr | ₹7.55L | 1,258 |
| 2015–25 | 0 bps | Half-size new issuers | 12.94% | 26.91% | 46.50% | 68.98% | ₹34.99Cr | ₹7.54L | 1,264 |
| 2015–25 | 25 bps | Retention control | 10.48% | 29.66% | 45.37% | 69.12% | ₹30.18Cr | ₹10.71L | 1,271 |
| 2015–25 | 25 bps | Half-size new issuers | 10.47% | 28.77% | 45.35% | 68.93% | ₹29.94Cr | ₹10.64L | 1,267 |

Full-window CAGR rose by 0.10 and 0.11 percentage points at base and stressed
costs, respectively. Drawdown improved by 0.05 and 0.89 points, while win
rate fell by 0.40 and 0.06 points. All three changes remain inside the
one-point practical tie. At stressed costs, CAGR through the end of 2025 fell
by 0.01 points. Both candidate CAGRs remain below the 15% fallback and both
drawdowns remain above the absolute 25% cap.

Peak-to-recovery duration stayed at 496 sessions for both base accounts.
At +25 bps the candidate's worst drawdown began at the earlier January 2018
peak, making the peak-to-recovery span 700 sessions versus 546 for the
control. Both troughed on 23 March 2020. Recovery measured from that trough
was 168 sessions for the candidate versus 169 for the control.

There were 735 weak closes in each account. The rule halved 303 reservations
on 238 closes at base costs and 312 on 244 closes with extra friction. In
each run 11 planned orders rounded to zero. These changes reduced the size
of the reservations. They did not impose an entry quota. The total released
reservation amounts were ₹33.48 lakh and ₹29.05 lakh summed across reviews.
That sum is the same portfolio's cash becoming available on multiple dates,
not a gain or immediately reinvested proceeds. At cutoff, one marked
security still had four queued sleeve sales in every replay. Candidate
queue sizes were 890 shares at base tariff and 691 shares under stress,
versus 882 and 684 shares in the controls.

The [aggregate evidence](delivery_weak_new_issuer_v3.json) contains both
complete-year and full-window recovery, issuer activity, exact execution
hashes, and cutoff queues. This is a retrospective comparison on the corrected
historical panel. Its results do not establish unseen-year validation.

## Reproduction and tests

The [isolated runner](delivery_weak_new_issuer_v3.py) uses the existing
Bhavcopy adapter and the digest-verified index evidence in the original
checkout. From the versioned worktree, run:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 PYTHONPATH="$PWD:$PWD/src" \
  "$ORIGINAL_REPO/.venv/bin/python" \
  research/rotation_challenger/delivery_weak_new_issuer_v3.py \
  --original-repo "$ORIGINAL_REPO"
```

The 65 focused tests covered the prior V2 rejection, identical synthetic
fees and exits under V3 synchronization, a confirmed half-sized next-open
fill, rejection of increased quantities and changed price limits, and the
predeclared identity and threshold rules.

The combined focused and practical regression selection passed 244 tests.
The isolated checkout temporarily used non-group-writable source modes for
the unchanged runtime identity checks. Those modes were restored afterward.
