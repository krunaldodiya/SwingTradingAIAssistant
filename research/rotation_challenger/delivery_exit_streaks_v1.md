# Do 3 losing exit dates predict a weaker portfolio?

[Streak inventory](delivery_loss_runs_v1.md) · [Calculation](delivery_exit_streaks.py) · [All periods and cost levels](delivery_exit_streaks_v1.json)

The daily strategy showed opposite patterns across the 2 complete 5-year periods. There is no consistent evidence to pause entries after 3 losing exit dates.

| Daily portfolio | Eligible 3rd losses | Matched | Following 5 sessions | Earlier losses | Difference | Disjoint difference |
|---|---:|---:|---:|---:|---:|---:|
| 2016–2020 | 33 | 32 | +0.618% | +0.185% | +0.433 pp | +0.451 pp |
| 2021–2025 | 27 | 25 | −0.209% | +0.039% | −0.249 pp | −0.588 pp |

With 25 extra basis points per round trip, the differences were +0.254 and −0.894 pp. The rejected high-exposure simulation showed +1.712 and +0.650 pp at standard cost, but the later disjoint estimate fell to −0.082 pp.

## Method and limits

Use the verified 2015–2026 replay. Net all completed company trades closing on each date after modeled costs. A flat or positive date resets the run. Sessions without exits leave it unchanged. Count the 3rd negative exit date once per streak, carrying earlier history across boundaries. Within each period, match to the nearest unused earlier 1st or 2nd negative exit date in the same closing market regime, at most 252 sessions back, with its entire outcome known before the signal. Compare whole-account returns from the next close through 5 further sessions, excluding outcomes extending outside the period. Report 2015 and partial 2026 separately in the JSON.

The disjoint check also requires each control to start after the prior matched outcome ends. It retained 24 and 17 daily pairs. Small samples, serial dependence, differing positions and market changes limit inference. Returns include open holdings and routine trading. This diagnostic cannot estimate the return of pausing purchases. No scanner or order changes.
