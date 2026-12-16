# Dixon split and successor ISIN repair

16 December 2026 IST · Nifty 500 · 1 January 2015 to 14 December 2026 · ₹10 lakh starting NAV

## Evidence and timing

The issuer filing of 8 March 2021 specifies five ₹2 face-value shares for every ₹10 share and a 19 March record date. The exchange circular of 16 March identifies the predecessor and successor ISINs. NSE lists 18 March as the ex-date. The integrated adapter retained both source PDFs with SHA-256 digests `5536f5b16b63c6bdc502ec8c575215a90d74fe57a7e3d5eda5e3d7828e7159fa` and `6909a20177af06c3f8bbd7a781ad56189c79efdd2d59d044c7bf934a8ac82264`. [Issuer filing](https://nsearchives.nseindia.com/corporate/DIXON_08032021162220_IntimationofRecordDate.pdf) · [Exchange ISIN circular](https://www.msei.in/SX-Content/Circulars/2021/March/Circular-10209.pdf) · [NSE corporate actions](https://www.nseindia.in/companies-listing/corporate-filings-actions?symbol=DIXON)

| NSE session | Raw EQ ISIN | Raw open | Raw close | Replay treatment |
| --- | --- | ---: | ---: | --- |
| 17 March 2021 | INE935N01012 | ₹20,721.00 | ₹20,074.95 | Pre-split units |
| 18 March 2021 | INE935N01012 | ₹4,104.90 | ₹4,240.30 | Apply the existing five-for-one multiplier once to the predecessor before marking |
| 19 March 2021 | INE935N01020 | ₹4,233.80 | ₹4,267.25 | Transfer the already-adjusted holding at close and value at the raw successor close |

The repair requires an exact, unambiguous EQ quote match on all three dates and checks that the two raw price histories do not overlap. Both codes are locked for execution on the split and transfer dates. The transition preserves quantity in post-split units, cost basis, any realized profit already accumulated in an open position, and deferred sell quantities. Cash stays unchanged at transfer. Obsolete orders are canceled. New orders use the original eligibility, review, and fill rules. The transfer does not combine either ISIN’s signal history or grant either code index membership. The historical fill ledger keeps raw symbols, prices and quantities. Only the closed-position report normalizes the instrument identity and units retrospectively to compute a continuous position episode.

## Matched replay results

All 20 accounts reconcile to daily and terminal fill-ledger accounting. The two frozen controls and the rank-first notice-prefix arm reproduce their archived metrics at every cost. The repaired lagged-roster rank-first arm no longer has Dixon’s 1,422 unpriced sessions. Across the corrected arms, no holdings were left unpriced under this replay’s missing-mark audit.

| Round-trip cost | Frozen or notice-prefix rank-first CAGR | Lagged rank-first before repair | Lagged rank-first corrected CAGR | Repair effect | Frozen alphabetical CAGR | Lagged alphabetical corrected CAGR |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 25 bps | 17.78% | 13.83% | 14.53% | +0.70 pp | 16.03% | 13.82% |
| 35 bps | 17.50% | 13.53% | 14.18% | +0.65 pp | 15.53% | 13.28% |
| 50 bps | 16.93% | 13.03% | 13.80% | +0.77 pp | 14.85% | 12.80% |
| 100 bps | 14.81% | 10.90% | 11.57% | +0.67 pp | 12.79% | 10.67% |

| Round-trip cost | Frozen rank-first win rate / max drawdown | Lagged rank-first win rate / max drawdown | Frozen alphabetical win rate / max drawdown | Lagged alphabetical win rate / max drawdown |
| ---: | ---: | ---: | ---: | ---: |
| 25 bps | 52.98% / 24.86% | 51.77% / 24.27% | 52.20% / 24.29% | 50.88% / 26.07% |
| 35 bps | 52.59% / 24.80% | 51.83% / 24.41% | 51.32% / 24.24% | 50.94% / 26.51% |
| 50 bps | 51.86% / 24.86% | 50.85% / 24.78% | 51.26% / 24.25% | 50.53% / 27.17% |
| 100 bps | 49.01% / 25.02% | 49.76% / 26.99% | 48.99% / 25.92% | 48.71% / 29.11% |

## What the correction explains

At 25 bps, correcting Dixon raises lagged rank-first ending NAV by ₹357,104 and net CAGR by 0.70 points. The 40 successor shares sold on 24 March, 1 April, 9 April and 19 April 2021 at actual NSE opens under the ordinary review rules. Modeled net proceeds were ₹148,675.42 on ₹144,425.36 of preserved basis. The ending-NAV change also reflects later trading and reinvestment of available cash. It is larger than the direct Dixon proceeds.

After the repair, the 25 bps lagged rank-first CAGR is still 3.25 points below the frozen rank-first account. The 50 bps gap is 3.13 points. The same-basis alphabetical gaps are 2.21 and 2.05 points. These are residual differences between research cohorts with a hypothetical lag on PDFs, incomplete membership notices, roster names outside the price panel, and 909 unresolved sessions using the original fallback. The contribution of actual point-in-time membership remains unknown.

The repaired lagged rank-first arm falls below the 15% fallback CAGR floor at every cost and exceeds 25% drawdown at 100 bps. The lagged alphabetical arm exceeds 25% drawdown at every cost. At 25 bps the repaired lagged rank-first mean daily return is 9.50 bps in rally, 3.16 in sideways and 4.17 in bear sessions, compared with 10.66, 5.29 and 4.18 for frozen rank-first. Its worst rolling 252-session return remains −15.67% versus −14.05%. These comparisons do not establish a candidate for promotion.

## Reproduce

```bash
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py --nifty500-membership-successor-replay "$HOME/SwingTradingAIAssistantData"
PYTHONPATH=.:research/rotation_challenger .venv/bin/pytest -q --no-cov research/rotation_challenger tests/market_data/test_nse_bhavcopy.py
```

[Corrected replay and Dixon raw fills](nifty500_membership_successor_replay.json) · [Preserved original replay](nifty500_membership_return_sensitivity.json) · [Original membership assumptions and coverage](NIFTY500_MEMBERSHIP_RETURN_SENSITIVITY.md)
