# Did missing index heavyweights hurt Rank-First Daily?

17 December 2026 · [Video hypothesis](https://www.youtube.com/watch?v=DbM0agqJnPU&t=458s) · [Opening weights](delivery_industry_exposure_v1.md) · [Monthly observations](delivery_industry_forward_v1.json)

All four volume-limited accounts matched their saved balances, fills and exposures. Of 86 intervals from January 2015 to March 2022, September 2019 lacked complete leader price evidence. We excluded it throughout. Publication times for the index tables are unknown. This is a retrospective explanation only.

Mean percentage points per month for the weak-market retention variant with standard delivery costs

| Months | Count | Top ten contribution | Cash contribution | Actual net return minus Nifty 500 TRI |
|---|---:|---:|---:|---:|
| All matched | 85 | −0.017 | −0.350 | +0.031 |
| Rising price index | 51 | +0.041 | −1.401 | −0.901 |
| Other | 34 | −0.104 | +1.228 | +1.429 |

Freeze opening weights for one month. Sum portfolio minus index weights times each opening leader’s split- and bonus-adjusted price return in excess of the price index. Cash earns zero in this diagnostic, so its contribution is minus opening cash weight times the price index return. These partial contributions omit other stocks, intramonth trades, fees and dividends. They cannot reconstruct the actual net gap or predict gains from deploying cash. Market direction is known only afterwards.

Top ten exposure hurt in 41 months and switched from −0.052 points before 2019 to +0.027 thereafter. Across both profiles and cost levels the full sample mean ranged from −0.018 to −0.016. No evidence here for forcing index leaders into the shortlist. Next separate cash required by risk controls from unfilled orders and cash without eligible signals before testing any redeployment.

Run delivery_industry_summary.py next to the saved receipts to verify hashes and print counts, adverse months, mean leader, cash and net contributions, and median leader contribution.
