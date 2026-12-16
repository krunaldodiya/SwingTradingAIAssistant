# Entitlement reconciliation before further trials

The 5.19-point result compared a portfolio return with a fixed-fill scenario that removed marked price moves on unresolved event dates. It was a sensitivity rather than an estimate of corporate-action proceeds. This investigation uses actual shareholder terms for a bounded set and keeps exchange prices, action-date market movements and the old comparison intact.

## Replay results

Verified event repairs increase Nifty 500 Fast from 11.50% to 16.18% CAGR on the frozen cohort at ₹10 lakh and 25 bps. Blocking Cupid before its documented inclusion cuts that to 13.69%, still with −30.22% drawdown. The otherwise qualifying 25 bps Nifty 500 Breadth and buffered Breadth rows no longer reach the 15% floor with this check. This is the effect of one membership correction scenario, not a reconstruction of all memberships.

| Nifty 500, ₹10 lakh and 25 bps | Prior CAGR | Corrected frozen CAGR | Cupid-cutoff CAGR | Cupid-cutoff drawdown |
|---|---:|---:|---:|---:|
| swing-growth-v3 | 9.22% | 9.22% | 9.32% | -31.37% |
| swing-growth-v4 | 6.54% | 6.54% | 6.34% | -47.07% |
| fast | 11.50% | 16.18% | 13.69% | -30.22% |
| defensive | 9.21% | 10.56% | 9.61% | -14.18% |
| breadth | 12.94% | 15.51% | 13.65% | -24.48% |
| breadth_buffer | 13.14% | 15.93% | 13.92% | -24.54% |

The Fast unresolved-event sensitivity was +5.19 CAGR points before, +2.62 after the dated bonus repairs on the frozen cohort, and +2.56 with the Cupid cutoff. The refreshed diagnostic only removes price contributions for shares held before the event open and does not alter the reported backtest. Largest remaining signed contributions included ADANIENT on 3 June 2015 (−₹72,761), ENGINERSIN on 30 December 2016 (−₹58,385), and BALKRISIND on 21 December 2017 (−₹45,400). The Adani rows are separately quantified claims and cannot retroactively fill a missing ex-date market value.

The illustrative unsold child basket for Nifty 500 Fast under the cutoff had a ₹10.90 lakh terminal mark. Including it produces a 15.72% terminal-equivalent CAGR, but with 80 sessions where at least one child had no observable mark. The child basket contributed no order financing or sales. A continuous marked drawdown and a qualifying 15% account result cannot be inferred from this endpoint.

The fixed-cohort repairs reran 72 accounts and the Nifty 500 membership sensitivity reran 36. All used previously pinned Bhavcopy sessions and raw OHLC prices, with independent daily and closing ledger checks. Buy and sell activity was barred on the supported bonus lock dates. Thirty-five focused tests passed. [Comparison CSV](resolved_event_comparison.csv) · [Full event repair results](resolved_events.json) · [Cupid cutoff results](resolved_events_cupid_cutoff.json).

## Ranked drivers and what changed

| Rank | Event | Old Nifty 500 Fast stress contribution | Disposition |
|---:|---|---:|---|
| 1 | CUPID, 9 Mar 2026 | −₹256,245 | Verified bonus. Old holdings had a ₹46,035 gain at the observed ex-close after recognizing the share units, before fees or executions. |
| 2 | GODFRYPHLP, 16 Sep 2025 | −₹144,870 | Verified bonus. Equivalent compensated ex-close gain of ₹15,466 on the old holdings. |
| 3 | IEX, 3 Dec 2021 | −₹139,771 | Verified bonus. Equivalent compensated ex-close gain of ₹11,122. |
| 4 | BLS, 8 Dec 2022 | −₹106,733 | Verified bonus. Equivalent compensated ex-close gain of ₹12,770. |
| 5 | ADANIENT, 3 Jun 2015 | −₹72,761 | Verified in-kind claims to port, power and transmission shares. No inferred ex-date child price. |
| 6 | ENGINERSIN, 30 Dec 2016 | −₹58,385 | Issuer confirms 1:1 and allotment on 3 Jan 2017. Exact trading release could not be verified. |
| 7 | BLS, 13 May 2022 | −₹57,498 | Verified bonus. Equivalent compensated ex-close gain of ₹3,928. |
| 8 | BEL, 15 Sep 2022 | −₹46,084 | NSE confirms ratio and ex-date. Issuer confirms allotment. Exact trading release could not be verified. |

The stress amounts are the previously removed signed price contributions, not amounts owed. The compensated moves compare the old held quantity at the preceding close with the verified new quantity at the actual ex-close. They deliberately preserve the market gain or loss. The full [ranked export](event_impact_rank.csv) classifies all 21 driver days. One GAIL row included a new ex-date entry with no pre-open holdings and therefore no entitlement on that trade. The residual diagnostic now excludes new-entry P&L on ex dates, while the actual replay keeps every observed move. The surviving diagnostic measures held parent price-move sensitivity only, so the old and refreshed stress statistics differ in both holdings and treatment of newly opened positions.

For Engineers India see the [issuer record-date letter](https://engineersindia.com/storage/2019/01/Intimation-dt-16.12.2016-Record-date-for-bonus-issue.pdf) and [allotment confirmation](https://engineersindia.com/storage/2019/01/Annual_Report_2016-17.pdf#page=152). For BEL see the [NSE ex-date notice](https://archives.nseindia.com/content/circulars/FAOP53683.pdf) and [issuer allotment filing](https://nsearchives.nseindia.com/corporate/BEL_19092022124218_NSE.pdf). ONGC, ASTRAL and UPL require fractional settlement. Rights notices for SOBHA, INDHOTEL and DEEPAKFERT do not establish that the accounts subscribed to or sold rights.

## Verified repairs

The affected annual NSE notices list a different ISIN than the raw trading archive and listing evidence. Each repair is confined to one issuer and ex-date, requires the same factor and notice identifier in each retained revision, matches the documented exchange security, and checks adjacent raw bars and the first permitted session. The modeled holdings receive the economically equivalent share quantity at ex-date for valuation, while all orders in the name are blocked until the documented resumption. This applies a conservative block to existing as well as newly issued shares. BLS uses the first observed session after the issuer-reported trading approval date, avoiding an inferred intraday approval time. No order is priced on an adjusted series.

| Issuer | Ex-date | Units after bonus per original share | Earliest modeled orders | Sources |
|---|---|---:|---|---|
| CUPID | 2026-03-09 | 5 | 2026-03-11 | [NSE trading circular](https://nsearchives.nseindia.com/content/circulars/CML73156.pdf), [issuer filing](https://nsearchives.nseindia.com/corporate/CUPID_15052026182742_BM_Outcome_FR.pdf) |
| GODFRYPHLP | 2025-09-16 | 3 | 2025-09-18 | [NSE listing circular](https://nsearchives.nseindia.com/content/circulars/CML70099.pdf), retained NSE 2:1 notice |
| IEX | 2021-12-03 | 3 | 2021-12-13 | [NSE ex-date and ratio](https://archives.nseindia.com/content/circulars/FAOP50384.pdf), [issuer annual report](https://www.bseindia.com/bseplus/AnnualReport/540750/74089540750.pdf#page=130) |
| BLS | 2022-12-08 | 2 | 2022-12-22 | [issuer annual report](https://demo.blsinternational.com/assets/pdf/shareholder-general-meetings/annual-general-meeting/39th/Annual-Report-For-FY2022-23.pdf#page=69), retained NSE 1:1 notice |
| BLS | 2022-05-13 | 2 | 2022-05-27 | [issuer annual report](https://demo.blsinternational.com/assets/pdf/shareholder-general-meetings/annual-general-meeting/39th/Annual-Report-For-FY2022-23.pdf#page=69), retained NSE 1:1 notice |

## In-kind claims

The replay records separate issuer-specific claims for the 2015 ADANIENT distribution, the 2018 Adani Gas separation, and the 2026 Vedanta separation. A separate value overlay marks only supported whole-share quantities at observed raw closes from the documented trading window. The portfolio retains the children through the cutoff with zero modeled sales. Their marks do not fund new orders and do not enter parent win rates. Unlisted or missing marks remain unresolved rather than carrying a later print backward. Fractional claims have quantities only and no fabricated cash-in-lieu. The overlay reports a terminal marked sensitivity when every whole-share claim has a terminal quote. It does not report a full-action drawdown when intervening marks are unavailable.

- The 2015 Adani scheme specifies 14,123 port shares and 18,596 power shares per 10,000 parent shares, plus one transmission share per original share. The original issuer filing states the ratios, corroborated by reporting on the June admission of port and power shares. NSE separately lists Adani Transmission from 31 July. The Adani Power child mark follows the documented 2025 five-for-one split and ISIN change. [Scheme announcement](https://bsmedia.business-standard.com/_media/bs/data/announcements/bse/30012015/Adani_Enterprises_Ltd2_300115.pdf#page=2) · [Port and power trading date](https://www.business-standard.com/article/news-cm/adani-ports-sez-and-adani-power-slip-after-listing-of-fresh-shares-115061600281_1.html) · [Transmission listing](https://nsearchives.nseindia.com/content/circulars/CML30372.pdf) · [Power ISIN change and split](https://nsearchives.nseindia.com/content/circulars/CML70203.pdf)
- The Adani Gas separation allotted one resulting share per parent share, with the resulting stock listed on 5 November 2018. [Issuer apportionment filing](https://www.adanienterprises.com/-/media/project/enterprises/investors/corporate-governance/scheme-of-arrangement-between-ael-and-agel/demerger-cost-apportionment.pdf) · [Issuer listing announcement](https://www.adani.com/newsroom/media-releases/adani-gas-ltd-gets-listed-slated-to-be-the-largest-cgd-company-in-india)
- The Vedanta scheme provides one share of each of the four resulting companies per parent share, with a 1 May 2026 record and effective date and retained raw ex-day identified as 30 April. Bhavcopy confirms prices for each resulting security on 15 June. [Issuer effective-date and ratio filing](https://www.vedantalimited.com/uploads/shareholder-information/scheme-arrangement/VEDLSEIntimationRecordDate20April2026signed.pdf) · [NSE listing follow-up](https://nsearchives.nseindia.com/content/circulars/CML74703.pdf) · [Vedanta Power listing confirmation](https://nsearchives.nseindia.com/corporate/VedantaPower_23092026152313_VPLPostalBallotNotice23062026Signed.pdf)

## Historical index membership

Official replacements can be recovered as dated deltas. The December 2015 Nifty 500 notice removes FRL and MANDHANA and adds ARVIND and GAYAPROJ. The August 2024 notice removes TATAMTRDVR from both target indices. The March 2024 notice revokes an announced IREDA inclusion, and the 2020 archive contains a rebalancing deferral. These cases require preserving announced, revoked and effective states rather than replaying a calendar rule blindly. A complete release inventory against authenticated anchor snapshots, reverse-and-forward membership reconciliation, symbol histories and prices for entrants and exits have not been verified. The paired cohorts remain frozen. [December 2015 notice](https://niftyindices.com/Press_Release/ind_prs07122015.pdf) · [March 2024 correction](https://www.niftyindices.com/Press_Release/ind_prs19032024.pdf) · [August 2024 removal](https://www.niftyindices.com/Press_Release/ind_prs23082024_1.pdf) · [Official archive](https://www.niftyindices.com/press-release?date=2020)

The additional Adani Green award is independently confirmed at 761 shares per 1,000, with listing on 18 June 2018. The affected archived accounts carried parent fills on the ex-date. The [AGEL timing audit](resolved_events_agel_claims.json) flags 48 accounts and records no supported entitlement value for them until ex-date eligibility and fill ordering are independently established. [Issuer award and listing evidence](https://www.adanigreenenergy.com/-/media/Project/GreenEnergy/Investor-Downloads/Annual-Reports/FY19.pdf#page=41).

The [dated index examples](official_membership_examples.csv) contain 78 sampled notice rows. All 68 September 2026 addition/removal rows match the retained October constituent snapshots. The official broad-index notice adds CUPID to Nifty 500 effective 30 September 2026. A fund's March 31 disclosure independently places CUPID in Nifty Microcap 250, which excludes Nifty 500 stocks. This is a concrete challenge to the retrospective March trade. The bounded sensitivity removes the name from ranking and breadth before the documented September addition, and retains its pre-membership price history for features after admission. It does not admit a complete dated universe. [September NSE release](https://www.niftyindices.com/Press_Release/ind_prs10082026.pdf) · [March fund index composition](https://www.motilaloswalmf.com/content/dam/motilal-mf/downloads/mf/sid/2026/may/SID_Motilal%20Oswal%20Nifty%20Microcap%20250%20Index%20Fund.pdf#page=57)

Run the existing command `PYTHONPATH=research/rotation_challenger:. .venv/bin/python research/rotation_challenger/portfolio_research.py <retained-data-root> --resolve-events`. The full comparison keeps the same session grid, raw provider archive, current static cohorts, six profiles, ₹10 lakh and ₹25 lakh balances and 25, 50 and 100 bps costs.
