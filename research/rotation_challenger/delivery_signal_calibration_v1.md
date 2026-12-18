# Twenty-session shortlist forecasts

[Runner](delivery_signal_calibration.py) · [Counts and reliability bins](delivery_signal_calibration_v1.json) · [Completed trade comparison](delivery_year_calibration.md)

Keep probabilities out of position sizing. For each native shortlist appearance, measure a hypothetical delivery round trip at the next open and the open twenty sessions later. Use the same ₹25,000 sizing reference, 3% opening limit, standalone liquidity check and exclusions as the [paired diagnostic](delivery_shortlist_pairs_v1.md). Across full history 29,588 appearances include 28,251 measurable outcomes, 384 above limit, 250 too expensive for one share, 283 event or block exclusions, 210 missing quotes and 210 terminal cases. Exclusions are mutually exclusive by first check. These are isolated hypothetical outcomes with repeated companies and overlapping intervals.

The expanding rates use only measurable outcomes whose exit predates the decision. Compare pooled, first five versus remaining rank, and liquid-cohort twenty-session market regimes. Each method needs 100 prior observations across ten decision dates. Use identical scored rows and require both decision and exit within each evaluation window. Earlier outcomes including 2015 may train later estimates. Probability bin keys use the integer part of ten times the forecast.

| Window | Cost | Scored | Positive | Pooled Brier | Rank Brier | Regime Brier |
|---|---|---:|---:|---:|---:|---:|
| 2016–25 | Standard | 23659 | 51.41% | .250834 | .250829 | .251835 |
| 2016–20 | Standard | 11757 | 52.33% | .251011 | .251243 | .252540 |
| 2021–25 | Standard | 11692 | 50.37% | .250715 | .250472 | .251220 |
| 2016–25 | Stressed | 23659 | 50.45% | .251003 | .251008 | .251971 |
| 2016–20 | Stressed | 11757 | 51.23% | .251404 | .251632 | .252894 |
| 2021–25 | Stressed | 11692 | 49.57% | .250631 | .250409 | .251104 |

Lower is better. A constant half scores .25 in every row. The standard rank forecast averaged 51.75%, close to the decade outcome while still missing individual outcomes. No strategy change or independent walk-forward claim. The frozen capacity replay matched the complete split control before evaluation. Next check whether repeated appearances overstate predictability by restricting to first appearances after a full horizon away.
