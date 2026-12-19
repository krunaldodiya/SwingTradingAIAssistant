# Next-close recheck of unfunded purchases

[Offline runner](delivery_sale_retry.py) · [Tests](test_delivery_sale_retry.py) · [Capital deployment](delivery_deployment_v1.md)

The daily baseline left an average of 9.55% of portfolio equity in proceeds from earlier sales waiting for that allocation's next buying open. Test one opportunity to shorten the wait. Keep the four independent portfolios and their native review order. Continue using the ordinary weak-market and breadth reductions.

1. At the first decision close retain the allocation's actual requested shares less reserved shares. A failed fill of an already funded request is outside scope.
2. After the following open, total only that allocation's executed sales less modeled costs. At that evening's close require the stock in both reviewed baskets. Use current priority. Exclude known vetoes on either date, conflicting orders, missing marks in the retry allocation, or an unresolved issuer or industry. Pending sales release no exposure.
3. Use the smaller of the two target weights and remaining demand after the current holding. Reserve at the lower of the old limit and 103% of today's close. Skip a close above the original limit. Keep the larger cash reserve implied by either basket. Limit spending including charges to the smaller of available room and net proceeds. Maintain the ten-position limit within the allocation. Across the account count marked holdings and outstanding buys against entry limits of 10% per issuer, 25% per industry and two issuers per industry. These checks govern supplementary reservations only.
4. The retry can fill only at the next opening, using the existing volume and action checks. Exclude the last evening without a following opening. Compare synchronized and original control histories, including sale queues, before interpreting trials. Independently match extra fills to reservations and verify daily exposure, annual balances and both cost settings.

Use the frozen synchronized research checkout first on the Python module path, followed by the primary research directory, source tree and project root. The runner takes the primary repository as its original repository argument. It extends the isolated replay after the native observer. No scheduled reports, live orders or broker balances are involved. Actual settlement timing and eligibility in a brokerage account remain unverified.

## Results · 19 December 2026

**Reject the extra buying turn.** [Matched accounts](delivery_sale_retry_v1.json) reproduced the baseline balances, fills, sale obligations and synchronized controls at both costs. Rechecks accounted for 707 purchase fills from 736 reservations at standard costs, but the entire portfolio recorded only 383 additional fills because subsequent trades changed. The standard run reserved supplementary orders on 549 evenings. The stress run recorded 690 such fills from 723 reservations on 525 evenings. Fills include partial quantities. These counts do not represent distinct companies.

| Account | Average invested | Closes at 95–100% | Net CAGR | Closed win rate | Max drawdown | Sessions from low to recovery |
|---|---:|---:|---:|---:|---:|---:|
| Daily | 69.07% | 166 | 13.66% | 46.75% | 26.95% | 119 |
| Recheck | 70.06% | 185 | 13.65% | 46.90% | 27.75% | 120 |
| Daily stressed | 69.02% | 158 | 11.22% | 45.15% | 29.66% | 169 |
| Recheck stressed | 69.95% | 186 | 10.70% | 44.59% | 30.80% | 173 |

The sample includes 2,961 closes from January 2015 through 14 December 2026. Exposure reached the band on 6.25% of standard recheck dates. Gross turnover rose from ₹405.86 million to ₹420.69 million. All four accounts peaked on 7 September 2018 and bottomed on 23 March 2020 in their worst drawdown. Changes in win rate and annual growth fall within the one-point tie range at standard costs. The stressed account exceeds even the conditional 30% limit.

On the matched 2016–25 calendar decade the standard recheck earned 13.58% versus 13.95% in the control. Its two five-year halves returned 7.07% and 20.47% versus 7.44% and 20.86%. Stress returned 10.40% versus 11.49% over the decade. The improvement in exposure does not close the [fund gap](NIFTY500_FUND_PERIODS.md). These are retrospective comparisons with continuing positions.

For the next study, measure how often capital is released by a discretionary replacement for which there is no funded substitute. Separate trims, forced exits and market-risk reductions before trying any change to holding periods. A longer holding period can compound losses and must not override a required sale.
