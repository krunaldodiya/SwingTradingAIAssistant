# Daily Rank-first two-close persistence

Policy frozen 17 December 2026 IST before replay. The only new condition is that an opening in the reviewed sleeve must appear in the native industry-capped top ten on both the current close and the immediately preceding scored exchange close. The first scored close has no prior shortlist and can open no new holding. An empty intervening shortlist breaks persistence. The other three sleeves do not need to have reserved or bought the name. Any later review independently checks its immediately prior close.

Use four sleeves with the same daily cycle, raw next-open execution, frozen per-slot weights, native adds and exits, 25/50 bps and ₹10 lakh, across all 2,961 corrected Nifty 500 sessions. Apply the condition to already reserved new-position orders only. Remove an unconfirmed reservation without reallocating its cash or substituting another name. Use dated issuer identities solely to measure actual fresh-company fills and dates. The issuer-limit and top-20 retention studies apply different conditions. The earlier momentum continuity study measures rising sessions as a ranking feature, and the earlier reclaim study uses a price event after review. The repository search located no prior test of this exact two-close rule. [Daily control](NIFTY500_RANK_FIRST_DAILY_ONLY_V1.md) · [Issuer audit](NIFTY500_RANK_FIRST_DAILY_ISSUER_LIMIT_V1.md) · [Signal discovery](NIFTY500_SIGNAL_DISCOVERY.md) · [Pullback study](NIFTY500_PULLBACK_STUDY.md)

## Results

**Reject for promotion.** The two-close rule reduced turnover and fees by about 13% at both costs. All changes in net CAGR, win rate and maximum drawdown were within the one-percentage-point tie band versus plain daily. The raw CAGR and win-rate changes were lower at both costs, and drawdowns still exceeded 25%. [Versioned matched accounts and monthly evidence](nifty500_rank_first_daily_two_close_2026-12-17_v1.json)

| Round-trip cost | Account | Net CAGR | Instrument win rate | Max drawdown | Peak to recovery | Mean exposure | Turnover | Fees |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | Plain daily | 13.44% | 49.48% | 28.70% | 496 sessions | 69.82% | ₹49.40Cr | ₹6.17L |
| 25 bps | Two closes | 12.92% | 48.63% | 28.39% | 702 sessions | 66.40% | ₹42.82Cr | ₹5.35L |
| 50 bps | Plain daily | 10.86% | 47.32% | 31.37% | 545 sessions | 69.79% | ₹41.35Cr | ₹10.34L |
| 50 bps | Two closes | 10.33% | 47.00% | 30.53% | Unrecovered at cutoff | 66.35% | ₹36.04Cr | ₹9.01L |

Plain daily reproduced the frozen NAV and fill digests, metrics, monthly frequency and full per-review execution audit at both costs. All four accounts reconciled and had zero unpriced held sessions and zero flagged unresolved held actions under the available evidence. At 25 bps the worst episode shifted from the September 2018 peak to the February 2024 peak, with recovery taking 702 sessions. At 50 bps the February 2024 peak remained unrecovered on 14 December 2026. Growth through the eleven full calendar years of 2015–2025 was 12.46% → 11.80% at 25 bps and 9.90% → 9.25% at 50 bps. Mean net daily returns declined in rally, sideways and bear regimes at both costs. [Annual and regime details](nifty500_rank_first_daily_two_close_2026-12-17_v1.json)

## Actual buy activity

| Cost | Account | All buy dates | Zero-buy sessions | Fresh-issuer buy dates | Fresh-issuer fills | Median complete-month buy dates / fresh-issuer buy dates |
|---|---|---:|---:|---:|---:|---:|
| 25 bps | Plain daily | 2,860 | 101 | 1,434 | 1,838 | 20 / 10 |
| 25 bps | Two closes | 2,638 | 323 | 1,139 | 1,390 | 18 / 8 |
| 50 bps | Plain daily | 2,861 | 100 | 1,429 | 1,835 | 20 / 10 |
| 50 bps | Two closes | 2,645 | 316 | 1,138 | 1,393 | 18 / 8 |

The two-close condition canceled 2,214 and 2,218 reserved openings. At 25 bps, 299 reviews had no plan and 250 included a two-close veto among their reasons. At 50 bps, those counts were 293 and 244. No-plan reasons can overlap, including insufficient cash, a zero buy delta and the native turnover buffer. In addition to the no-plan closes, 23 and 22 observed opening dates had orders and zero fills, with one initial session before any possible fill. These counts reconcile to 323 and 316 zero-buy sessions. Out of the remaining planned opening orders, 103 and 100 failed their opening checks, including 92 and 88 openings above the original limit. One order per cost fell after the final observed close.

The fresh-issuer day count declined about 20% at each cost. That reduction was larger than the 8% decline in all buy dates. November 2026 illustrates the difference. Both accounts bought on 16 days, while the restricted rule lowered fresh-issuer buy dates from four to three at either cost. December 2026 is reported as partial.

All 228 focused tests passed, including the first-close, nonconsecutive appearance, existing add and no-backfill cases. Evidence SHA-256 `5706dd13a1dab63c3f9fb34851dcd746c4fa980d6e38cc950d957681b70e7cee`.

## Reproduction

```sh
PYTHONHASHSEED=0 PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-rank-first-daily-two-close "$HOME/SwingTradingAIAssistantData"
```

The runner requires the plain daily comparison to reproduce both frozen NAV and fill hashes, the existing monthly buy dates, and the complete daily issuer-audit ledger. The evidence records the daily review and decision hashes, veto counts and actual buy activity by month. A fresh-issuer buy opens a portfolio issuer absent from the held positions at the decision close and from earlier fills at that opening. The monthly count of fresh-issuer buy dates counts each exchange date once. A close with an empty plan is separate from a funded plan whose orders miss the next opening. December 2026 ends on the 14th.

The simulation preserves the corrected archive's historical membership and corporate-action evidence and its prior-close cash and original opening-limit rules. Those assumptions bound the result to the retained historical grid. Modeled costs are the stated round-trip rates. Auction capacity and live execution remain outside this study.
