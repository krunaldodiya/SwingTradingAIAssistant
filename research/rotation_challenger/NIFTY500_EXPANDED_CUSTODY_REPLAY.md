# Expanded quote baseline and held successor accounting

16 December 2026 IST · pinned 2,960-session Nifty 500 historical grid · 2015–14 December 2026

The replay uses the same date-local roster and trailing quote admission as the separate expanded baseline. Successor identity evidence changes the book and valuation for an existing holding. A custody-only successor cannot enter the ranking or be bought unless it independently passes the existing eligibility rules. A transfer never creates a synthetic fill or releases cash. The split and bonus steps are applied once in economic units. Bonus entitlement is marked with the related raw share price but cannot contribute to sell quantity before the documented listing day.

| Event | Economic units per pre-action share | Initially tradable units | Verified custody close | Bonus trading starts |
| --- | ---: | ---: | --- | --- |
| Bajaj Finance, September 2016 split and 1:1 bonus | 10 | 5 | 9 Sep 2016, INE296A01024 | 19 Sep 2016 |
| Laurus Labs, September 2020 split | 5 | 5 | 30 Sep 2020, INE947Q01028 | — |
| Bajaj Finance, June 2025 split and 4:1 bonus | 10 | 2 | 16 Jun 2025, INE296A01032 | 18 Jun 2025 |

For Bajaj Finance the 2016 NSE circular confirms the two action terms, the MSE notice identifies the old and new ISINs, and the issuer annual report confirms 19 September as the bonus listing date. The 2025 NSE action notice confirms the new ten-unit entitlement, and the listing notice and corrigendum document trading from 18 June under the successor ISIN. [2016 NSE terms](https://nsearchives.nseindia.com/content/circulars/FAOP33107.pdf) · [2016 MSE ISIN notice](https://www.msei.in/SX-Content/Circulars/2016/September/Circular-4496.pdf) · [Issuer annual report](https://cms-assets.bajajfinserv.in/is/content/bajajfinance/bajaj-finance-30th-annual-reportpdf?fmt=pdf&scl=1) · [2025 NSE terms](https://nsearchives.nseindia.com/content/circulars/FAOP68547.pdf) · [2025 ISIN notice](https://nsearchives.nseindia.com/content/circulars/CML68472.pdf) · [2025 listing](https://nsearchives.nseindia.com/content/circulars/CML68455.pdf) · [2025 listing corrigendum](https://nsearchives.nseindia.com/content/circulars/CML68469.pdf)

The issuer reports five Laurus shares for each pre-split share. The NSE face-value circular gives 29 September as the effective date. The digest-verified predecessor print on that date and successor print the following session delimit the modeled custody handoff. [Laurus issuer filing](https://www.lauruslabs.com/Investors/PDF/Disclosures/LaurusLabsSplitCorporateAction.pdf) · [NSE listing circular copy](https://www.smifs.com/files/downloads/637348203275074119_CML45582%2003Sep20%20Face%20Value%20Split%20%E2%80%93%20Laurus%20Labs%20Limited%20%28LAURUSLABS%29.pdf)

## Reconciled account results

Both runs eliminate all 4,081 previously unpriced holding observations across 2,542 sessions. No held unresolved non-dividend action remains. The expanded eligible cohort is unchanged at 76 additional ISINs and 79,300 eligible security-sessions under the date-local rule. All three custody handoffs were verified in the archive, and no custody-only ISIN needed to be added to the trading universe.

| Round-trip cost | Corrected unexpanded CAGR / win rate / max drawdown | Corrected expanded CAGR / win rate / max drawdown |
| ---: | ---: | ---: |
| 25 bps | 14.53% / 51.77% / 24.2706% | 15.22% / 53.66% / 24.3078% |
| 50 bps | 13.80% / 50.85% / 24.7828% | 14.18% / 51.82% / 25.0058% |

At 25 bps, the expanded account reaches the 15% fallback floor. Relative to the corrected unexpanded control, the win-rate gain of 1.89 points is material and the CAGR increase of 0.69 points is a practical tie. The 0.04-point drawdown increase also ties. At 50 bps the expanded CAGR is below the fallback floor and the unrounded drawdown of 25.0058% breaches the absolute ceiling. The exact values govern the gate.

At 25 bps, the expanded account raises sideways mean daily return from 3.16 to 4.06 bps and bear return from 4.17 to 4.29 bps, while rally falls from 9.50 to 9.29 bps. At 50 bps, the corresponding changes are 2.95 to 3.86, 3.96 to 3.97 and 9.15 to 8.76 bps. The expanded account remains a membership sensitivity with assumed roster publication timing. Portfolio promotion remains unsupported.

## Reproduce

```bash
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py --nifty500-recovered-successor-baseline "$HOME/SwingTradingAIAssistantData"
```

[Separate replay with retained quote digests and accounting exceptions](nifty500_recovered_successor_baseline.json) · [Preserved zero-mark stress baseline](nifty500_recovered_quote_baseline.json)
