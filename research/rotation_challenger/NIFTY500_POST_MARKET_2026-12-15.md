# 15 December 2026 post-market comparison

The isolated Nifty 500 replay used the frozen industry-ranked Buffered Breadth rules. The ₹10 lakh paper account ran continuously from 2015 at 25 bps round trip. It reproduced the frozen 14 December CAGR and maximum drawdown, then processed the 15 December session. Marked paper NAV rose 0.68%, from ₹59,13,764.06 to ₹59,53,928.89, with zero modeled fills that day.

| | Original post-market report | Isolated candidate replay |
| --- | --- | --- |
| Completed session | 15 December IST | 15 December IST |
| Universe | Nifty 200. 200 scanned, 164 safety-eligible | October Nifty 500 anchor plus retained notices. 496 eligible marked EQ identities |
| Output | Four insufficient structure diagnostics, eight provisional leadership names, zero qualified. Shared strategy unavailable | 151 Breadth-ranked names, 10-name shortlist, sleeve 0 next-open plan |
| Ranking | 20/60-day provisional leadership setups, with performance ordering within setup tiers | Equal blend of absolute and within-industry momentum ranks over 120/240 sessions, skipping the latest 20 sessions. At most two picks per industry |
| Portfolio | Retained diagnostic and staged paper tracking | Continuous four-sleeve hypothetical account |

Both universe and strategy differ, so their effects are confounded. The original Markdown and scan were read-only. Their evidence handle and digests were verified. [Original report](~/SwingTradingAIAssistantData/daily-scan/report-2026-12-15.md) · [Frozen candidate evidence](nifty500_buffered_post_market_2026-12-15.json)

## Shortlists and sleeve 0

The two shortlists share zero names. The original insufficient diagnostics (MAHABANK, SRF, 360ONE and MOTILALOFS) also share zero names with the candidate shortlist. Market participation was 57.26% above the 50-session average, giving each selected name a 10% target weight within the reviewed sleeve.

| Display rank | Original provisional name | Original name in full Breadth ranking | Candidate shortlist | Dec 15 close | Breadth score |
| ---: | --- | ---: | --- | ---: | ---: |
| 1 | LAURUSLABS | 13 | CUPID | ₹442.25 | 1.0000 |
| 2 | GLENMARK | 71 | ATHERENERG | ₹2,061.00 | 0.9967 |
| 3 | MANKIND | 118 | WELCORP | ₹2,213.20 | 0.9900 |
| 4 | BIOCON | Outside ranked set | RUBICON | ₹2,051.20 | 0.9800 |
| 5 | EICHERMOT | 129 | HFCL | ₹183.15 | 0.9733 |
| 6 | SUNPHARMA | 141 | KALYANKJIL | ₹706.50 | 0.9633 |
| 7 | APOLLOHOSP | 113 | SANSERA | ₹5,413.10 | 0.9621 |
| 8 | LT | 149 | CPPLUS | ₹4,428.00 | 0.9595 |
| 9 | — | — | ACUTAAS | ₹4,189.70 | 0.9558 |
| 10 | — | — | AETHER | ₹1,889.70 | 0.9467 |

Since its 8 December shortlist, the candidate added ACUTAAS, HFCL and KALYANKJIL and dropped LAURUSLABS, LENSKART and WELSPUNLIV. The shortlist gives desired holdings. Existing positions, the buffer and sleeve cash determine the proposed orders. KALYANKJIL entered the shortlist without a new buy. LAURUSLABS ranked 13th and appeared as a sleeve exit. BIOCON and SRF passed the common price/history check and traded above their 200-session averages, but their exact 120/240-session Breadth factors were −11.74% and −14.77%, respectively. The model only ranks positive Breadth factors.

| Paper order | Symbol | Shares | Buy ceiling |
| --- | --- | ---: | ---: |
| Buy | ACUTAAS | 18 | ₹4,315.39 |
| Buy | HFCL | 1 | ₹188.64 |
| Full sleeve exit | ACMESOLAR | 374 | — |
| Full sleeve exit | AEGISLOG | 122 | — |
| Full sleeve exit | LAURUSLABS | 67 | — |
| Full sleeve exit | REDINGTON | 442 | — |

Sleeves 5, 10 and 15 had no rebalance. Sleeve 0 used its existing cash, with no recycling of projected sales at the same open. No orders were sent.

## 16 December intraday observations

All 18 quotes were timestamped **13:10:27 IST on 16 December 2026**. Upstox credentials were unavailable to this process, so the quote read used NSE India’s public equity service. Every quoted prior close matched the archived 15 December EQ close. The intraday quote receipt is separate from the frozen previous-day inputs. [NSE public quote service](https://www.nse.in/nse-mcp) · [Timestamped quote evidence](nifty500_dec16_intraday_watchlist_comparison.json)

| List | Symbol | Open | Prior close | LTP | Since open | Since prior close |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Nifty 500 | CUPID | ₹444.00 | ₹442.25 | ₹444.55 | +0.12% | +0.52% |
| Nifty 500 | ATHERENERG | ₹2,050.70 | ₹2,061.00 | ₹2,045.50 | -0.25% | -0.75% |
| Nifty 500 | WELCORP | ₹2,220.00 | ₹2,213.20 | ₹2,193.60 | -1.19% | -0.89% |
| Nifty 500 | RUBICON | ₹2,060.00 | ₹2,051.20 | ₹2,152.50 | +4.49% | +4.94% |
| Nifty 500 | HFCL | ₹182.99 | ₹183.15 | ₹181.93 | -0.58% | -0.67% |
| Nifty 500 | KALYANKJIL | ₹706.00 | ₹706.50 | ₹705.05 | -0.13% | -0.21% |
| Nifty 500 | SANSERA | ₹5,413.10 | ₹5,413.10 | ₹5,278.00 | -2.50% | -2.50% |
| Nifty 500 | CPPLUS | ₹4,400.00 | ₹4,428.00 | ₹4,382.00 | -0.41% | -1.04% |
| Nifty 500 | ACUTAAS | ₹4,170.00 | ₹4,189.70 | ₹4,235.90 | +1.58% | +1.10% |
| Nifty 500 | AETHER | ₹1,889.90 | ₹1,889.70 | ₹1,909.50 | +1.04% | +1.05% |
| Nifty 200 | LAURUSLABS | ₹2,810.00 | ₹2,826.50 | ₹2,753.90 | -2.00% | -2.57% |
| Nifty 200 | GLENMARK | ₹3,059.10 | ₹3,083.10 | ₹3,121.90 | +2.05% | +1.26% |
| Nifty 200 | MANKIND | ₹2,824.00 | ₹2,822.10 | ₹2,799.20 | -0.88% | -0.81% |
| Nifty 200 | BIOCON | ₹421.00 | ₹421.00 | ₹422.95 | +0.46% | +0.46% |
| Nifty 200 | EICHERMOT | ₹8,471.00 | ₹8,460.00 | ₹8,425.50 | -0.54% | -0.41% |
| Nifty 200 | SUNPHARMA | ₹2,025.00 | ₹2,042.60 | ₹2,061.80 | +1.82% | +0.94% |
| Nifty 200 | APOLLOHOSP | ₹9,517.00 | ₹9,576.50 | ₹9,543.50 | +0.28% | -0.34% |
| Nifty 200 | LT | ₹4,265.90 | ₹4,261.00 | ₹4,327.00 | +1.43% | +1.55% |

The equal-weight stock move since prior close averaged **+0.16%** for the candidate shortlist and **+0.01%** for the original watchlist. Since the open, the averages were **+0.22%** and **+0.33%**. These are descriptive stock moves. The observed ACUTAAS and HFCL opens were below their hypothetical buy ceilings. This quote read does not verify execution.

The **13:16:27 IST** refresh had fresh quotes for all 18 names. The candidate averaged **+0.14% since prior close** and **+0.20% since open**. The original averaged **+0.01%** and **+0.33%**, respectively. ACUTAAS traded at ₹4,238.20 (+1.64% since open and +1.16% since prior close). HFCL traded at ₹181.68 (−0.72% and −0.80%). [Full refreshed quotes](nifty500_dec16_intraday_watchlist_refresh.json)

## Evidence boundary

The 15 December Bhavcopy was captured at 16:45:24 IST with a verified digest. Only that archive was appended to the frozen price grid. The run bounded membership notices by publication date and excluded corporate-action archive files locally dated 16 December or later. The local archive cutoff does not independently establish public notice times or complete corporate-action coverage. The October 2026 constituent and industry anchor matches the historical candidate. Complete historical membership and classification coverage remain open. [Original 15 December Bhavcopy](https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_20261215_F_0000.csv.zip)
