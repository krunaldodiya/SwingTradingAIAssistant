# Rank-first paper probability measurement

17 December 2026 IST · isolated research

The baseline pools only the original Rank-first shortlist slots from native scheduled reviews. A win means a strictly positive net 20-session move at 25 or 50 bps round trip, measured from the eligible next open. The same positive-frequency estimate applies to every rank on a sealed watchlist. A fixed 50% estimate accompanies it on the same observations. Admit historical labels only if their terminal session precedes the watchlist session, and require at least 100 available outcomes across ten review dates. Off-review daily watchlists are a different population from the historical scheduled samples and are reported separately. These are cohort-level research forecasts.

Record only before the verified adjacent opening, from the immutable evening watchlist and its exact symbol/ISIN and rank order. Store a separate receipt and score it from the same retained evidence used by the paper follow-up. Only strictly verified mature 20-session outcomes can enter Brier loss. Missing, unfilled, stale, censored, action-vetoed and provisional observations are excluded and counted. Preserve the original evening and morning workflow artifacts.

## Verified baseline and readiness

At the 17 December 2026 reference cutoff, **5,208** prior mature labels across **589** native scheduled reviews enter the pool. The last eligible maturity was 14 December. The retained raw shortlist also contains 602 uncertain action or exit labels, 58 opens above limit, 22 ineligible entries and 40 right-censored observations. [Frozen native shortlist source](nifty500_full_pool_volatility_diagnostic_2026-12-16.json)

| Round-trip cost | Positive labels | Pooled frequency | Fixed reference |
|---|---:|---:|---:|
| 25 bps | 2,747 | 52.7458% | 50.00% |
| 50 bps | 2,692 | 51.6897% | 50.00% |

The earlier retrospective audit scored the rolling pooled estimate at Brier loss 0.250584 and 0.251080 against 0.250000 for 50% at both costs. The fixed estimate is included on exactly the same eligible prospective outcomes as the empirical pool. Historical 20-session windows overlap, and off-review watchlists may have a different distribution. [Earlier retrospective audit](Rank-first-calibration-2026-12-16.md)

The 16 December watchlist was already past its adjacent opening when checked on 17 December. The recorder refused to create a receipt and the original watchlist and inception retained their hashes. The prospective store contained **zero receipts and zero scored outcomes**. Brier loss is unavailable for both methods. The present action adapter can veto known events but cannot certify a complete no-action window. Consequently even a future matured provisional return cannot qualify with the retained sources. The fully verified scoring route was exercised with synthetic evidence only. [Readiness result and checksums](nifty500_rank_first_paper_probability_readiness_2026-12-17.json)

## Local research commands

Run from the repository root with the established data root. The forecast command uses the local UTC clock for receipt timing and requires the adjacent verified opening to still be ahead. The score command enumerates only the dedicated forecast receipts and recomputes the corresponding follow-ups from retained sources at the current cutoff. It checks the original decision and identity binding again, including all 20 classified sessions and matched post-close price evidence. There is no input flag for a supplied outcome file or a custom forecast timestamp. Existing evening and morning commands neither create these receipts nor read their probabilities.

```sh
PYTHONPATH=.:research/rotation_challenger:src .venv/bin/python \
  research/rotation_challenger/portfolio_research.py --paper-forecast-baseline 2026-12-17

PYTHONPATH=.:research/rotation_challenger:src .venv/bin/python \
  research/rotation_challenger/portfolio_research.py \
  --paper-forecast "$HOME/SwingTradingAIAssistantData" YYYY-MM-DD

PYTHONPATH=.:research/rotation_challenger:src .venv/bin/python \
  research/rotation_challenger/portfolio_research.py \
  --paper-forecast-score "$HOME/SwingTradingAIAssistantData"
```

`YYYY-MM-DD` is the sealed watchlist close date. The new `paper-rank-first-forecast-YYYY-MM-DD.json` file belongs in the existing `paper-observations-v1/rank-first` directory and is retained separately. The synthetic tests exercise a timely receipt, a write that crosses the opening cutoff, substituted ISIN, mismatched source digest, missing intermediate price evidence, late action evidence, and provisional, pending, vetoed and unfilled exclusions. They also verify Brier loss for a synthetic outcome that wins at 25 bps but loses at 50 bps. The focused research and outcome-adapter selection passed **216 tests**. [Implementation](portfolio_research.py) · [Tests](test_practical_gates.py)
