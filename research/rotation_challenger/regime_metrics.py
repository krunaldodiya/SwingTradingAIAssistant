"""Descriptive prior-close market regimes based on cohort median 20-day return."""

from collections import defaultdict


def summarize(days, curve, cross):
    previous = dict(zip(cross[0][1:], cross[0][:-1], strict=True))
    groups = defaultdict(list)
    for i, day in enumerate(days):
        prior = previous.get(day)
        if prior not in cross[1]:
            label = "unknown"
        else:
            value = cross[1][prior]
            label = "rally" if value > 2 else "bear" if value < -2 else "sideways"
        groups[label].append(curve[i + 1] / curve[i] - 1)
    return {
        label: {
            "sessions": len(values),
            "mean_daily_bps": 10000 * sum(values) / len(values),
        }
        for label, values in groups.items()
    }
