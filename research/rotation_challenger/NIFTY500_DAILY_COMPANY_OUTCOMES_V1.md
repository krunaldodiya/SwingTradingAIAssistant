# Daily smaller-position company outcomes

**17 December 2026 IST · Exploratory historical diagnostic**

This compares actual filled **new portfolio-company entries** with **additions to held companies** in the frozen daily Rank-First account with sideways retention and smaller weak-market targets. Existing companies are split into adds to an existing sleeve position and new positions in a different sleeve. The account is replayed unchanged from 2015 through 14 December 2026 at 25 and 50 bps. Company status comes from dated issuer identity and the reconciled prior decision-close holdings across all four sleeves. Unknown identities stay explicit. Neither classifications nor outcome marks change trading logic.

Each scored buy uses its actual filled next-open price and paid entry fee, then the observed EQ close of the twentieth trading session, counting the entry session as one. It includes verified later share changes and cash dividends under the existing historical action eligibility and amounts. It also reserves the modeled terminal exit fee. Ambiguous opening-day entitlements, unresolved actions and forced exits, incomplete price paths, and right-censored observations have separate statuses. The estimate uses a fixed market horizon irrespective of the portfolio's actual earlier sales. Its terminal value is a mark with modeled fees.

Repeated purchases and overlapping 20-session windows can concentrate the result in a few companies or periods. Compare equal-fill means and hit rates with equal-issuer and capital-weighted means. Concentration is summarized by the top five issuers' share of observed fills and their share of absolute issuer-level net P&L. Account selection, timing, regime and trade size may differ between groups.

## Results

Purchases of already-held companies had the higher average net mark per fill when pooled across sleeves, while new-company entries had the higher hit rate and the less negative equal-issuer mean. The pooled advantage came from opens in another sleeve. Adds to the same position had a lower equal-fill mean than new-company entries at both costs. This is descriptive. The same company can generate many fills, and each group selects different companies, review dates and position sizes.

| Round-trip cost | Purchase group | Observed / fills | Equal-fill net mean | Positive after costs | Equal-issuer mean | Cost-weighted mean | Top-five issuers' absolute P&L share |
|---:|---|---:|---:|---:|---:|---:|---:|
| 25 bps | New company | 1,479 / 1,573 | +1.18% | 52.40% | -0.32% | +1.27% | 7.85% |
| 25 bps | Add to existing sleeve position | 2,544 / 2,709 | +0.92% | 49.69% | -0.11% | +0.98% | 13.68% |
| 25 bps | Existing company, new sleeve | 3,422 / 3,630 | +1.79% | 53.24% | -0.19% | +1.83% | 9.34% |
| 25 bps | All existing-company purchases | 5,966 / 6,339 | +1.42% | 51.73% | -0.59% | +1.48% | 9.92% |
| 50 bps | New company | 1,484 / 1,577 | +0.92% | 51.48% | -0.54% | +1.00% | 8.16% |
| 50 bps | Add to existing sleeve position | 2,553 / 2,714 | +0.69% | 48.88% | -0.26% | +0.62% | 12.34% |
| 50 bps | Existing company, new sleeve | 3,412 / 3,624 | +1.59% | 52.40% | -0.46% | +1.69% | 9.55% |
| 50 bps | All existing-company purchases | 5,965 / 6,338 | +1.21% | 50.90% | -0.90% | +1.25% | 9.46% |

At 25 bps, 7,445 of 7,912 buys were observed. The other 467 had 379 action or forced-exit uncertainties, 43 incomplete price paths, 17 opening action entitlements and 28 short terminal windows. At 50 bps, 7,449 of 7,915 were observed. The remaining 466 had 375 action or forced-exit uncertainties, 43 incomplete price paths, 17 opening action entitlements and 31 short terminal windows. The company comparison uses observed fills only. The cohort export retains all of these statuses.

## Reconciliation

Both smaller-position accounts matched the frozen NAV and fill digests. The two private delivery CSVs contain 14,874 and 14,879 rows respectively. Their buy counts match the cohort totals, and their traded values and fees match the frozen ledgers within one paisa. Whole shares and stable security identities were checked on every private row. Research checks included the corporate-action window, censored outcomes, maturity grouping and private file permissions.

The shared runner changed on disk while the replay was in progress. The aggregate receipt identifies the exact archived source loaded by that process. The initially serialized on-disk runner hash was corrected in the metadata after comparison with that archive. Economic results and both private ledgers were left as produced.

Evidence SHA-256 `5476c74c5ba41ee607ed13924089dc716015b717f8a561c4c24785f0bd861e84`. [Anonymized cohort data and comparison](nifty500_daily_company_outcomes_v1.json) · [Exact archived research runner](portfolio_research.daily_company_outcomes_v1.py.gz)

## Calibration handoff

Each round-trip cost row in the JSON contains `filled_20_session_company_outcomes.cohorts`. The records are aggregate counts grouped by `review_date`, `maturity_date`, `original_kind`, and `status`. Each record has `count` and `observed_wins`. Only `observed` rows carry wins, defined as strictly positive after modeled costs. `maturity_date` is null when the twentieth recorded session lies outside the archive. For non-observed groups, zero wins means the labels were unavailable. For a prequential check, include only observed rows whose maturity precedes the new review date. The cohort table contains no symbols, issuer codes, fills, quotes or per-trade return values.

## Private delivery-fee handoff

The explicit combined command `--nifty500-daily-company-outcomes-with-delivery-evidence` adds an owner-only CSV for each frozen cost account under `reports/daily-smaller-position-delivery-fees-v1/` in the dedicated data root. Columns are `date`, `side`, `security_id` (ISIN), `allocation`, `shares` (positive whole shares), `traded_value_inr`, and `original_fee_inr`. Each row is one simulated fill from the verified account. The original fee field is the replay's flat per-side fee. The export is suitable for a separate fee calculation and contains no broker orders or charges.

The separate `--nifty500-daily-delivery-fee-evidence` command retains the same private ledgers without running the horizon diagnostic. Both export paths require cost-matched NAV, fills and account metrics to match the frozen downside baseline. They leave the market-data and operational records untouched.

## Reproduction

```sh
PYTHONHASHSEED=0 PYTHONPATH=.:src .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-daily-company-outcomes "$HOME/SwingTradingAIAssistantData"
```

The replay requires unchanged frozen NAV, fills and metrics before scoring both sets of buys. Historical membership and action-source coverage still constrain the comparison. The diagnostic has no promotion or operational effect.
