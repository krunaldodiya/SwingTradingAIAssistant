# Down-day strength shortlist substitutions

[Aggregate evidence](delivery_shortlist_pairs_v1.json) · [Runner](delivery_shortlist_pairs.py) · [Matched portfolio windows](delivery_resilience_parts_v1.md)

Retain the daily baseline. Over 609 recent matched evenings the replacement stocks underperformed even at equal horizons. This supports a stock selection explanation for part of the weakness. It cannot assign the actual portfolio gap to selection alone.

| Both endpoints within | Evenings | Added net % | Displaced net % | Added win % | Displaced win % | Higher-cost spread pp |
|---|---:|---:|---:|---:|---:|---:|
|2016–25|1962|1.03|0.43|53.39|49.17|+0.60|
|2016–20|912|1.06|−0.50|55.10|47.95|+1.55|
|2021–25|1030|0.89|1.22|51.61|50.40|−0.33|
|2023–25|609|0.58|2.29|51.35|53.19|−1.70|

The first four percentages use standard delivery costs. Twenty sessions from next open to exit open, with an illustrative ₹25,000 budget per name sized at 103% of signal close. Use the existing delivery outcome rules with standalone turnover, no competing orders or account cash constraints. Average equally by name within side then by evening. Across all history 2,651 changed sets include 18 terminal and 299 incomplete evenings excluded for either side (size, events, opening limit or missing quotes). Repeated signals and overlapping horizons remain dependent. Each period excludes boundary-crossing labels. Sixteen of 21 disjoint starting offsets within the decade favored the alternative at each cost level. These offsets share market history. No forward validation or portfolio CAGR is inferred.

Reproduce with the same frozen capacity environment as the linked comparison, substituting delivery_shortlist_pairs.py as entry point in a clean output location. The runner requires exact reference and joint ranking replay matches first. Next check if the relative strength signal displaces stronger upside participation in broad rallies using only decision-close breadth.
