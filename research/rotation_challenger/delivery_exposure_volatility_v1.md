# Is the payoff from higher exposure concentrated in calm periods?

## Protocol recorded before calculating the split

Use the 4 frozen matched NAV histories from the [loss inventory](delivery_loss_runs_v1.md). At each close compare the sample standard deviation of the daily control's trailing 20 net daily returns with its trailing 252. Include today's return and require both windows. Call the date elevated if the shorter estimate is larger. Keep the original daily portfolio as the observable shadow account in each fee setting. No volatility threshold search.

Compare full-target and daily whole-account returns over the next 4 sessions starting at the **following close**, giving a full allocation cycle after skipping the first overnight move and trading day. Require the entire outcome within the period. Split 2016–2020 and 2021–2025. Report 2015 and partial 2026 separately, results excluding 2021, the original 3 market states and all 4 starting offsets for nonoverlapping returns. Check frequency and magnitude of losses and worst 5% mean outcomes. Distinguish the exposure gap already present at observation from realized subsequent payoff.

Only consider a portfolio replay of a calm-only increase if calm periods show a positive average advantage at both costs in both halves and a higher average advantage than elevated periods in each comparison. This is exploratory. Prior positions differ, and a conditional difference between existing portfolios cannot demonstrate the effect of switching. No promotion without a separate holdings-based replay and validation.

## Results · 19 December 2026 IST

[Calculation](delivery_exposure_volatility.py) · [Aggregate evidence](delivery_exposure_volatility_v1.json)

The calm-only screen failed in both halves at both costs. No portfolio or scanner change. Each row compares the full-target account with the daily account. Differences are percentage points over 4 sessions. Tail means average the worst 5% of returns separately in each account.

| Period | Control volatility | Observations | Difference | Daily tail | Full tail | Difference at extra 25 bps |
|---|---|---:|---:|---:|---:|---:|
| 2016–2020 | Calm | 789 | −0.044 | −4.04% | −6.14% | −0.044 |
| 2016–2020 | Elevated | 441 | −0.004 | −4.98% | −8.98% | +0.019 |
| 2021–2025 | Calm | 755 | +0.002 | −5.18% | −6.74% | +0.011 |
| 2021–2025 | Elevated | 480 | +0.190 | −6.26% | −7.38% | +0.187 |

The 2015 warm-up is too short for a scored window. Partial 2026 is outside the comparison. The 2016–2020 calm difference was negative across all 4 starting offsets. The 2021–2025 calm difference turned negative without 2021 at ordinary costs. Stress can change volatility classifications and group sizes because it affects the daily control NAV. Adjacent windows overlap.

Elevated-volatility sideways periods had a positive full-target difference in both halves and cost settings. That is an exploratory subgroup discovered after seeing results. Check whether actual target weights differ on those dates and whether tail outcomes deteriorate before considering any trial. A positive subgroup average does not establish a safe increase.
