# Daily account-wide correlation screen

[Replay receipt](delivery_account_correlation_v1.json) · [Runner](delivery_account_correlation.py) · [Industry retention comparison](delivery_sector_hold_v1.md)

**Reject this combined rule.** Across January 2015 through 14 December 2026, most blocked purchases came from incomplete risk inputs. We cannot attribute the performance change to correlation alone.

| Delivery model | Net CAGR | Win rate | Max drawdown | Mean cash | Proposed | Unknown | Correlated |
|---|---:|---:|---:|---:|---:|---:|---:|
| Standard | 12.35% | 46.10% | 27.24% | 37.56% | 9,419 | 3,736 | 57 |
| Extra 25 bp round trip | 10.58% | 43.72% | 28.63% | 37.70% | 9,398 | 3,729 | 58 |

Compared with the industry trial, growth fell from 15.13% and 12.49%. Drawdown improved just 0.11 and 0.59 points, both below the one-point threshold. Both trial accounts ended 633 sessions underwater. No scanner change.

## Reproduction and interpretation

Use the synchronized checkout documented in the [overlap study](delivery_overlap_trim_v1.md) with the primary checkout supplied as the original repository. The predeclared rule is in commit a3eae9c2. Before the successful run the driver fingerprint was pinned to the current deferred-import version after checking the diff against the original overlap run. The receipt records both the driver and current runner plus the return-series helper. Both weak-market and industry controls matched saved balances, fills and metrics at both costs. Industry closing queues also matched.

For each of 2,961 reviews, traverse already funded purchase proposals in existing order. Compare 60 aligned adjusted daily returns ending at decision close across different issuers, including all holdings in the four allocations even with a pending sale, and earlier approved names that evening. Reject if any Pearson coefficient is at least 0.85. Missing issuer, uncertain history, missing aligned bars or constant prices block added exposure. Unknowns take precedence in the counts. One incomplete holding can block several orders. A top-up is compared to other issuers only. No forced sale or same-evening cash recycling. Counts represent proposed orders across a changed path, not lost fills on the original account.

Next isolate the missing-input effect using a matched missing-only control with the same evidence rules. Count affected evenings and separate incomplete candidate data from held names, especially holdings without a current tradable quote. Keep unavailable evidence blocking new risk.
