# Signal and exit tests declared before the run

Test two separate changes per family. Hold allocation, cost model, review cadence and maximum positions fixed.

- Signal test divides each family's existing positive momentum score by the greater of 0.5% and the root mean squared negative daily return over the last 60 closes. It uses the same eligibility and sector cap.
- Exit test exits a holding when its completed close is below the 50-session average. It precommits a sell for the next open. A name below that average cannot be bought at a scheduled review. Freed cash stays idle until the next scheduled review.

Compare each of the six trials with its family and V3/V4 over the full 2015–2026 window at 25, 50 and 100 bps. No combinations or threshold search. The panel has already been examined in earlier studies. Results count fee-inclusive instrument episodes and use the same frozen retained data.

## Action-aware follow-up · 16 December 2026

A pre-run decomposition of negative closed episode P&L showed ₹3.41m/₹4.23m of losses for Fast on Nifty 200/Nifty 500. The biggest loss industry was Capital Goods on Nifty 200 (₹661k) and Financial Services on Nifty 500 (₹663k). Financial Services also led negative closed-episode P&L for Breadth and Defensive. Losses closed within 28 calendar days accounted for ₹106k/₹193k of Fast losses. These are descriptive sums, without adjustment for exposure or the profitable episodes in the same industry.

Freeze three separate ablations for each of Fast, Breadth and Defensive. Keep family exposure weights, basic eligibility and four sleeves unchanged except where the named rule acts. Use ₹10 lakh, both frozen universes, the same corporate-action treatment and 25/50/100 bps. No combinations, parameter search or exclusions of individual issuers based on realized performance.

- Persistent leadership requires positive as-of returns over each of 20, 60 and 120 closes, then uses the existing family score and ranking.
- Tighter industry cap allows only one name per industry in each sleeve, compared with the default two. It does not impose a pooled cap across sleeves.
- Peak-close exit schedules an entire holding for the next open when its action-normalized close is at least 15% below its highest observed close while held. It cannot buy back that same name on the triggering review. Sizing stays fixed and proceeds do not fund extra trades before a scheduled review.

Compare each candidate separately with its family and V3/V4 using the one-point rule and the absolute drawdown ceiling. Report 20-session leadership outcomes on actual flat-to-long positions, censored at the end, alongside realized P&L and industry exposure. All years were previously inspected and all results are exploratory.
