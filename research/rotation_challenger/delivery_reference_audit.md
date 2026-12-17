# Missing traded-value references in the Nifty 500 delivery replay

17 December 2026 IST · ₹10 lakh · January 2015 through 14 December 2026

The frozen [delivery closeout](NIFTY500_DAILY_DELIVERY_CLOSEOUT_V1.md) reported
28 traded security-days without a usable prior traded-value reference in each
Angel One delivery account. A security-day groups all opening fills for one
security across sleeves. This is a measure of coverage among actual historical
replay fills. To measure a new admission rule's effect would require a separate
replay with the rule active.

## Verified result

Both cost scenarios had the **same 28 security-days**, across 15 securities and
26 sessions. They account for 0.189% of 14,841 traded security-days at base costs
and 0.189% of 14,811 at +25 bps of round-trip friction. All 62 affected fills in
each replay were sells. The ordinary 25/50 bps controls and both delivery
accounts matched their frozen NAVs and fill ledgers exactly.

| Recorded reason | Security-days per account | Sleeve fills per account |
|---|---:|---:|
| Mandatory exit after an unmarked holding | 13 | 47 |
| Scheduled basket removal | 15 | 15 |
| Entry or add | 0 | 0 |

Fifteen security-days had short history for a successor ISIN after a documented
custody transfer. Thirteen had gaps after the same ISIN's first admission. Across
the 560 prior session slots in each account, 54 had a positive admitted EQ
bar. For the other 506, the cached session exposed the ISIN only in a non-EQ
series in 260 slots and exposed no exact ISIN row in 246. Overlapping windows
can include the same archive observation more than once. No missing reference
came from insufficient exchange-calendar warm-up or an unreadable archive in
these affected windows.

[Aggregate counts and matching hashes](delivery_reference_diagnostic_v1.json)

## What the reference measures

The existing engine takes the median of raw EQ close times volume across the
20 exchange sessions strictly before the intended opening fill. It assigns zero
to missing admitted EQ bars and returns zero if the exchange window is shorter
than 20 sessions. With 20 nonnegative observations, nine or fewer positive
values produce a zero median. Ten positive values produce a positive median.
The opening session's completed volume is never available to this test.

The diagnostic captures the replay's original fill reasons. It checks each
missing prior bar against the digest-verified cached Bhavcopy via the existing
adapter using the exact dated ISIN. Alternate series, quarantined rows and
nonpositive-volume rows remain distinct. A documented custody transfer can
explain why a successor has short same-ISIN history. A transfer does not supply
a traded-value estimate. An absent exact ISIN row only establishes that the
adapter exposed no such row for the session.

## Policy for a future capacity-gated replay

- **Opening a position or adding to one.** Skip the order when the prior
  reference cannot be established under the stated rule. A later review may use
  a newly matured window. Record whether the order was for a new position or an
  add. Use a cap aggregated across sleeves on the security and session.
- **Routine trim or discretionary rotation.** Apply the same volume discipline
  and record any unfilled quantity. Expected sales do not release cash.
- **Mandatory exit.** Keep the obligation queued and retain the existing
  action, custody and tradability guards. A strict participation account can
  count fills only when a supportable budget and verified tradable price are
  both available. Otherwise carry the position and report an unresolved
  execution constraint. Any separate urgent-exit scenario should label the
  exception and its own observable liquidity and price assumptions. A missing
  median alone cannot establish executable quantity or price.

The frozen delivery accounts use the reference for reporting. They price and
charge completed fills without the participation budget. The existing capped
research engine assigns zero modeled capacity to both sides when the reference
is zero, defers unfilled sells and does not credit their proceeds. The maximum
measured participation in the frozen delivery report excludes the missing
references.

## Reproduction

The [diagnostic](delivery_reference_diagnostic.py) observes the existing delivery
runner in memory. It asserts equality of the full control results and exact NAV
and fill digests, the delivery participation rows, and the fill-reason ledger
before writing aggregate evidence. The private source archive is read-only.

From the repository root, with the verified data in the established private
data root, run:

```bash
PYTHONHASHSEED=0 PYTHONPATH=.:src .venv/bin/python \
  research/rotation_challenger/delivery_reference_diagnostic.py
```

The command protects the aggregate evidence from overwrite. Reproduce into a
separate copy or remove only a user-authorized duplicate output before rerunning.


Verification covered the 2,961-session match, an independent aggregate check,
Ruff and 28 focused tests. The tests exercised the 9/10 positive-session
boundary, strict prior-session timing, same-ISIN series distinctions, duplicate
sleeve aggregation, and both sides of the existing zero-reference budget.
