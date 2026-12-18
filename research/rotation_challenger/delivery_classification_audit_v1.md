# Which industry labels can the daily simulation substantiate?

[Counts by year and stage](delivery_classification_audit_v1.json) · [Audit](delivery_classification_audit.py) · [Original missing-label sensitivity](delivery_count_only_v1.md)

**Decision.** Do not assign historical industry labels from the most recent constituent file. In the retained archive, none of the 3,501 standard-cost excluded proposals had a matching security with a verified effective label before its decision close. The previous month's publication often contained a useful retrospective classification, but no verified release time. That is insufficient for selection or a walk-forward claim.

| Stage at standard costs | Appearances | Label missing | Missing with exact ISIN in prior month | All with a timely effective label |
|---|---:|---:|---:|---:|
| First 20 ranked | 59,071 | 12,142 | 11,356 | 5 |
| Native shortlist | 29,588 | 3,874 | 3,493 | 0 |
| Funded proposals before missing-label filter | 9,289 | 3,501 | 3,199 | 0 |

These count appearances across 2,961 decisions. Proposals are on the missing-label-filtered portfolio path before the current evening's filter. They include repeat purchases. Of 3,501 absent labels, 3,257 had an immediately preceding month in the bound archive. Of those, 58 lacked a usable exact-security match. The remaining 244 had no bound prior month. Under stressed costs 3,206 of 3,508 excluded proposals had an exact prior-month classification. A security identifier change breaks the lookup. There is no transfer by ticker or issuer prefix.

## Evidence limits

- Require observation strictly before 15:30 IST on the decision date, a published effective interval covering the session and no simultaneous conflict. A retained download lacking the effective interval is counted separately. The fixed time is an audit cutoff, not proof of actual close time on special sessions. No label from this audit enters the strategy.
- Only 87 standard-cost proposals with an existing static label had a prior official receipt. A receipt does not supply historical validity. The archive's effective snapshot coverage is narrower than its delivery receipts.
- Reproduce the 87 previously bound reports for January 2015 through March 2022. No month is carried over a gap. The December 2014 report was outside that binding study. Among 3,111 exact prior-month matches on proposals already carrying a label, only 37 had identical text. Text comparisons reflect case, spelling, aggregation and changes in classification. They do not measure industry accuracy. The archived PDF audit spans 18 to 73 industry labels per table.
- Run the audit with the synchronized checkout and the primary repository argument used for the known-label experiment. It recomputes the daily ranking and checks the native shortlist each evening, verifies all prior portfolio receipts, then writes aggregate counts only. Source receipt hashes depend on the retained archive at audit time. More recent data requires a separate receipt. Counts describe the existing model's ranking before the funding filter. The input pool itself remains subject to historical membership uncertainty.
