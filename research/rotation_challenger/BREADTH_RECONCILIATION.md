# Breadth price-basis reconciliation

This study replays the 2,960 observed sessions from 1 January 2015 to 14 December 2026 at 25, 50 and 100 bps modeled round-trip costs. It uses the existing portfolio research runner and integrated NSE Bhavcopy reader. It takes the 200-name adjusted replay and the 196-name raw replay as the two reference endpoints. Nifty 500 is tested separately on its 475 admitted raw histories. No new downloader was needed.

## What explains the 4.50-point gap?

At 25 bps, removing four constituents explains just **0.36 percentage points** in this ordered comparison. Lowering the adjusted sample to the exact symbol-session history explains another **3.33 points**. On the identical 196-name symbol-session panel, changing the archived OHLCV basis explains **1.93 points**. Aligning the earlier adjusted reference to the paired warm-up, static membership and industry map first adds **1.13 points**. The steps net to a 4.50-point decline. They depend on the order of alignment and do not isolate a causal treatment effect.

| Nifty 200 diagnostic branch | Names | Net CAGR | Change from prior row |
|---|---:|---:|---:|
| Earlier adjusted reference | 200 | 15.89% | — |
| Adjusted, paired warm-up and static universe rules | 200 | 17.03% | +1.13 pp |
| Adjusted, remove the four raw-panel exclusions | 196 | 16.67% | −0.36 pp |
| Adjusted, use identical symbol-session histories | 196 | 13.33% | −3.33 pp |
| Raw, identical symbol-session histories | 196 | 11.40% | −1.93 pp |

The 196-name matched bridge trimmed the beginning of 44 adjusted histories to match their exact-ISIN raw histories. The raw branch then reproduced the original raw reference. The 1.93-point input-data effect captures the change in price and volume convention together with any differences between revisions. It cannot all be assigned to corporate actions.

## Action-aware raw returns

| Universe | Cost | Raw CAGR | After verified actions | Closed-instrument win rate after actions | Max drawdown after actions |
|---|---:|---:|---:|---:|---:|
| Nifty 200 | 25 bps | 11.40% | 12.84% | 52.32% | −24.60% |
| Nifty 200 | 50 bps | 10.37% | 11.98% | 50.43% | −25.97% |
| Nifty 200 | 100 bps | 8.51% | 10.21% | 48.36% | −28.57% |
| Nifty 500 | 25 bps | 10.80% | 12.94% | 51.73% | −26.53% |
| Nifty 500 | 50 bps | 9.73% | 11.97% | 51.16% | −27.30% |
| Nifty 500 | 100 bps | 7.90% | 10.09% | 49.28% | −28.50% |

The scored, eligible cohorts had 41 verified events in Nifty 200 and 68 in Nifty 500. At 25 bps, five and seven respectively changed the quantity of an instrument already held. The action-aware replay lifted Nifty 200 CAGR by 1.45 points and Nifty 500 by 2.14 points. The raw action-aware Nifty 200 result ends 0.49 points below the matched adjusted diagnostic. The 25 bps Nifty 200 run stays within the 25% drawdown ceiling by 0.40 points and overruns it at the higher costs. Neither universe reached 15% CAGR in the action-aware base run.

At 25 bps the unresolved-event stress removes observed price contributions across 13 Nifty 200 and 17 Nifty 500 exposed non-dividend symbol-days. Holding all fills fixed, the respective CAGRs were 15.01% and 15.61%, against 12.84% and 12.94% before the stress. The replay separately logged 209 and 206 dividend symbol-days with a holding before the open. The stress is a measure of sensitivity only. It supplies no verified entitlement bookings.

Nine reference account metrics reproduced to within numerical tolerance. The independent day-by-day fill and cash reconstruction and the terminal instrument ledger agree within ₹0.01. A deterministic sample of 40 action-aware fills matched the Bhavcopy opening prices and had no execution on the affected instrument’s admitted action session. The [reconciliation JSON](breadth_reconciliation.json) includes costs, audit samples, raw and adjusted results, provenance, per-symbol coverage changes, and notice dispositions. The [raw fill ledger](breadth_reconciliation_raw_fills.csv) records executed quantities and prices.

## What changed in the action-aware book

The archived action terms must agree across retained annual revisions, match the instrument’s exact ISIN, and have an effective date with adjacent raw bars. Supported whole-share split or bonus multipliers change units before the ex-date auction. The book retains the same rupee basis, cancels an affected order at that auction and later uses observed raw prices and share quantities. The indicator history uses a separate forward normalization of OHLC and inverse scaling of volume. Earlier indicator input never changes because of a later event. The rupee price floor still uses the raw close. An offline fee-inclusive episode ledger converts already executed transactions to a common unit solely to reconcile positions across unit changes.

The adjusted reference and intermediate adjusted branches are forensic reproductions of the earlier adjusted-price convention. Their hypothetical fills are excluded from the raw fill ledger. The symbol-session matched bridge holds both the security list and available historical bars per security constant. Its price/volume data step still includes any archived revisions and gaps in action or identifier treatment. Do not attribute that entire step to entitlements.

The event-date stress preserves the simulated fills and fees and removes observed price contributions around unresolved non-dividend notices. The stress can include ordinary market moves. It does not calculate distributions, dividends, cash-in-lieu, settlement timing or subsidiary shares. Dividend exposures are counted separately and receive no assumed credit. Retained notices do not verify when information was available to participants or when bonus shares became sellable. Reported raw prices omit taxes and market impact. Exact historical membership is still unavailable.

Use `PYTHONPATH=research/rotation_challenger:. .venv/bin/python research/rotation_challenger/portfolio_research.py <retained-data-root> --reconcile-breadth` from the repository root. The paired study's [frozen archive manifest](universe_sources.json) supplies the session grid, price hashes and snapshot hashes.

For example, four retained notices confirm Reliance’s 1:1 bonus effective 28 October 2024. Bhavcopy reports a ₹2,655.70 close on 25 October and a ₹1,337.00 open on 28 October. For a holder, that opening mark is ₹2,674.00 per pre-event share after doubling the units. The model uses the ₹1,337.00 auction print for any modeled execution at that open, subject to the action-order cancellation rule.
