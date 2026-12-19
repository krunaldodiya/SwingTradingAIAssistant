# Replaying an evening after the current constituent list changes

The price loader previously consulted the latest roster for an earlier close. With the 18 December 2026 pointer in place, the 17 December replay failed the source freshness check even though its own completed scan still verified. The replay now reads the roster bound to the completed scan for that day. Both the adjusted-history audit and price selection use that one identity map. New watchlists still require the current dated source. No pointer or saved decision is rewritten.

## Read-only evidence on 19 December 2026

| Decision date | Supported EQ members | Reconstructed pool | Confirmed shortlist | Median 20-session return |
|---|---:|---:|---:|---:|
| 17 December | 496 | 154 | 10/10 | 1.600495% |
| 18 December | 496 | 164 | 10/10 | 0.530813% |

For each date, read the original paper watchlist and open the retained close via the [research engine](portfolio_research.py). Compare the source roster digest and adjusted-history digest against the watchlist. Compare the independent [morning calculation](delivery_session_plan.py) with the [historical selector](delivery_paper_preview.py). Both checks matched and the latest roster pointer remained byte-identical. The 17 December watchlist saved only the shortlist. Its 154-stock pool cannot be independently compared row for row. On 18 December all 164 retained ranking rows also matched. Rebuilding the ranking is an offline diagnostic only. The morning projection continues to use the sealed evening order.

The 16 December scan returned unavailable decision evidence. Local source files alone do not suffice. All 3 dates fall after the 14 December historical cutoff, so the [original decision-time membership gap](delivery_daily_membership_v1.md) remains. This evidence neither establishes long-horizon walk-forward coverage nor creates trade quantities. Altered historical inputs must continue to fail closed.

Regression coverage includes [the retained scan and missing evidence](test_delivery_session_ledger.py) and [parity after later bars arrive](test_delivery_daily_parity.py). The historical selector needs a complete sealed ranking for a full order comparison.

## Integrated checks · 19 December 2026 IST

The isolated morning path and replay of prior planned settlements now recheck the account receipt, the original ranking and its dated inputs, membership, liquidity and action evidence at the evening cutoff. They require either original session adjacency or timely forward evidence. A current pre-open confirmation alone cannot supply the earlier evidence. Morning clearance is applied separately. Unassessed cash carry continues through its own checks.

Regression cases include a missing evening schedule with a later valid calendar, conflicting unassessed evidence, and a substituted liquidity value after recomputing both plan envelopes and the resulting settlement. The substitution must fail against independent prices and volumes. These synthetic cases do not prove that a future scheduled run will finish before the open. Rechecking adjusted price histories for every previously assessed close can become expensive. Measure elapsed time as the ledger grows and investigate verified incremental reuse before relying on a long-running account.

The original parity command loads the retained close for both supported profiles and checks selection only. The paired preview below is limited to the base watchlist. For the old standalone preview use the paired diagnostic from the research directory with the repository environment active.

```sh
python -m delivery_daily_parity --legacy 2026-12-17
```

This read-only wrapper gives both selectors a single retained input snapshot. It reproduced 154 ranked names and matched the 10 saved shortlist names. The original 154-row ranking was never retained. The frozen preview module remains byte-identical for the historical replay. Calling its internal reconstruction directly outside the wrapper still uses the current price loader. Friday's separate ranked diagnostic matched all 164 rows. The independent Daily reference had only 1 verified return and no volatility classification. No broker interaction or change to allocation rules.

## Single price read per review · 19 December 2026 IST

The 301-session audit now passes its adjusted price series to the same review. The second raw close read must match the archive digest admitted during that audit. Repeated calls reload the inputs. No cross-session price cache is used. The standalone warm-up command still returns only its public report.

A local read-only timing sample used the 18 December ranked receipt. Time from entering replay_closing_inputs through close_context and delivery_daily_parity.compare fell from 43.93 s to 35.58 s. The adjusted provider was called twice before (7.74 s and 7.51 s) and once after (7.26 s). The raw archive check still took 17.24 s. Both runs matched the sealed price digest, 164 rankings and 10 shortlisted names, with median 0.530813%. These are individual timings on the same machine, without a claim about average speed or scheduled performance.

[Regression cases](test_delivery_warmup_snapshot.py) cover retained and current inputs, repeat reads, missing adjusted prices, duplicate symbol mappings and a changed closing archive. The next performance check should measure the full account replay across consecutive assessed closes, including the repeated account verification before report display.
