"""Predeclared close-only features. No execution, future bars or portfolio state."""

from collections import Counter, defaultdict
from math import isfinite
from statistics import fmean, median, pstdev


def prefix(series, window):
    if series is None or not window:
        return None
    end = series.date_to_idx.get(window[-1], -1)
    if end + 1 < len(window):
        return None
    bars = series.bars[end + 1 - len(window) : end + 1]
    if tuple(b.session for b in bars) != tuple(window) or any(
        not isfinite(b.close)
        or b.close <= 0
        or not b.volume
        or b.volume <= 0
        or not isfinite(b.volume)
        for b in bars
    ):
        return None
    return bars


def width(values):
    return 4 * pstdev(values) / fmean(values)


def breakout(series, window):
    """Previous width versus 120 earlier widths. Exact ties at cutoff qualify."""
    if len(window) != 141:
        return None
    bars = prefix(series, window)
    if not bars or any(
        b.high is None or not isfinite(b.high) or b.high < b.close for b in bars[-21:-1]
    ):
        return None
    if bars[-1].close <= max(b.high for b in bars[-21:-1]):
        return "ordinary_day", None
    prior = [b.close for b in bars[:-1]]
    widths = sorted(width(prior[j : j + 20]) for j in range(120))
    narrow = width(prior[-20:]) <= widths[29]
    turnover = [b.close * b.volume for b in bars[-21:]]
    return ("compressed" if narrow else "other_break"), turnover[-1] > median(
        turnover[:-1]
    )


def returns(series, window):
    if len(window) != 61:
        return None
    bars = prefix(series, window)
    if bars is None:
        return None
    return tuple(bars[-1].close / bars[-1 - k].close - 1 for k in (5, 20, 60))


def leadership(names, industries, issuers, changes):
    """Use only unambiguous, distinct issuers with all 3 horizon returns."""
    frequency = Counter(issuers.values())
    groups = defaultdict(list)
    measurable = {}
    for s, values in changes.items():
        key = issuers.get(s)
        group = industries.get(s)
        if (
            key
            and frequency[key] == 1
            and group
            and group.strip().casefold() not in {"", "unknown", "unclassified"}
            and values is not None
        ):
            measurable[s] = values
            groups[group].append(s)
    result = {}
    for s in names:
        if s not in measurable:
            continue
        peers = [k for k in groups[industries[s]] if k != s]
        if len(peers) < 4:
            continue
        result[s] = all(
            fmean(measurable[k][i] for k in peers)
            > fmean(v[i] for k, v in measurable.items() if k != s)
            for i in range(3)
        )
    return result
