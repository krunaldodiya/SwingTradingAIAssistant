"""Check the retrospective delivery report against independent calendar-year totals."""

import json
from datetime import date
from hashlib import sha256
from math import isclose
from pathlib import Path

HERE = Path(__file__).resolve().parent


def require_equal(x, y, limit=0.01):
    if not isclose(x, y, abs_tol=limit, rel_tol=0):
        raise ValueError(f"ledger mismatch {x} vs {y}")


def verify_period(annual, account):
    m = account["metrics"]
    first = date.fromisoformat(annual[0]["first_session"])
    last = date.fromisoformat(annual[-1]["last_session"])
    balance = 1_000_000
    for r in annual:
        require_equal(r["opening_nav_inr"], balance)
        balance *= 1 + r["net_return_pct"] / 100
        require_equal(r["ending_nav_inr"], balance)
    require_equal(account["ending_equity"], balance)
    require_equal(account["net_profit_inr"], balance - 1_000_000)
    require_equal(
        m["cagr"],
        100 * ((balance / 1_000_000) ** (365.25 / ((last - first).days + 1)) - 1),
        1e-8,
    )
    for k in ("fees_inr", "turnover_inr", "sessions", "closed_round_trips"):
        require_equal(sum(r[k] for r in annual), m[k])
    require_equal(
        m["win_rate_pct"],
        100 * sum(r["closed_wins"] for r in annual) / m["closed_round_trips"],
        1e-8,
    )
    require_equal(account["recovery"]["max_drawdown_pct"], -m["dd"], 1e-8)
    if not account["valid"] or m["held_unpriced_sessions"] or account["unresolved"]:
        raise ValueError("invalid valuation")


def main():
    data = json.loads((HERE / "delivery_chronology_v1.json").read_bytes())
    ref = json.loads((HERE / "nifty500_daily_chronology_2021_v1.json").read_bytes())
    if (
        data["absolute_daily_schedule_sha256"] != ref["absolute_daily_schedule_sha256"]
        or data["true_unseen_years"] != 0
    ):
        raise ValueError("invalid historical scope")
    for name, digest in data["source_sha256"].items():
        if (
            name
            not in {
                "delivery_chronology.py",
                "portfolio_research.py",
                "delivery_costs.py",
                "delivery_small_add_study.py",
                "delivery_bear_hold.py",
            }
            or sha256((HERE / name).read_bytes()).hexdigest() != digest
        ):
            raise ValueError("changed source")
    if len(data["source_sha256"]) != 5:
        raise ValueError("missing source")
    expected = [
        {k: r[k] for k in ("bps", "nav_sha256", "fills_sha256")}
        for r in ref["results"]
        if r["profile"] == "daily_sideways_bear_80"
    ]
    if data["controls"] != expected or len(expected) != 2:
        raise ValueError("flat fee replay mismatch")
    pending = {(a, b) for a in ("baseline", "bear_hold") for b in (0, 25)}
    for r in data["results"]:
        pending.remove((r["arm"], r["delivery_extra_bps"]))
        annual = r["by_calendar_year"]
        if [x["period"] for x in annual] != list(map(str, range(2021, 2027))) or [
            x["partial_period"] for x in annual
        ] != [False] * 5 + [True]:
            raise ValueError("wrong annual coverage")
        if sum(x["buy_fills"] + x["sell_fills"] for x in annual) != r["order_count"]:
            raise ValueError("order mismatch")
        require_equal(sum(r["components"].values()), r["metrics"]["fees_inr"])
        verify_period(annual, r)
        verify_period(annual[:-1], r["complete_years"])
        m = r["complete_years"]["metrics"]
        print(
            r["arm"],
            r["delivery_extra_bps"],
            *(round(m[k], 3) for k in ("cagr", "win_rate_pct", "dd", "fees_inr")),
            r["complete_years"]["recovery"],
        )
    if pending:
        raise ValueError("missing accounts")


if __name__ == "__main__":
    main()
