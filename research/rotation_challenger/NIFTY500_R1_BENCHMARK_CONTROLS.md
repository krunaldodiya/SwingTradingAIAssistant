# Nifty 500 R1 cash and investable equal-weight controls

Policy frozen 17 December 2026 IST before replay. Run a continuous 1 January 2015 to 14 December 2026 account and a separate flat-start 1 January 2021 to 31 December 2025 account, each beginning with ₹10 lakh. Model 25 and 50 bps round trip. The short run uses the same eight retained warm-up archives, reconstructed membership and fixed chronological admission as the earlier Rank-first evaluation.

Equal weight allocates one account across the dated eligible EQ names with a verified same-session traded close, with no momentum, price floor, sector cap, defense scaling or turnover buffer. Freeze one equal target weight per name at the first eligible close of each calendar month and use the same close-based whole-share reservations, 3% buy limit, next-open execution, actions, identity transfers, verified valuation marks and forced-exit rules as the native replay. Resolve cash contention in ascending fixed research-identifier order. The account may buy only with cash already available before opening sales. Skip unavailable or above-limit fills. Keep leftover cash at zero interest and wait until the next monthly review. The separate cash control starts and ends flat at zero interest and pays zero fees at both cost settings.

Compare to the matched native accounts and retained official Nifty 500 gross TRI from the first shared close to the last. Report unknown coverage and unresolved held events explicitly. A modeled ledger with unsupported held marks or actions is diagnostic and cannot support a performance-excess claim.

## Results

The zero-interest cash benchmark and all date-matched TRI comparisons are available. **The equal-weight control ran and reconciled but failed valuation and corporate-action checks at both costs in both periods.** Its CAGR and drawdown remain provisional ledger diagnostics. The evidence deliberately leaves both equal-weight excess and Rank-first excess over equal weight blank.

| Period | Sessions | Cash CAGR / DD | Official gross TRI CAGR / DD | Native Rank-first at 25 bps CAGR / DD | Native at 50 bps CAGR / DD | Native CAGR excess vs TRI at 25 / 50 bps |
|---|---:|---:|---:|---:|---:|---:|
| Jan 2015–14 Dec 2026 | 2,961 | 0.00% / 0.00% | 12.44% / 38.11% | 14.15% / 24.54% | 13.12% / 25.22% | +1.71 / +0.67 pp |
| 2021–2025 full years, flat start | 1,240 | 0.00% / 0.00% | 16.76% / 18.59% | 17.42% / 25.004% | 16.46% / 25.48% | +0.66 / −0.31 pp |

Cash returns the original ₹10 lakh with zero trades and zero fees at both cost levels. Native CAGR exceeds cash by the numbers shown. The long native pair reproduced in the new run. The short pair comes from the prior reconciled 2021 execution receipt after matching the archived input, dates, phases and target hashes. The short window consists of five retrospective years with zero genuinely unseen years. [Frozen short results](nifty500_rank_first_execution_stress_2021_2026-12-17.json)

### Equal-weight diagnostic ledger

| Period | Cost | Diagnostic CAGR | Diagnostic DD | Mean cash | Fees | Sessions with an unpriced holding | Unpriced instrument-sessions | Flagged action symbol-sessions | Unpriced positions at end |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Full | 25 bps | 10.31% | 54.46% | 16.97% | ₹41,482 | 2,800 / 2,961 | 121,489 | 156 | 63 |
| Full | 50 bps | 10.05% | 54.45% | 17.24% | ₹81,509 | 2,800 / 2,961 | 117,248 | 155 | 61 |
| 2021–2025 | 25 bps | 21.26% | 19.11% | 19.34% | ₹21,972 | 1,169 / 1,240 | 8,513 | 51 | 12 |
| 2021–2025 | 50 bps | 20.99% | 19.08% | 19.51% | ₹43,726 | 1,169 / 1,240 | 8,513 | 51 | 12 |

The long account reviewed 144 months, with a median 494 eligible names (225–500). Of those, 100 reviews had an active lagged official roster. The 2021–2025 account reviewed 60 months, with a median 450 names (376–500), and 24 reviews had an active lagged official roster. The remaining 44 and 36 reviews used the existing fallback. Counts describe the admitted roster as reconstructed. The selector's zero incremental missing-identity exclusions do not establish a complete point-in-time index roster.

In the long account about 3.4–3.6% of requested buy names did not receive cash reservations at the monthly closes. In 2021–2025 the figure was about 4.0–4.1%. Whole-share rounding, reserved buy limits and the restriction on same-open sale proceeds govern deployed capital. The cash percentage is diagnostic because the unpriced positions also affect its NAV denominator.

The full account implicated 73 unpriced identifiers at either cost. The 2021–2025 account implicated 14, including FORCEMOT, GVT&D and INE930H01023. The separate action screening flagged held exposures such as LTF on 21 January 2021, POWERGRID on 29 July 2021 and INE200M01013 on 6 June 2022. The complete identifier lists and action dates are in the evidence. Clearing the benchmark requires verified session marks or successor, delisting or settlement evidence for those economic holdings, plus evidence resolving the flagged action terms. It also requires stronger dated roster coverage for any full-index investability claim. Replacing the missing transitions with assumed proceeds or selecting stocks that survive through the window would change the benchmark.

[Matched evidence, cash and TRI results, and blocked equal-weight ledgers](nifty500_r1_benchmark_controls_2026-12-17.json). SHA-256 `61ac45ae6e4979cd755223c12849328cf4306e23f1a98abfb5294828ed00bbb9`. All 198 focused tests passed.

## Reproduction and scope

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-r1-benchmark-controls "$HOME/SwingTradingAIAssistantData"
```

The command rebuilds the corrected full-history replay and the 2021 chronological inputs. It checks the frozen folds, warm-up, review targets and absolute phase schedule, then verifies parity against the reproduced long Rank-first accounts and the existing short execution receipt. The equal-weight fills are checked against next-open reservations and raw EQ opening prices, and the account is reconstructed independently from its ledger. The TRI uses exact dates and the same inclusive-day CAGR convention as the research replay. The gross TRI reinvests dividends and omits trading costs. The modeled accounts book supported share actions and custody transfers and omit ordinary cash dividends, so TRI excess combines strategy, dividend treatment and modeled friction.

A lagged official roster can support a review without proving complete membership on the exact date. Dates outside the retained roster coverage use the existing reconstructed fallback, which may favor survivors. Some true members lack resolved identities, original raw EQ quotes or verified entitlement terms. Quote volume is an eligibility check. Auction fill capacity, market impact and fixed or tiered brokerage are outside this experiment.
