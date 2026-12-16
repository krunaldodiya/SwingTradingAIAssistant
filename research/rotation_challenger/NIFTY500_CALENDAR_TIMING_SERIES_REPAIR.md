# Nifty 500 timing replay with EQ-only execution and BE valuation

A BE close can value a position the account already owns. The replay admits a BE mark only for an unambiguous, positive-volume official Bhavcopy print matching the exact earlier EQ ticker and ISIN. It uses that close for valuation and ledger reconciliation. The mark supplies no execution, feature, order-sizing volume, or liquidity data. A holding can exit only at a supported subsequent EQ open. [Original timing matrix](nifty500_calendar_timing_robustness_2026-12-16.json) · [First BE sensitivity](nifty500_calendar_timing_be_marks_2026-12-16.json)

## First BE sensitivity

The older input path also carried BE and other non-admitted bars into the ordinary price panel. The stricter replay removed 54,831 dates across 352 instrument histories, including warm-up data. This broader change affects historical indicators and where an EQ open exists. Return differences versus the original timing study cannot be attributed to the AFFLE valuation fix alone.

At each cost, the repaired account valued AFFLE on all 65 previously missing BE dates. Offset 2 supported scoring. The new trade path also exposed a separate 1,171-session Vardhman Textiles predecessor holding in offset 3 and the 20-sleeve account. Those two arms remain unscored in the first BE sensitivity. Other reported metrics use only independently reconciled accounts.

| Arm | 25 bps CAGR / win rate / max drawdown | 50 bps CAGR / win rate / max drawdown |
|---|---:|---:|
| Offset 0 | 14.15% / 52.62% / 24.54% | 13.12% / 51.98% / 25.22% |
| Offset 1 | 12.59% / 51.49% / 26.48% | 11.49% / 50.75% / 26.78% |
| Offset 2 | 12.05% / 50.37% / 28.65% | 11.12% / 49.38% / 29.85% |
| Offset 3 | Unscored | Unscored |
| Offset 4 | 13.96% / 52.16% / 28.43% | 12.81% / 50.82% / 29.74% |
| 20 sleeves | Unscored | Unscored |

The original eligible scored offsets 0, 1 and 4 each changed under the stricter raw EQ policy. At 25 bps their CAGR changes were −0.16, −0.76 and −0.45 percentage points. At 50 bps they were −0.06, −0.82 and −0.62 points. The first BE artifact records the original comparison deltas, contributed close marks, gross costs, unpriced dates and quantities separately for each account. It remains unchanged by later corrections.

The 24 March 2022 VTL close was ₹539.95 under the old ISIN after its five-for-one split. The next Bhavcopy carried the successor ISIN under the same ticker at ₹543.15. The NSE listing notice and two retained exchange action revisions identify the split and transition. The separate VTL correction uses the already-booked factor and transfers the position at the 25 March close without executing on that transition. [NSE listing circular](https://archives.nseindia.com/content/circulars/CML51707.pdf)

## VTL custody-only replay

The real 25 March successor print’s previous close was ₹539.95, exactly matching the split-adjusted old-ISIN 24 March close. Its own close was ₹543.15. The split was already booked on 24 March. Offset 3 carried 9→45 units at 25 bps and 8→40 at 50 bps. Each 20-sleeve account carried 1→5. Only the resulting units and cost basis moved at the 25 March close, with no transition fill or second split. The holder reconciliation reports zero unpriced sessions across all arms. All previously scored offsets matched their first BE results on the checked ledger and portfolio metrics. [VTL custody-only matrix and source digests](nifty500_calendar_timing_be_vtl_custody_2026-12-16.json)

## Final timing matrix with gap-safe EQ features

Three actual booked actions fell on rows removed from the EQ panel. Newgen (INE619B01017) carries its 12 January 2024 factor of two to the 12 February EQ close used in features. Kitex (INE602G01020) carries its 17 January 2025 factor of three to the 10 March EQ close. JBMA's 8 October 2014 action was on the predecessor's BE series and had no bracketing same-identity retained EQ price path. Its next retained Bhavcopy line uses a different ISIN, still in BE. Neither NEWGEN nor KITEX changed the measured portfolio results after their feature normalization was corrected. Position accounting retained all original effective dates. The audit compares the **actual booked action ledger** with removed rows, so notices for other names do not by themselves establish another correction. [Final timing, feature projections and VTL evidence](nifty500_calendar_timing_be_vtl_eq_scale_2026-12-16.json)

| Arm | Net CAGR at 25 / 50 bps | Instrument win at 25 / 50 bps | Maximum drawdown at 25 / 50 bps |
|---|---:|---:|---:|
| Offset 0 | 14.15% / 13.12% | 52.62% / 51.98% | 24.54% / 25.22% |
| Offset 1 | 12.59% / 11.49% | 51.49% / 50.75% | 26.48% / 26.78% |
| Offset 2 | 12.05% / 11.12% | 50.37% / 49.38% | 28.65% / 29.85% |
| Offset 3 | 14.33% / 13.25% | 49.75% / 49.49% | 22.43% / 23.23% |
| Offset 4 | 13.96% / 12.81% | 52.16% / 50.82% | 28.43% / 29.74% |
| 20 sleeves | 12.55% / 11.62% | 48.99% / 47.99% | 24.77% / 25.14% |

All arms have zero held unpriced sessions and zero flagged unresolved held events under the available evidence. None reaches 15% net CAGR. Four of the five offsets exceed the 25% drawdown ceiling at 50 bps. The corrected offset-0 capture remains the fixed control. The experiment provides no basis for selecting a better phase. Each account's gross costs, exposure, regime results, worst rolling year, drawdown recovery and valid BE close quantities are available in the linked artifacts.

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-calendar-timing-be-vtl-eq-scale "$HOME/SwingTradingAIAssistantData"
```
