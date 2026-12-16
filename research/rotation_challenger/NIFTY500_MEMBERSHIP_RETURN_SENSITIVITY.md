# Nifty 500 membership assumptions and rank-first returns

16 December 2026 IST · 1 January 2015 to 14 December 2026 · ₹10 lakh initial NAV

The figures below preserve the original audit before the Dixon correction. For updated results and paired controls, see the [Dixon successor replay](NIFTY500_DIXON_SUCCESSOR_REPLAY.md).

## Matched treatments

- **Frozen rank-first.** The industry-ranked Buffered Breadth research account uses the original bounded notice overlay and October 2026 snapshot fallback. The replay must reconcile against the archived account at every cost.
- **Notice prefix.** Recompute the bounded intervals from notices published before each calendar decision day. A later notice can affect the overlay only once it enters that prefix. Retain the original October fallback and the fixed Cupid exclusion for comparability. This isolates the timing policy of the notice overlay while keeping a retrospective baseline universe.
- **Lagged rosters.** On covered dates replace that fallback with the freshest active roster. A monthly PDF can first enter 35 days after the date it describes and at least one day after its document or ZIP metadata date. That is a hypothetical publication lag. An archived official CSV can first enter on the calendar day after the verified Internet Archive capture time in IST. The roster expires after 35 days and the replay uses only already-published, effective notice changes after its observation date. Uncovered dates use the notice-prefix fallback and remain unresolved. The original October reference is preserved on its own date.

The same retained price panel, execution rules, ranking, cash reservation, exposure rules, buffered rebalances and costs apply. An eligible instrument still needs an exact EQ quote. Securities absent from the original panel are counted as omissions. No source substitutes an unverified ticker or synthetic execution price. Daily and terminal NAV reconcile to fills in every replay.

## Results

**Publication-prefix notices left the portfolio results unchanged at all four costs.** At one review they changed the ordering of target names without replacing any target. All recorded account metrics, including ending NAV, new positions, turnover, fees, exposure, regime returns and recovery, match the frozen reference at full reported precision. The October fallback stayed fixed and remains unverified.

**The lagged-roster scenario is materially weaker and exposes a position-accounting gap.** At 25 bps it reduces the exploratory CAGR headline by 3.95 percentage points. Changes in eligibility, breadth and holdings, and the unpriced Dixon position all enter that difference. It cannot be attributed entirely to the membership rule. The arm falls below the 15% fallback floor at every cost and breaches the 25% drawdown ceiling at 100 bps.

| Round-trip cost | Frozen and prefix CAGR | Lagged-roster CAGR | Frozen and prefix win rate | Lagged-roster win rate | Frozen and prefix drawdown | Lagged-roster drawdown |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 25 bps | 17.78% | 13.83% | 52.98% | 52.07% | 24.86% | 24.27% |
| 35 bps | 17.50% | 13.53% | 52.59% | 51.46% | 24.80% | 24.41% |
| 50 bps | 16.93% | 13.03% | 51.86% | 50.98% | 24.86% | 24.78% |
| 100 bps | 14.81% | 10.90% | 49.01% | 49.88% | 25.02% | 26.99% |

At 25 bps, the lagged scenario had 835 new positions versus 769, and 60.74% mean exposure versus 61.97%. Sideways mean net daily return fell from 5.29 to 2.39 bps, rally from 10.66 to 9.51 bps, and bear was essentially flat at 4.18 versus 4.19 bps. The worst rolling 252-session return went from −14.05% to −15.67%. Longest time underwater went from 392 to 537 sessions. The matched regime definitions and session labels are fixed across arms.

## Coverage, identity and unresolved positions

| Treatment in force | Sessions | Source rosters used | Unbound roster rows | Outside retained panel | In panel without exact EQ quote | Eligible EQ rows |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Assumed monthly PDF lag | 1,792 | 87 of 88 | 43 | 80,278 | 7,271 | 809,980 |
| Bounded archived CSV carry | 258 | 14 of 14 | 0 | 2,659 | 617 | 126,142 |
| Unresolved, prefix fallback | 909 | — | — | — | — | — |
| Original October anchor | 1 | — | — | — | — | — |

Counts are security-sessions. The unbound count precedes effective transitions. The last three columns partition the 1,026,947 bound membership rows after transitions. The covered sessions include 11,292 addition and 11,187 removal security-session observations after applying dated notices. There are 69 unresolved transition observations. These totals can count a security repeatedly while its change is in force. The lagged roster changes target order at 397 reviews and adds 726 target slots while dropping 722. One PDF was superseded before it was used by the matched session calendar.

At each cost the lagged-roster arm held Dixon Technologies under ISIN INE935N01012 on 1,422 unpriced sessions. At 25 bps it acquired that line on 2 February 2021 and ends with 40 units, ₹144,425 cost basis and zero liquidation mark under the inherited missing-price rule. Retained NSE action records show a five-for-one split on 18 March 2021. On 18 March Bhavcopy still shows the old ISIN with ₹4,240.30 close. On 19 March the same ticker prints under the successor INE935N01020 at ₹4,267.25. The common engine does not transfer an open position across that ISIN change. The alternate cohort exposes a position-accounting omission whose economic impact remains unresolved. A tested successor transfer carrying shares, cost basis, pending instructions and exits is required before this sensitivity can support a clean return comparison. [Retained action assessment](action_matrix.json) · [Instrument coverage](historical_quote_announced_exit_coverage.csv)

## Evidence limits

The lagged-PDF arm tests what changes under a stated delay. Neither a PDF’s embedded timestamp nor the delay establishes when the roster was public. A CSV capture proves visibility on the capture date. Carrying its roster forward relies on an incomplete change ledger and still assumes no unobserved membership changes. Some constituents have no unambiguous source-day ISIN, some are absent from the fixed quote panel, and some lack a current exact EQ quote. These counts measure the coverage gap without assuming any missing return. [Source and cutoff audit](NIFTY500_MEMBERSHIP_EVIDENCE_AUDIT.md)

## Reproduce

```bash
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py --nifty500-membership-return-sensitivity "$HOME/SwingTradingAIAssistantData"
```

[Matched replay and daily coverage data](nifty500_membership_return_sensitivity.json)
