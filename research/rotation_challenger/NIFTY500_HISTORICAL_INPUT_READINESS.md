# Nifty 500 historical input readiness

16 December 2026 IST · market-data storage under `~/SwingTradingAIAssistantData`

## Cached quote and identity recovery

The bounded coverage audit matched the archived lagged-roster sources before notice transitions to the fixed 3,204-session raw archive, including warm-up. Across 2,050 covered dates it found 87 candidate ISINs outside the October-snapshot or recognized notice-name criteria. Those source rosters contain 82,800 such security-session observations. Digest-verified Bhavcopies supply an unambiguous positive-volume EQ quote on 81,350 observations for 77 ISINs. Of those, 79,300 observations across 76 ISINs have 241 consecutive usable sessions. This is an identity and quote census. The lag used for monthly rosters still assumes public availability. No raw price was copied into the report. [Per-ISIN census](nifty500_retained_roster_bar_recovery.json)

## Date-local expanded baseline

The separate expansion applied the active dated source roster, the exact current EQ ISIN and 241 consecutive observed sessions through the decision date. It did not require an unbroken life through December 2026 or a stable future ticker. Prefix tests verify that later gaps cannot change earlier eligibility. The account adds 79,300 eligible security-sessions across 76 ISINs. At either cost the simulation made 150 buy fills in 26 additional identities.

Both expanded accounts remain **inconclusive for comparison**. There are 2,542 sessions with at least one unpriced holding and 4,081 unpriced instrument-sessions. The two affected predecessor holdings are Bajaj Finance and Laurus Labs. The event audit also flags two unresolved dates while Bajaj Finance was held. No future disappearance was used to drop a historical candidate or erase the gap. The displayed 13.82% and 12.93% zero-mark CAGRs at 25 and 50 bps are diagnostics. They cannot establish an economic return difference from the prior corrected lagged account. [Expanded baseline and exception evidence](nifty500_recovered_quote_baseline.json)

The [separate subsequent custody replay](NIFTY500_EXPANDED_CUSTODY_REPLAY.md) resolves those held gaps. The original zero-mark baseline remains archived.

## Training inputs

The approved integrated Bhavcopy adapter fetched 611 missing exchange archives into the established raw cache. Each official response matched the SHA-256 of the previously retained archive, parsed with a contemporaneous ISIN, and was then stored. The dedicated cache now begins 22 June 2011 and has 876 pre-2015 records, including 130 in 2011, 252 in 2012, 250 in 2013 and 244 in 2014. A separate cache reread verified 1,201,155 positive-volume EQ rows across these files, with at least one valid row for every date. These are independently observed exchange archive dates. An authoritative full historical calendar and point-in-time membership are separate requirements. [Per-date download and verification statuses](nifty500_pre2015_archive_readiness.json)

An official monthly-archive probe retained 18 older full 500-name tables from May 2013 through November 2014. February 2014 has no Nifty 500 report. Two sampled ZIPs had no Nifty 500 table and eight earlier requests returned invalid archives. The reports prove the roster on their printed dates and do not establish when traders first saw them. They remain outside the frozen scored inputs. Earlier retained raw archives contain 859 observed sessions without an ISIN column in 2008 through the first part of 2011. Those dates need independent contemporaneous identity evidence before instrument histories can be admitted. The 2009–13 training and 2014 validation standard with 252 earlier warm-up sessions remains unmet. No walk-forward scoring was attempted.

## Broker cross-check

The existing Upstox V3 daily adapter is implemented. The dedicated read-only catalog returned zero canonical and zero provisional candle partitions, and no Upstox provider/source directory was present. The direct research process had no Upstox injection. The approved Doppler wrapper under the repository scope supplied the configured credential to the child process. The existing V3 historical client then returned HTTP 200 with three daily candles for 10–14 July, including the 13 July target session. The probe emitted status and session coverage only. It persisted no raw broker payload or credential.

The bounded candidate was Reliance EQ, ISIN INE002A01018, on 13 July 2020. The retained NSE source has the same exact trading ISIN on 10 and 14 July. The 13 July NSE file is present with a valid stored digest but supplies zero admitted rows and quarantines RELIANCE. The frozen study excludes that date. The Upstox candle is independent session-coverage evidence only. The NSE archive itself contains the RELIANCE row with the legacy date text 13-Jul-20. The pinned parser quarantined that date format, and the frozen account still excludes the session. The existing Angel One connector supplies portfolio data and has no historical candle route.

## NSE legacy timestamp repair

The pinned study excludes 13 July 2020. The source ZIP contains an exchange CSV member named for the full requested date. The rows use a two-digit year in the month-name timestamp. The revised adapter accepts that representation only when both the archive-member basename and timestamp match the exact requested date. It keeps the existing four-digit parsing, raw cache digest validation and wrong-date quarantine. It does not use a two-digit-year century pivot.

All 2,471 legacy ZIPs already pinned to the original research grid were checked. None contained affected short-date rows under the newly supported criteria. In the additional 13 July 2020 archive, 1,659 rows now parse, including 1,392 unambiguous positive-volume EQ rows and the RELIANCE line under INE002A01018. The retained Nifty 500 price file also has a close for that day. A subsequent explicitly corrected calendar could have 2,961 scored sessions. The existing manifest and all reported matched returns remain pinned to the original 2,960-session grid. The Upstox candle probe corroborates the date and was never spliced into the study inputs. [Pinned and candidate calendar evidence](nifty500_legacy_timestamp_calendar_audit.json)
