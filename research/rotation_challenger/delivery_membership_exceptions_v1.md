# What the 2 month-end holding mismatches mean

[Reproduction](delivery_membership_exceptions.py) · [Tests](test_delivery_membership_exceptions.py) · [4 account traces](delivery_membership_exceptions_v1.json) · [Original cross-check](delivery_monthly_identity_v1.md)

**CAIRN was already outside the Nifty 500 at entry.** The [exchange workbook](https://archives.nseindia.com/content/indices/IndexInclExcl.xls) records Cairn India leaving on 15 November 2016. The 5 December decision used an assumed-lag roster dated 30 October that still included it. The 30 November roster already omitted it retrospectively. All 4 simulated portfolios bought on 6 December, last added on 14 December and sold their remaining shares on 10 January 2017. The workbook cannot establish when the change was announced. It cannot be used as a contemporaneous input to that decision.

**KPIT left during the holding period.** The 5 February 2018 decision referenced the 29 December 2017 roster. The January through August 2018 reports all included the security. All accounts entered on 6 February and last bought on 3 August. The [31 August index notice](https://www.niftyindices.com/Press_Release/ind_prs31082018.pdf) announced the removal effective 28 September, with Shilpa Medicare joining. The accounts completed their exits on 4 October. The security traded as KPIT on the decision, entry and exception dates. Use its dated identifier to avoid conflating it with later ticker reuse.

| Simulated completed position after modeled costs | Daily | Selective | Daily +25 bp | Selective +25 bp |
|---|---:|---:|---:|---:|
| CAIRN | −₹1,485.41 | −₹1,497.71 | −₹1,524.87 | −₹1,525.92 |
| KPIT | ₹11,156.97 | ₹8,210.53 | ₹10,196.52 | ₹8,177.42 |

The full KPIT trade includes months before removal. Neither row estimates the return from changing the rules. Removing an entry changes later cash, rankings and replacement trades.

## Evidence and validation

The script reproduces the month-end audit and traces each uninterrupted position across allocations from zero shares to zero. It checks daily inventory changes against filled orders, splits gross proceeds from charges, and rejects unexplained share changes. It checks quoted identities against pinned session files. Compare the original decision date to the [archived assumed-lag calendar](nifty500_membership_successor_replay.json) and the latest retrospective monthly report separately.

Independently verify the [workbook digest](nifty500_workbook_notice_crosscheck.json) and inspect the Nifty 500 worksheet at Excel rows 2051 and 2262. Both are exclusions. The workbook records company names and dates, without dated ISIN bindings or release timestamps. Neither removal is present under its trading symbol in the frozen Nifty 500 notice ledger. Preserve that ledger for reproduction. Source the original CAIRN notice, verify the incoming and outgoing names against dated securities, and test a separate versioned notice overlay before any revised replay. Audit all entry dates because a month-end check misses positions already sold. No live or paper rules changed.
