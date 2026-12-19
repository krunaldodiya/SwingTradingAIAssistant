# Tata Steel BSL eligibility on 2 June 2021

The [22 April 2021 Nifty Indices announcement](https://www.niftyindices.com/Press_Release/ind_prs22042021.pdf) removed GHCL and Tata Steel BSL from the Nifty 500 effective 29 April 2021. Burger King India and Infibeam Avenues joined on the same date. Treat the changes as a group. The release also covers other indices, which this check excludes.

The [frozen purchase audit](delivery_between_reports_v1.md) identified a 2 June selection based on the 31 March roster. All 4 accounts bought Tata Steel BSL on 3 June and exited on 9 June. The position closed between consecutive observations. The loss after costs was ₹559.88 under selective sizing and ₹920.40 under Daily at standard costs. The effect on a replay with replacement purchases remains unknown.

[Source validation](delivery_april_notice.py) pins the notice and checks all 4 security identifiers against the 28 and 29 April exchange sessions. It separately verifies the identifier on the decision and fill dates. Store the linked PDF by its original basename in the same dedicated notice directory as the [earlier evidence](delivery_notice_supplement_v1.md). The isolated amendment covers 25 sessions with an older roster from 29 April through 3 June. It leaves the original ledger and the 2-notice comparison unchanged. No aggregate improvement is inferred. [Reconciled episodes](delivery_april_notice_v1.json) · [Boundary and isolation tests](test_delivery_april_notice.py)

Next compare eligibility, rankings, fills and full-account performance with all 3 releases, using the 2-notice results as controls. Check purchases on revised paths independently because the first 2 corrections can change later trades.
