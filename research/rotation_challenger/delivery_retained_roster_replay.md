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
