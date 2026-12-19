# Month-end index membership of daily selections and holdings

[Aggregate results by date](delivery_monthly_identity_v1.json) · [Reproduction](delivery_monthly_identity.py) · [Tests](test_delivery_monthly_identity.py) · [Decision-time limits](delivery_daily_membership_v1.md)

Across the 87 month-ends from January 2015 through March 2022, 1,725 of 1,731 top-pool appearances and 868 of 869 native shortlist appearances matched a dated Nifty 500 security identifier. The only unmatched shortlist selection also appeared in all 4 simulated accounts at the close on 30 December 2016. The other unmatched holding on 28 September 2018 was outside that evening’s shortlist. Neither discrepancy establishes the entry date or the stock’s eligibility when purchased.

| Account | Held security observations | Unmatched | December 2016 share of NAV | September 2018 share of NAV |
|---|---:|---:|---:|---:|
| Rank-First Daily | 1,106 | 2 | 3.42% | 2.77% |
| Selective sizing | 1,106 | 2 | 3.44% | 2.77% |
| Rank-First Daily +25 bp | 1,101 | 2 | 3.44% | 2.78% |
| Selective sizing +25 bp | 1,102 | 2 | 3.41% | 2.79% |

The archive resolved every roster identity on both exception dates. March 2015 and October 2017 each had 1 unresolved roster entry. The 6 pool exceptions occurred in May and November 2015, November and December 2016, and May and June 2021.

Run the reproduction module in the rotation research directory with the verified private histories and original data root. It rebuilds the [monthly bindings](industry_month_end.py), checks each against the frozen receipt, and aligns every account date to the pinned signal panel. The later symbol map translates simulation keys to ISIN only. Combine repeated holdings across allocations and measure their closing value against total account value including cash. The native shortlist is measured before retention and fills. The same evening’s holdings reflect earlier decisions.

These checks cannot detect missing eligible alternatives, certify membership between snapshots or establish publication timing. A high match rate cannot rule out survivorship bias. No extension beyond March 2022 is inferred. Before attributing performance to a membership error, trace the mismatches to dated identifier transitions, effective notices and original entry dates. Further validation requires historical rosters known at decision time.
