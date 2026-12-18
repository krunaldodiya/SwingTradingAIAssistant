# Shortlist recency and twenty-session outcomes

[Evidence](delivery_signal_recency_v1.json) · [Runner](delivery_signal_recency.py) · [Reproduced reference](delivery_signal_calibration_v1.md)

Use a symbol’s first shortlist appearance after twenty consecutive absent sessions. Count past appearances regardless of fill or outcome. Discard the first twenty closes for classification. Across full history 1,050 measurable appearances met the absence rule and 27,002 were repeats. These are ticker appearances, not unique issuers or account purchases. Exclusions and the forward window follow the reference study. Compare only evenings with measurable signals on both sides. Each evening has equal weight, with each group averaged separately. Both endpoints must fall inside each window.

| Standard costs | Dates | After absence | Repeat | After absence wins | Repeat wins |
|---|---:|---:|---:|---:|---:|
| 2016–2025 | 754 | 0.70% | 1.02% | 49.99% | 51.15% |
| 2016–2020 | 369 | 0.12% | 0.39% | 50.14% | 52.03% |
| 2021–2025 | 383 | 1.27% | 1.61% | 50.02% | 50.30% |

The after-absence group led in eight of 21 starting offsets under both costs. Stressed decade averages were 0.45% and 0.77%. Offsets share observations across samples and overlapping signals are dependent. The return difference falls inside one point. The win gap shrinks in the later half and reverses under later stress.

Retraining exclusively on after-absence signals left 633 comparable decade forecasts. Standard Brier errors were 0.250928 pooled, 0.251390 rank and 0.255553 regime. All three also exceeded 0.25 under stress. The smaller sample prevents attributing changes in error solely to repetition. No forecast or recency filter qualifies. Check whether the sector concentration limit excludes useful opportunities before further ranking experiments.
