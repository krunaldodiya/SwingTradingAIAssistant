# What did avoiding an industry switch save?

[Aggregate evidence](delivery_peer_switch_v1.json) · [Replay](delivery_peer_switch.py) · [Full portfolio](delivery_sector_hold_v1.md)

On the rally evenings when the trial kept an eligible top-20 holding instead of a proposed same-industry replacement, keeping led on 529 of 932 measured evenings. Average net advantage was 2.24 percentage points over the following 20 sessions. Counting only pairs absent for 20 prior sessions reduced it to 0.77 points, including 0.59 from fees. That is inside the one-point tolerance. Consecutive appearances of the same pair can amplify a persistent price move. Neither estimate is incremental portfolio CAGR.

| Cost and subset | Pairs | Evenings | Keep % | Switch % | Gross edge pp | Fee savings pp | Net edge pp |
|---|---:|---:|---:|---:|---:|---:|---:|
| Standard | 1,436 | 932 | 2.84 | 0.60 | 1.66 | 0.58 | 2.24 |
| Standard, fresh pairs | 436 | 361 | 2.03 | 1.27 | 0.18 | 0.59 | 0.77 |
| Standard, 2016–20 | 751 | 463 | 2.60 | 0.46 | 1.54 | 0.61 | 2.14 |
| Standard, 2021–25 | 534 | 361 | 3.02 | 1.45 | 1.01 | 0.55 | 1.57 |
| Stress | 1,441 | 933 | 2.69 | 0.28 | 1.57 | 0.85 | 2.41 |
| Stress, fresh pairs | 439 | 363 | 1.93 | 0.66 | 0.39 | 0.87 | 1.27 |
| Stress, 2016–20 | 754 | 464 | 2.43 | 0.00 | 1.56 | 0.86 | 2.43 |
| Stress, 2021–25 | 538 | 363 | 2.86 | 1.29 | 0.73 | 0.84 | 1.57 |

## Scope and checks

- Capture target substitutions inside the original daily industry trial before sizing. Require equal industry and target weight, an existing holding, a proposed stock absent in that allocation, and no announced exit veto on either. These are potential replacements. Neither a funded switch nor a superior rank for the proposed name is assumed.
- Start both paths at the next open. Keep incurs a final sale 20 intervals later. Switch incurs an immediate sale, a new purchase and a final sale. Apply standalone delivery charges including each debit and stress of 12.5 basis points per side in stressed runs. Both paths normalize to the same gross opening exposure. For fee rates, use whole shares sized from the lesser of ₹25,000 and the held value at decision close, reserving a 3% price buffer on the new name. Actual quantities, shared debit charges, funding, other orders and intermediate exits require the portfolio replay. This comparison does not spend sale proceeds.
- Use the standalone participation check on each opening and ending leg, the replacement entry ceiling and the existing event screen. Standard exclusions among 1,549 decisions were 54 size, 26 event or block, 23 above limit and 10 missing quote. Stress excluded 57, 26, 23 and 11 respectively. Filtering on available later prices limits generalization. All recorded decisions reconcile to both archived trials.
- Average within evening then across evenings. Fresh means the ordered pair was absent from the prior 20 trading sessions across all allocations, including unscored decisions. The period slices require decision and final open within the indicated years. Net edge was positive in 18 of 21 standard and 19 of 21 stressed starting offsets. These share market history. Rerun with the frozen delivery capacity checkout and original repository argument used by the industry trial.

**Decision.** Keep experimental. Portfolio drawdown still exceeds 25% at both fee levels. Before any new portfolio rule, compare adverse movements through the holding window for fresh versus repeated decisions, including when breadth is weak. Endpoints alone can hide interim losses.
