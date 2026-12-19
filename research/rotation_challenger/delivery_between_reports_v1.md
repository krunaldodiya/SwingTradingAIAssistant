# Purchase dates between membership reports

[Aggregate evidence](delivery_between_reports_v1.json) · [Audit](delivery_between_reports.py) · [Tests](test_delivery_between_reports.py)

Compare each frozen purchase with the last decision close and the surrounding 87 dated index observations. Use both endpoints only for retrospective checks. Count trades separately across allocations. Purchases outside coverage remain unassessed. The histories predate the [2-notice correction](delivery_notice_trial_v1.md).

| Portfolio | Buy fills | Outside window | Exact match | Both adjacent | Earlier only | Later only | Neither |
|---|---:|---:|---:|---:|---:|---:|---:|
| Daily | 7,022 | 2,941 | 191 | 3,857 | 7 | 22 | 4 |
| Daily stress | 7,023 | 2,929 | 190 | 3,871 | 7 | 22 | 4 |
| Selective | 7,032 | 2,962 | 196 | 3,845 | 3 | 22 | 4 |
| Selective stress | 7,031 | 2,953 | 200 | 3,849 | 3 | 22 | 4 |

All 4 accounts had 3 CAIRN purchases already addressed in the isolated replay and 1 further exception. TATASTLBSL appeared at neither end of June 2021 and had been sold by the closing snapshot. Check the 2 June decision and 3 June fill against original notices and identity transitions before inferring eligibility. Neither a missing endpoint nor a match proves daily membership. No later report entered a trading decision.
