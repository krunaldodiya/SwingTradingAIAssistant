# Rank-first timing check, 16 December 2026

The [first timing replay](nifty500_calendar_timing_robustness_2026-12-16.json) reproduces the [corrected reference](nifty500_expanded_calendar_restoration.json) at both costs. I checked the reference digest, number of scheduled reviews, fees against turnover and annualized growth from ending wealth for every scored row. All scored rows had zero fractional executions. These checks establish arithmetic consistency only.

| Review shift in sessions | Net CAGR | Win rate | Maximum drawdown | Doubled-cost CAGR | Doubled-cost drawdown |
|---|---:|---:|---:|---:|---:|
| 0 | 14.32% | 52.83% | 24.31% | 13.18% | 25.006% |
| 1 | 13.35% | 52.24% | 26.41% | 12.31% | 26.77% |
| 2 | Unscored | — | — | — | — |
| 3 | 15.01% | 49.75% | 21.89% | 13.91% | 23.30% |
| 4 | 14.41% | 52.74% | 26.58% | 13.43% | 27.77% |
| Daily, 20 sleeves | Unscored | — | — | — | — |

The third-session shift clears the fallback return and risk limits at base costs but gives up 3.08 percentage points of win rate versus the original. Its return gain is under one point and disappears below the 15% floor at doubled costs. Selecting it after reviewing these outcomes would introduce selection bias. Keep the original schedule as a research reference. The two unscored schedules each have 65 sessions with missing valuations at both costs. Any repair needs a new matched replay before conclusions about staggering or the full range of timing dependence.

## Independent verification of valuation inputs

The [65 missing dates](nifty500_calendar_timing_unpriced_2026-12-16.json) coincide across both schedules and both costs. All identify Affle under one ISIN. I read the 65 retained archives plus the adjacent EQ sessions through the existing Bhavcopy adapter, checked each archive digest, and compared the parsed series and close with the single matching raw CSV row. There were no network calls. All 65 had positive volume and a BE close. The [67 dated checks](nifty500_timing_affle_verified_marks_2026-12-16.json) include the transition from EQ on June 8 to BE on June 9 and back to EQ on September 13, 2021. These observations establish valuation inputs only. They do not establish the ability to fill an order in BE.

## First BE replay and adjustment boundary

The [first EQ-only replay](nifty500_calendar_timing_be_marks_2026-12-16.json) also changed the stock selection inputs. Its result cannot be attributed solely to Affle. For offset 2 at both costs, and for the daily account at base cost, the 65 Affle marks match the independently extracted archive digests, prices and volumes. The daily account at doubled cost did not require those Affle marks. The revised offset 3 and daily accounts instead show 1,171 missing valuation sessions for Vardhman Textiles at each cost. March 24, 2022 uses the old ISIN with post-split prices. The new ISIN appears March 25 with the same previous close of ₹539.95.

A separate isolated regression probe used three retained NEWGEN EQ rows and the January 12, 2024 one-for-one bonus. The event day itself was BE. Given the factor of two on that missing date, the original feature builder left February 12 and 13 at raw closes of ₹757.20 and ₹719.35. The expected forward-normalized closes are ₹1,514.40 and ₹1,438.70. September 1, 2023 stays ₹824.95. This is a unit-level reproduction only. Actual portfolio impact requires matching the applied action ledger and rerunning the affected paths. Keep this correction distinct from the VTL custody transition.

## Successor and feature checks

The [custody replay](nifty500_calendar_timing_be_vtl_custody_2026-12-16.json) has 14 scored rows including two duplicated reference controls. The number of VTL shares transferred equals the quantity after the split in all four affected accounts. Offset 3 carried 45 shares at base cost and 40 under stress. The daily account carried five under either cost. I independently checked review counts, CAGR against terminal NAV and gross fees against turnover. No schedule reached 15% at base cost.

The revised normalization function passed the three-row NEWGEN reproduction above, using raw EQ quotes from the existing adapter and the independently specified twofold factor. It maps the adjustment to February 12 for feature calculation only and leaves the earlier close unchanged.

## Final timing results after custody and feature adjustments

The [feature-adjusted matrix](nifty500_calendar_timing_be_vtl_eq_scale_2026-12-16.json) matches the previous custody file digest. Every one of the 14 paired rows has identical summary metrics and ending NAV before and after the feature adjustment. Of seven potential notice dates, three intersected applied factors on removed dates. Two carried forward to a later EQ price within a usable price history, NEWGEN and KITEX. The earlier table above is retained solely for the initial investigation.

| Shift in sessions | CAGR | Win rate | Max drawdown | Doubled-cost CAGR | Doubled-cost win rate | Doubled-cost drawdown |
|---|---:|---:|---:|---:|---:|---:|
| 0 (reference) | 14.15% | 52.62% | 24.54% | 13.12% | 51.98% | 25.22% |
| 1 | 12.59% | 51.49% | 26.48% | 11.49% | 50.75% | 26.78% |
| 2 | 12.05% | 50.37% | 28.65% | 11.12% | 49.38% | 29.85% |
| 3 | 14.33% | 49.75% | 22.43% | 13.25% | 49.49% | 23.23% |
| 4 | 13.96% | 52.16% | 28.43% | 12.81% | 50.82% | 29.74% |
| Daily, 20 sleeves | 12.55% | 48.99% | 24.77% | 11.62% | 47.99% | 25.14% |

Keep the original schedule for the next experiment. The daily alternative changes both review frequency and the capital per sleeve. Under base costs it gives up 1.60 points of CAGR and 3.63 points of win rate with no meaningful drawdown reduction. The three-session shift improved drawdown but lost 2.87 points of win rate. No arm met the fallback return threshold. All figures are retrospective and no phase was chosen by maximizing the observed metrics.
