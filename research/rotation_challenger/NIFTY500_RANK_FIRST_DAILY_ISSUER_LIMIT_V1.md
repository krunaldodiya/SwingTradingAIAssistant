# Daily Rank-first with one new holding per issuer

Policy frozen 17 December 2026 IST before replay. Compare the plain daily Rank-first baseline with a variant that vetoes a new holding in the reviewed sleeve if that issuer is already occupied across the four sleeves. Occupancy includes actual holdings, pending sells, and pending buys from other sleeves and earlier accepted reservations at this close. An existing position in the reviewed sleeve can keep its native add. Dated corporate ISINs identify issuers across ticker changes and share classes. An unresolved issuer prevents an affirmative decision to open a new holding.

Review one sleeve at every exchange close in the native 0, 5, 10, 15 cycle. Apply the veto after the native plan has already fixed weights, quantities, prices and cash reservations. Remove vetoed buys only. Preserve all native sells, hard exits, and other reservations. Leave freed cash in its sleeve. Use the corrected 2,961-session window, four equal starting allocations, ₹10 lakh and 25/50 bps round-trip costs. [Frozen daily baseline](NIFTY500_RANK_FIRST_DAILY_ONLY_V1.md)

Distinguish close-time decisions, next-open failures, and fills. Count opening a truly new issuer separately from a native add and a new sleeve holding in a portfolio issuer already held or opened at the same auction. Count unique buy sessions once across all four sleeves, including additions, and keep the final close's out-of-window orders separate from unsuccessful openings. Report exact native-control parity, issuer vetoes, monthly counts, growth, fees, win rate, drawdown, exposure and recovery. Research only.

## Results

**Reject for promotion.** The issuer restriction brought maximum drawdown below 12% and improved closed-position win rate by about one point at each cost. Net CAGR fell by 8.44 points at 25 bps and 6.98 points at 50 bps, well below the 15% fallback. With vetoed slots left in cash, mean invested exposure fell from about 70% to 22%. These comparisons describe the fixed-weight rule with that lower exposure. [Matched accounts and dated decision ledger](nifty500_rank_first_daily_issuer_limit_2026-12-17_v1.json)

| Round-trip cost | Account | Net CAGR | Instrument win rate | Max drawdown | Peak to recovery | Mean exposure | Mean cash | Turnover | Fees |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | Plain daily | 13.44% | 49.48% | 28.70% | 496 sessions | 69.82% | 30.26% | ₹49.40Cr | ₹6.17L |
| 25 bps | One issuer | 5.00% | 50.49% | 10.86% | 496 sessions | 22.32% | 77.71% | ₹12.35Cr | ₹1.54L |
| 50 bps | Plain daily | 10.86% | 47.32% | 31.37% | 545 sessions | 69.79% | 30.39% | ₹41.35Cr | ₹10.34L |
| 50 bps | One issuer | 3.88% | 48.43% | 11.98% | 549 sessions | 22.25% | 77.80% | ₹11.51Cr | ₹2.88L |

The plain daily accounts reproduced their prior NAV and fill digests, metrics, and monthly buy frequencies exactly. All four accounts reconciled over 2,961 close assessments, with no unpriced held sessions or flagged unresolved held actions under the existing evidence. Worst rolling 252-session losses narrowed from 23.54% to 5.56% at 25 bps and from 25.22% to 7.20% at 50 bps. Through the eleven complete years ending in 2025, annualized growth was 12.46% versus 4.82% at 25 bps and 9.90% versus 3.71% at 50 bps. Each account's worst peak and trough were 7 September 2018 and 23 March 2020. The restricted 50 bps account recovered four sessions later even though its loss was shallower.

## Decisions and actual openings

| Cost | Account | Issuer vetoes | New portfolio issuer fills | Existing issuer, new sleeve holding | Existing sleeve adds | Unsuccessful opening orders | Buy dates / zero-buy days | Typical buy dates per complete month |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | Plain daily | 0 | 1,838 | 4,160 | 2,406 | 130 | 2,860 / 101 | 20 |
| 25 bps | One issuer | 19,895 | 2,358 | 0 | 563 | 56 | 1,840 / 1,121 | 13 |
| 50 bps | Plain daily | 0 | 1,835 | 4,144 | 2,412 | 129 | 2,861 / 100 | 20 |
| 50 bps | One issuer | 19,876 | 2,361 | 0 | 576 | 57 | 1,846 / 1,115 | 13 |

Most vetoes came from existing holdings. The same-close reservation rule also blocked three orders at each cost. Pending sells were present on three vetoes at 25 bps and two at 50 bps. Occupancy reasons can overlap. The filter produced more account-level issuer openings over the full period even as total buy fills and invested exposure fell. The old and new accounts take different subsequent paths and close and reopen different issuers.

At 25 bps, 1,097 restricted reviews had an empty plan before an observed next open, and 23 more opened with a plan and received zero fills. At 50 bps the counts were 1,090 and 24. The initial session was flat. These components reconcile to 1,121 and 1,115 zero-buy days. An issuer veto occurred on every restricted no-plan close. Cash could not fund one of the planned names on 250 and 232 of those closes, a reason that overlaps the issuer veto. Each restricted account had 50 opening orders above the original price cap. Entry eligibility blocked five and six, and a lock blocked one each. One reservation at the final restricted close at each cost remained outside the observed horizon. The plain control had 74/76 empty-plan closes and 26/23 planned openings with no fills at 25/50 bps respectively.

The median is across 143 complete months. Plain daily had 13–23 buy dates per complete month and the restriction had 5–19, with zero complete months without buys in either arm. November 2026 fell from 16 to 11 buy dates at both costs. All monthly counts, close-time decisions, veto flags and opening dispositions are retained by session in the JSON.

All 226 focused tests passed. Evidence SHA-256 `9151cc6f8f23887803661d16bc9e06f9edd955f40556e736d217330af0725ac8`.

## Audit and reproduction

The observer advances all sleeves to the same close before applying the filter to the reviewed sleeve. It checks settled holdings and planned orders. Each opening fill is reconciled to its previous close reservation by date, sleeve, security, quantity and original price limit. Opening failures use the first applicable action, eligibility or price rule. The audit records session-level counts and issuer vetoes. A no-plan review can have overlapping close reasons, so counts by reason can exceed the number of empty plans. An unused reservation on the last close belongs to the unobserved next opening. Monthly dates with buys count actual fills across all sleeves.

```sh
PYTHONHASHSEED=0 PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-rank-first-daily-issuer-limit "$HOME/SwingTradingAIAssistantData"
```

The command uses the existing corrected historical archive and writes a separate derived report. It preserves the verified EQ, valuation-only BE, custody and action rules. Dated membership and corporate-action reconstruction carry over their recorded coverage limits. The modeled opening auction and cash ledger provide historical execution assumptions. Broker liquidity and settlement remain outside this evidence.
