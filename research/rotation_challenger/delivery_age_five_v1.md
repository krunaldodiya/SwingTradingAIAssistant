# Does strength at the fifth close justify a new exit rule?

[Aggregate data](delivery_age_five_v1.json) · [Runner](delivery_age_five.py) · [Prior payoff study](delivery_episode_payoff_v1.md)

**Decision.** Leave exits unchanged. The groups seldom appeared together, and their relative performance varied by period and account. In the standard industry retention account, across all dates the early gainers averaged +0.42% versus +1.81% for the rest. Limiting the comparison to evenings with both groups reverses the mean ordering. Even there, gainers led on only 17 of 43 evenings.

| Account | Matched evenings | Early gainers | Flat or falling | Median paired difference | Gainers ahead |
|---|---:|---:|---:|---:|---:|
| Daily control | 64 | −0.33% | +0.21% | −1.89 pp | 29 |
| Industry retention | 43 | −0.82% | −1.29% | −1.75 pp | 17 |
| Control under stress | 68 | −1.45% | −0.24% | −1.26 pp | 31 |
| Retention under stress | 37 | −0.55% | −1.43% | −2.53 pp | 15 |

For standard retention, the 19 matched dates fully within 2016–20 averaged +0.71% versus −5.12%. The 18 within 2021–25 averaged −1.78% versus −0.75%. The stress account had different holdings and just 13 later dates. Outcomes overlap, portfolios share history and the dates are selected by completed observations. Do not treat the four accounts as independent confirmations.

## Measurement

Use the full 2015–December 2026 carried accounts from the [industry comparison](delivery_sector_hold_v1.md). Count trading sessions from the first open purchase while the security remains held across allocations. Top-ups and partial sales preserve age. A flat close resets it. Exclude conversions in the five-session window, missing bars and zero volume. At the fifth close compare that close to the initial open. Neither the subsequent sale date nor eventual profitability enters the classification.

Apply the [same forward label](delivery_daytime.py) independently of the actual exit. Model whole shares within ₹25,000 using a 3% maximum gap up, the next open and the open 20 sessions later. Include delivery charges and, for stress, 25 extra basis points per round trip. Apply the standalone participation cap and exclude flagged event, price, capacity and incomplete observations. This asks about subsequent strength under a common hypothetical round trip. An existing holder would not incur a second entry fee simply to keep holding. These returns cannot be used as the realized savings from selling. Equal weight per matched evening after averaging each group within the evening. All-date means instead weight individual measured stocks equally.

Reproduce using the same frozen capacity checkout and original repository argument as the payoff study. The four accounts must reproduce the archived industry comparison. Standard retention measured 475 gainers and 466 others. All 43 paired evenings had complete forward labels for the fifth-close inventory. Exclusions and disjoint starting offsets are retained in the aggregate data.

Next evaluate decisions where the strategy actually has a choice between selling an eligible incumbent and buying an industry peer. Use matched exposure and incremental switching costs, isolate forced exits and avoid selecting cases by eventual holding duration.
