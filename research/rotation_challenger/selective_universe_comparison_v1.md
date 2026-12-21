# Selective Sizing across Nifty 200 and Nifty 500 · 20 December 2026 IST

> **Superseded audit checkpoint.** This earlier comparison used Daily retention without the original Selective Sizing sideways + elevated-volatility trigger. It is retained only as history and is **not evidence** for the combined `selective-sizing-pooled` profile. See `selective_sizing_pooled_comparison_v1.md` for the corrected fresh run.

Exploratory reconstructed history · 2015-01-01 through 2026-12-14 · ₹10,00,000 initial cash · no holdings · continuous accounting · standard modeled Angel One delivery tariff and +25 bps round-trip stress.

| Universe | Profile | Extra bps | Net CAGR | Win rate | Max DD | Mean invested | Ending equity ₹ |
|---|---|---:|---:|---:|---:|---:|---:|
| NIFTY_200 | rank-first-daily | 0 | 8.36% | 44.39% | 37.49% | 69.00% | 2,611,350.57 |
| NIFTY_200 | rank-first-daily | 25 | 5.82% | 41.21% | 41.26% | 68.83% | 1,967,041.13 |
| NIFTY_200 | selective-sizing | 0 | 7.09% | 43.14% | 41.48% | 73.38% | 2,267,849.95 |
| NIFTY_200 | selective-sizing | 25 | 2.30% | 39.87% | 53.74% | 73.28% | 1,311,728.95 |
| NIFTY_500 | rank-first-daily | 0 | 13.54% | 46.14% | 25.33% | 67.94% | 4,564,196.09 |
| NIFTY_500 | rank-first-daily | 25 | 10.94% | 44.66% | 29.23% | 67.88% | 3,458,981.34 |
| NIFTY_500 | selective-sizing | 0 | 14.99% | 46.15% | 28.62% | 72.53% | 5,310,758.57 |
| NIFTY_500 | selective-sizing | 25 | 9.59% | 43.23% | 32.23% | 72.50% | 2,988,065.31 |

The corrected 3-notice Nifty 500 parity replay is recorded separately in [selective_universe_parity_v1.json](selective_universe_parity_v1.json) and matched retained evidence full-precision. This symmetric comparison uses the shared membership evidence path; it omits Nifty 500-only notice supplements/recovered-quote additions to keep the universe the only change.

All results are research only. Nifty 200 dated membership coverage is incomplete (1,546 of 2,961 sessions lack a dated list); no promotion, scheduled paper or order change follows.
