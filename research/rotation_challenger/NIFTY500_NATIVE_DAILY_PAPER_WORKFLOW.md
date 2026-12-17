# Nifty 500 native daily Rank-First paper workflow

**17 December 2026 IST · Isolated research**

The native daily identity is `nifty500-industry-buffered-breadth-rank-first-daily`. It consumes one existing, sealed native Rank-First watchlist and its completed Nifty 500 scan evidence. The daily commands do not scan, recompute scores or reorder the shortlist. There is no execution path. The shared daily schedule rotates sleeve labels 0, 5, 10 and 15 across verified trading closes from the daily account's own inception. Every such close is a review.

## What the 17 December evidence showed

The read-only diagnostic authenticated the retained evening watchlist, its scan and roster, the pinned EQ Bhavcopy, and the optional forward calendar receipt for 18 December. All ten ranks had an exact dated symbol and ISIN and a verified closing price. In order, they were CUPID, ATHERENERG, WELCORP, LAURUSLABS, RUBICON, CPPLUS, SANSERA, AETHER, PAYTM and WELSPUNLIV. The result was `HISTORICAL_WATCHLIST_ONLY`, with zero observed purchases and no forecast. No daily account, decision or reservation was dated 17 December. The two retained input files had identical SHA-256 digests before and after the diagnostic.

The forward receipt records a planned opening independently of morning confirmation. This diagnostic used 17 December evidence only. It did not observe or confirm the opening on 18 December.

## Evening, morning and custody

- Inception is explicit and prospective. The earliest permitted date is 18 December 2026, subject to an eligible, verified close and a current sealed watchlist. A new account starts with ₹10 lakh split across four ₹2.5 lakh cash sleeves, with no holdings, fees or pending reservations. Its records live in `paper-observations-v1/rank-first-daily/` under the dedicated data root.
- The evening binds the original watchlist, its receipt, the daily inception receipt, session phase and complete no-order carry chain. It verifies the dated eligible EQ identity and raw closing price for each slot. A verified next session and strict action clearance are required before the existing whole-share capped-limit planner can return a conditional preview. A ranked name may be blocked or have insufficient evidence. The preview retains original slot weights and order. It can use only the reviewed sleeve's verified available cash. It reserves zero prospective sale proceeds.
- The morning reopens the same immutable evening record. It reconstructs the phase and cash carry at the original cutoff using unchanged prior receipts, rereads the original dated identities and closing quotes, and independently reproduces the conditional previews and total reservation with the original ranking. It requires same-session pre-open calendar and exact adjacency. If the evening bound a forward receipt, the existing validator checks the source, opening, timing and known amendments. Positive action evidence can veto a preview. A morning cannot add a quantity absent from the evening. A confirmed preview describes a conditional paper limit for research. A forecast, if developed separately, would describe a probability. Here the forecast field is empty.
- Carry is limited to proven no-order reviews. Each preceding review needs its timely sealed morning confirmation and a verified completed session with archived prices. Missing or replaced confirmations, unsupported nonempty custody, and unresolved confirmed previews stop continuity with a checkpoint error. The account never resets itself to hide a gap.

## Actual limits

The retained NSE corporate-action response authenticates the rows that it returned. It does not certify coverage of all equity actions for the requested date. An empty response or the absence of a known event therefore cannot clear an entry. As long as that gap remains, a real evening can show rankings and explicit blockers but produces zero paper limits. A timely morning can confirm the adjacent session and record an explicit no-order state. The conditional limit case is covered by an isolated synthetic authority fixture only.

There is no supported transition from confirmed limits into verified holdings or fills in this workflow. It stops at that custody boundary. Existing forward receipts have bounded date support. When a forward receipt is unavailable, the evening produces no pending limit. The next verified timely morning may record that no-order result. Earlier watchlists and receipts remain immutable.

## Reproduction

From the project root, use the existing runner. The diagnostic reads retained evidence and prints JSON.

```sh
PYTHONPATH=.:src .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --paper-native-daily-diagnostic ~/SwingTradingAIAssistantData 2026-12-17
```

The isolated subcommands accept the dedicated data root and an IST session date. Use `--paper-native-daily-init` at a prospective eligible close to explicitly open the research account, and `--paper-native-daily-evening` at subsequent verified closes. Use `--paper-native-daily-morning` for a read-only pre-open projection. `--paper-native-daily-confirm` explicitly retains that confirmation for research custody continuity. The evening date is the decision session. The morning date is the actual following trading session, and the confirmation must be retained before the opening.

The focused regressions cover a sealed evening and morning, timing, no re-ranking, zero cash, ranked rejections, dated identity changes, amendment vetoes, no late-created limits, and custody suspension. They also reject rehashed changes to seed receipts, cash, reserved totals and quantities, and missing or replaced prior morning receipts. The full rotation-challenger suite ran locally with project-wide coverage collection disabled for the research-only selection.
