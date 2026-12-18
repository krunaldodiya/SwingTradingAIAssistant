# Did retained stocks suffer smaller interim losses?

[Data](delivery_switch_path_v1.json) · [Runner](delivery_switch_path.py) · [Decision pairs and fee assumptions](delivery_peer_switch_v1.md)

Across 932 matched evenings, retaining the industry peer reduced the **average individual price drawdown** by 1.77 points. This does not establish lower portfolio drawdown. Different stocks reach lows on different dates and the account also holds other stocks. Full simulated portfolio drawdown was 27.35%, above 25%.

| Standard costs | Evenings | Kept decline % | Replacement decline % | Net endpoint advantage pp |
|---|---:|---:|---:|---:|
| All | 932 | 8.90 | 10.67 | 2.24 |
| Fresh pairs | 361 | 8.88 | 10.61 | 0.77 |
| Repeat pairs | 724 | 8.74 | 10.45 | 2.39 |
| Breadth below 50% | 71 | 7.92 | 10.47 | 4.07 |
| Fresh, 2016–20 | 170 | 7.18 | 9.37 | 1.77 |
| Fresh, 2021–25 | 152 | 10.59 | 11.30 | −1.51 |
| Repeat, 2016–20 | 383 | 7.72 | 9.86 | 2.13 |
| Repeat, 2021–25 | 263 | 10.33 | 11.44 | 2.26 |

The fresh-pair endpoint advantage reversed under stress too (+2.26 then −1.06). Thin breadth had just 14 matched dates in 2021–25, with a standard endpoint difference of −0.23 versus +7.16 over 44 earlier dates. A decision evening may contain both fresh and repeated pairs. Neither repetition nor thin breadth alone warrants forcing a sale.

Use the frozen capacity checkout and arguments from the paired study. Require exact reproduction before saving. All 1,436 measured standard pairs and 1,441 stressed pairs had all intermediate marks. Start at the next open, track 20 closes, finish at the next open after those closes. Drawdown is the greatest percentage fall from a running peak across these marks. Adverse movement uses the initial open instead. These are gross price paths, excluding intraday extremes. Endpoint returns include modeled delivery fees. Classify participation at the decision close and repetition before reading subsequent outcomes. Average first within each evening, then across dates. Overlapping windows are dependent.
