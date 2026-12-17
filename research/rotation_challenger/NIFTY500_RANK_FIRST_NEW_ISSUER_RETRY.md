# Rank-first original-limit retry for unheld issuers

17 December 2026 IST · isolated retrospective research. This tests the final predeclared PRD risk rule on the 2,961 corrected Nifty 500 sessions from 1 January 2015 to 14 December 2026, with ₹10 lakh, four native sleeves, and 25 and 50 bps round-trip costs. The native and unrestricted controls must reproduce their complete prior accounts, including the unrestricted opportunity ledger and both fill and NAV digests. [Original-limit retry protocol and evidence](NIFTY500_RANK_FIRST_CASH_SHORTFALL_RETRY.md)

At the supplemental decision close, check holdings, pending buys and pending sales across all four sleeves. A pending sale provides no release of issuer capacity. A supplemental reservation consumes its issuer immediately. Use the issuer code in characters 4–7 of the historically bound Indian equity ISIN so a changed ticker or separate share class cannot create a new issuer. A binding becomes available at the first admitted quote for that replay security. Use the verified custody transfers already applied by the native replay, and fail closed if the candidate or an occupied position or reservation cannot be resolved. [NSDL issuer-code instructions](https://nsdl.co.in/downloadables/pdf/19%20Circular%20Instructions%20for%20preparation%20of%20Upload%20File.pdf#page=1)

All other review, funding, price-limit, order, exposure and risk rules come from the original retry. Count an issuer veto only after the ordinary retry has passed its other checks, including sufficient funds and exposure room. Count each rejected order once. An order can have more than one occupancy reason. The receipts compare against the original risk ceiling, with exactly 25% failing this trial's rule. The underlying reconstruction relies on incomplete dated membership and retained corporate-action evidence. Buy funding follows the historical ledger convention and does not prove live settlement or auction capacity.

## Results

**Reject for promotion.** The issuer restriction reduced maximum drawdown by 1.07 and 1.21 points versus the unrestricted retry while giving up 1.09 and 1.06 points of net CAGR and 1.22 and 1.23 points of win rate. Drawdown passed the strict 25% ceiling at 25 bps and failed at 50 bps. Relative to native Rank-first, the gains of 0.75 and 0.73 points of CAGR were practical ties. Both costs remained below the 15% fallback. [Compact matched evidence](nifty500_rank_first_new_issuer_retry_2026-12-17.json)

| Round-trip cost | Arm | Net CAGR | Closed instrument win rate | Max drawdown | Peak to recovery | Mean exposure | New instrument entries | Turnover | Fees |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | Native | 14.15% | 52.62% | 24.54% | 478 sessions | 62.18% | 815 | ₹19.03Cr | ₹2.38L |
| 25 bps | Unrestricted retry | 15.99% | 53.43% | 25.76% | 494 sessions | 71.40% | 887 | ₹26.86Cr | ₹3.36L |
| 25 bps | New issuer only | 14.90% | 52.22% | 24.69% | 462 sessions | 64.23% | 915 | ₹21.19Cr | ₹2.65L |
| 50 bps | Native | 13.12% | 51.98% | 25.22% | 491 sessions | 62.21% | 821 | ₹17.82Cr | ₹4.45L |
| 50 bps | Unrestricted retry | 14.91% | 52.34% | 26.99% | 496 sessions | 71.59% | 888 | ₹24.93Cr | ₹6.23L |
| 50 bps | New issuer only | 13.85% | 51.11% | 25.78% | 479 sessions | 64.20% | 911 | ₹19.82Cr | ₹4.95L |

The native and unrestricted controls reproduced exactly at both costs. All six accounts reconciled with zero unpriced held sessions or flagged unresolved held events under the available replay evidence. The restricted account recovered from the same July 2024 peak and March 2025 trough as native, 16 and 12 sessions sooner from peak. Its worst rolling 252-session return was −15.81% and −17.81%, compared with native −15.65% and −16.69%. Compounding full calendar years 2015–2025 alone puts annualized growth at 14.36% and 13.28% for the restriction, against 13.52% and 12.49% for native and 15.50% and 14.43% unrestricted. The 2026 year ends 14 December in the full comparison.

| Cost | Restricted opportunities | Issuer vetoes, partial / wholly denied | Restricted fills, partial / wholly denied | Unrestricted fills | Restricted buy notional |
|---|---:|---:|---:|---:|---:|
| 25 bps | 1,432 | 468 / 425 | 1 / 230 | 1,248 | ₹1.14Cr |
| 50 bps | 1,424 | 471 / 424 | 1 / 224 | 1,261 | ₹1.07Cr |

All 893 and 895 issuer vetoes were due to holdings. Pending buys and pending sales caused no additional issuer vetoes on these runs, and the focused fixtures verify both cases. There were zero unknown-identity vetoes. The fills are supplemental sleeve orders. Changes in later cash and holdings mean their counts cannot be used to infer the change in new account-level entries one for one.

| Prior-close regime | Sessions | Mean daily net bps at 25 bps, native / unrestricted / restricted | At 50 bps |
|---|---:|---:|---:|
| Rally | 1,193 | 8.28 / 9.12 / 8.70 | 7.88 / 8.66 / 8.33 |
| Sideways | 945 | 3.78 / 3.70 / 4.00 | 3.44 / 3.19 / 3.47 |
| Bear | 823 | 4.81 / 6.53 / 4.97 | 4.45 / 6.45 / 4.78 |

The issuer restriction preserved some of the unrestricted rally gain and gave back most of its improvement in bear-period returns. It also improved average sideways returns at both costs relative to each control. These regime averages describe the continuous accounts across shared session labels. They do not isolate the counterfactual contribution of any individual retry.

All 207 focused research tests passed. Evidence SHA-256 `fd39d7a18af3c4c8925c15252cbdaeaab86186cfc65124c960b06a375981eaed`.

## Reproduction

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-rank-first-new-issuer-retry "$HOME/SwingTradingAIAssistantData"
```

The existing runner reads the corrected archive and writes a separate derived report. The older receipt and its exact runner and engine remain reproducible from Git revision `0fb8b3336d8bdba4088c0c27d975898a73ae828f`.
