# Nifty 500 daily delivery capacity v2

17 December 2026 IST · Research only · ₹10 lakh · January 2015 to 14 December 2026

## Scope and invariants

The [v1 audit](delivery_reference_capacity_scope.md) established that the native
engine rejected liquidity limits when a replay carried dated security transfers.
This isolated version opts in only for the daily, whole-share buffered delivery
account, with the same four sleeves, prices, actions, rankings, costs and cash
rules as the uncapped historical control. The original scope guard remains the
default. The frozen runner and receipts remain reproducible at parent commit
`5fa44e763302cbd67ea3115b409b4597341e55de`.

One account-wide budget limits gross executed buy and sell value per exact
security and session to 0.5% of the median raw EQ close times volume over the
prior 20 exchange sessions. Intra-session sleeve priority follows the existing
fixed sleeve order, with sells before buys within a sleeve. Zero reference means
zero fill capacity. A deferred sale cannot contribute cash until it fills. The
account carries the holding at a verified closing mark while the sale is queued.

The opted-in path verifies unique dated security identities, a nonoverlapping
tradeable handoff, and locks on both codes. The existing engine first applies
a verified share change to held and deferred units when effective. It transfers
holdings, basis, and the remaining sale obligation at the verified successor
close. A successor requires its own trailing EQ liquidity evidence. Synthetic
coverage includes a sale blocked before the split, no fills during the locks,
and two later successor installments without a second share adjustment.

A missing valuation or unresolved action makes that account ineligible for
performance comparisons. The runner stops at the first unsupported valuation
it encounters in fixed sleeve iteration, which need not be the earliest
calendar date across all sleeves. It records the affected date and reason
without inferring a price or forcing liquidation.

## Matched historical results

Both capped accounts and both uncapped controls reconciled across all 2,961
sessions, with no unresolved held action or unpriced holding session. The
uncapped NAV and fill SHA-256 digests match the original delivery report
exactly at both cost levels.

| Extra round-trip cost | Account | Net CAGR | Max drawdown | Closed-position win rate | Recovery sessions | Mean exposure | Fees paid | Fills |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 0 bps | Uncapped | 12.13% | 26.91% | 45.58% | 651 | 67.96% | ₹8.86 lakh | 14,875 |
| 0 bps | 0.5% cap | 12.56% | 26.81% | 45.42% | 651 | 68.55% | ₹8.84 lakh | 14,696 |
| 25 bps | Uncapped | 9.57% | 30.51% | 43.89% | 705 | 67.87% | ₹12.20 lakh | 14,845 |
| 25 bps | 0.5% cap | 9.77% | 30.40% | 43.74% | 705 | 68.43% | ₹12.12 lakh | 14,746 |

The cap increased full-window CAGR by 0.43 and 0.21 percentage points at base
and stressed costs, respectively. Drawdown improved by 0.10 and 0.11 points,
and win rate decreased by 0.16 and 0.14 points. Recovery durations were
unchanged. All changes fall within the one-point practical tie. Both capped
drawdowns remain above 25% and both CAGRs remain below the 15% fallback. Ending
marked value was ₹41.15 lakh at base costs and ₹30.48 lakh with the extra
friction. Through the end of 2025, CAGR was 11.32% uncapped versus 11.69%
capped at base costs and 8.71% versus 8.86% under stress.

### What the cap changed

| Extra round-trip cost | Buy attempts clipped | Sell security-days clipped | Sell security-days with zero reference | Partial sell attempts | Max executed participation | Queued sales at cutoff |
|---:|---:|---:|---:|---:|---:|---|
| 0 bps | 0 | 162 | 159 | 3 | 0.49996% | 4 sleeve orders, 1 security, 798 shares |
| 25 bps | 0 | 160 | 159 | 1 | 0.49817% | 4 sleeve orders, 1 security, 592 shares |

Retries can count the same open obligation on successive sessions, and
clipped attempts can include orders from several sleeves. No executed fill
lacked a positive reference. The one security still queued in each account
remained in the ending NAV at its verified closing mark. No sale proceeds or
hypothetical liquidation were booked for those shares. These are retrospective
execution sensitivities, with the strongest effect coming from the zero-reference
sell rule. They provide no measured market-impact or actual execution capacity.

The inherited `capacity.liquidity_surcharge_inr` field in the raw audit shows
the legacy capacity report's illustrative 20 bps surcharge at unchanged
turnover. The replay charged only the delivery tariff and the listed 0 or
25 bps extra round-trip friction. Use `metrics.fees_inr` for costs debited
from the replay. Annual and regime breakdowns are in the
[aggregate evidence](delivery_reference_capacity_v2.json).

## Reproduction

Use the [isolated runner](delivery_reference_capacity.py) in its versioned
checkout, with the existing environment and the original checkout as a
read-only evidence source. The three official index evidence files match the
archived industry-factor SHA-256 digests. The runner temporarily points to
those verified files from the worktree, then removes only the links it created.
No raw evidence is added to Git. The restored trading-day archive is checked
by the existing Bhavcopy adapter against its frozen receipts.

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 PYTHONPATH="$PWD:$PWD/src" \
  "$ORIGINAL_REPO/.venv/bin/python" \
  research/rotation_challenger/delivery_reference_capacity.py \
  --original-repo "$ORIGINAL_REPO"
```

The focused and practical regression checks passed 213 tests. The worktree
checkout used group-writable source permissions by default. For these tests,
the unchanged tracked runtime sources temporarily used the original checkout's
stricter modes so the existing source verifier could run. Their permissions
were restored after testing.


| Run source | SHA-256 |
|---|---|
| Native sleeve | `f977d6829b769eb73fc6f7ab5190af333b7b1f5afec144d0b350c187c95fd424` |
| Rotation runner | `023f37b593032eafdb455ed87b42d0855318384227acb74ea3fb4e56947c6b40` |
| Isolated capacity study | `8ff4000178ec6c56badfb04de346bfb20be5db41f35c4773eee4189ae121ecbe` |
| Existing delivery tariff | `61eecfaaad5b3f705c2ccfc0c8bf9f763ea673bc7c2089f5dcc8bd2db8b70764` |
| Aggregate evidence | `a437f3e1e932d3910366ccbac0c0ef7e198526e9e83ede63a69ff7ecfb7bd3cc` |
