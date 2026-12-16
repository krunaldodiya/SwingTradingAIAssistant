"""Risk and consistency statistics for a continuous daily equity curve."""

from math import sqrt


def drawdown_episodes(curve):
    """Nonoverlapping peak, trough and first recovered peak, in NAV indexes."""
    episodes = []
    peak = trough = 0
    for i in range(1, len(curve)):
        if curve[i] >= curve[peak]:
            if trough > peak:
                episodes.append((peak, trough, i))
            peak = trough = i
        elif curve[i] <= curve[trough]:
            trough = i
    if trough > peak:
        episodes.append((peak, trough, None))
    return episodes


def summarize(curve):
    if len(curve) < 2 or any(v <= 0 for v in curve):
        raise ValueError("equity curve must contain positive daily values")
    peak = curve[0]
    underwater = 0
    longest = 0
    active = 0
    recovered = []
    returns = []
    for before, after in zip(curve, curve[1:], strict=False):
        returns.append(after / before - 1)
        if after < peak:
            active += 1
            underwater += 1
            longest = max(longest, active)
        else:
            if active:
                recovered.append(active + 1)
            active = 0
            peak = after
    windows = [curve[i + 252] / curve[i] - 1 for i in range(len(curve) - 252)]
    return {
        "underwater_pct": 100 * underwater / len(returns),
        "longest_underwater_sessions": longest,
        "current_underwater_sessions": active,
        "longest_completed_recovery_sessions": max(recovered) if recovered else None,
        "worst_252_session_return_pct": 100 * min(windows) if windows else None,
        "positive_252_session_windows_pct": 100
        * sum(w > 0 for w in windows)
        / len(windows)
        if windows
        else None,
        "annualized_downside_deviation_pct": 100
        * sqrt(sum(min(r, 0) ** 2 for r in returns) / len(returns) * 252),
    }
