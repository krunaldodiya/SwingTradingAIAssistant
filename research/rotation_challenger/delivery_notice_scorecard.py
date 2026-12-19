"""Reconcile all annual account totals before comparing roster variants."""

import argparse
import json
from datetime import date
from hashlib import sha256
from math import isclose, isfinite, prod
from pathlib import Path

import delivery_notice_supplement as events
from delivery_reference_diagnostic import checksum

HERE = Path(__file__).parent
SOURCE = HERE / "delivery_notice_trial_v1.json"


DEFAULT = "selective"
PROFILES = (DEFAULT, "daily")


def order(profile=DEFAULT):
    if profile not in PROFILES:
        raise ValueError("unknown research profile")
    return (profile, *(name for name in PROFILES if name != profile))


def check_metrics(account):
    metrics = account["metrics"]
    first = account["annual"]["2015"]["first"]
    last = account["annual"]["2026"]["last"]
    duration = (date.fromisoformat(last) - date.fromisoformat(first)).days + 1
    wins = metrics["win_rate_pct"] * metrics["closed_round_trips"] / 100
    if (
        first != "2015-01-01"
        or last != "2026-12-14"
        or metrics["sessions"] != 2961
        or not isfinite(account["ending_nav_inr"])
        or not isclose(
            metrics["cagr"],
            100 * ((account["ending_nav_inr"] / 1_000_000) ** (365.25 / duration) - 1),
            abs_tol=1e-9,
        )
        or not 0 <= metrics["mean_exposure_pct"] <= 100
        or not 0 <= metrics["win_rate_pct"] <= 100
        or metrics["closed_round_trips"] <= 0
        or not isclose(wins, round(wins), rel_tol=0, abs_tol=1e-8)
        or not -100 <= metrics["dd"] <= 0
        or not isclose(
            -metrics["dd"], account["recovery"]["max_drawdown_pct"], abs_tol=1e-8
        )
    ):
        raise ValueError("unreconciled performance metrics")


def score(account):
    balances = account["annual_balances"]
    years = account["annual"]
    if (
        account["status"] != "VERIFIED"
        or sorted(balances) != [str(y) for y in range(2015, 2027)]
        or set(years) != set(balances)
    ):
        raise ValueError("unexpected history")
    prior = 1_000_000
    for year in sorted(balances):
        r = balances[year]
        nav = r["ending_nav_inr"]
        if not (
            nav > 0
            and r["through"] == years[year]["last"]
            and isclose(
                nav,
                prior * (1 + years[year]["period_return_pct"] / 100),
                rel_tol=0,
                abs_tol=0.01,
            )
            and isclose(
                nav,
                r["ending_cash_inr"] + r["marked_holdings_inr"],
                rel_tol=0,
                abs_tol=0.01,
            )
        ):
            raise ValueError("annual balance mismatch")
        prior = nav
    if prior != account["ending_nav_inr"] or years["2026"]["last"] != "2026-12-14":
        raise ValueError("terminal mismatch")

    check_metrics(account)

    def growth(start, end, exclude=None):
        ratios = [
            1 + years[str(i)]["period_return_pct"] / 100
            for i in range(start, end + 1)
            if i != exclude
        ]
        return 100 * (prod(ratios) ** (1 / len(ratios)) - 1)

    return [
        account["metrics"][k]
        for k in ("cagr", "win_rate_pct", "dd", "mean_exposure_pct")
    ] + [
        prior,
        growth(2016, 2025),
        growth(2016, 2020),
        growth(2021, 2025),
        growth(2016, 2025, 2021),
        sum(years[str(i)]["period_return_pct"] < 0 for i in range(2015, 2026)),
        account["recovery"]["peak_to_recovery_sessions"],
    ]


def pinned(path, expected):
    if path.is_symlink():
        raise ValueError("unsafe research source")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError("different research results")
    return json.loads(raw)


def validate(profile=DEFAULT):
    profiles = order(profile)
    results = []
    doc = pinned(
        SOURCE, "24febea89b582f9cff1a375268e3d4de72b7c9552556320814452e7d3750a824"
    )
    if (
        doc["trial"] != checksum(HERE / "delivery_notice_trial.py")
        or doc["supplement"] != checksum(Path(events.__file__))
        or doc["coverage"] != checksum(events.COVER)
    ):
        raise ValueError("different implementation")
    reference = json.loads((HERE / "delivery_split_controls_v1.json").read_bytes())
    selected = json.loads((HERE / "delivery_sideways_exposure_v1.json").read_bytes())
    if [r["extra"] for r in doc["results"]] != [0, 25]:
        raise ValueError("missing cost level")
    for row in doc["results"]:
        if (
            row["before"]["cairn_buys_after_removal"] != 3
            or any(
                row[k]["cairn_buys_after_removal"]
                for k in ("after", "selective_counts")
            )
            or row["overlay"]
            != {
                "CAIRN_sessions": 36,
                "CAIRN_removed": 36,
                "CROMPTON_unavailable": 36,
                "KPIT_sessions": 23,
                "KPIT_removed": 23,
                "SHILPAMED_added": 23,
            }
        ):
            raise ValueError("incorrect transition counts")
        cost = row["extra"]
        (daily,) = [
            r["account"]
            for r in reference["results"]
            if r["account"]["cohort"] == "bear_hold"
            and r["account"]["extra_round_trip_bps"] == cost
        ]
        (trial,) = [r["trial"] for r in selected["results"] if r["extra"] == cost]
        for name in profiles:
            base = {"daily": daily, "selective": trial}[name]
            control = row[name + "_control"]
            if (
                any(
                    control[k] != base[k]
                    for k in ("nav_sha256", "fills_sha256", "annual_balances")
                )
                or control["annual_balances"]["2015"]
                != row[name]["annual_balances"]["2015"]
            ):
                raise ValueError("baseline or pre-event drift")
            for label, account in (("revised", row[name]), ("frozen", control)):
                results.append((cost, name, label, score(account)))
    return results


AMENDED = HERE / "delivery_april_replay_v1.json"


def current(profile=DEFAULT):
    previous = validate(profile)
    doc = pinned(
        AMENDED, "cca35ae1380d09ffd880d0566fdfdf1c6bedbe9026bcce4474c90d325828c080"
    )
    if (
        doc["amendment"] != checksum(HERE / "delivery_april_replay.py")
        or doc["evidence"] != checksum(HERE / "delivery_april_notice_v1.json")
        or doc["controls"] != checksum(SOURCE)
    ):
        raise ValueError("different April evidence")
    rows = []
    for cost in (0, 25):
        control, amended = [row for row in doc["results"] if row["extra"] == cost]
        if control["revised"] or not amended["revised"]:
            raise ValueError("unexpected roster order")
        for name in order(profile):
            prior, frozen = [r for r in previous if r[:2] == (cost, name)]
            if (
                score(control[name]["account"]) != prior[3]
                or amended[name]["removed_buys"]
            ):
                raise ValueError("unmatched April comparison")
            rows.extend(
                [
                    (cost, name, "3 notices", score(amended[name]["account"])),
                    (cost, name, "2 notices", prior[3]),
                    frozen,
                ]
            )
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Rank-First offline research comparison"
    )
    parser.add_argument("--profile", choices=PROFILES, default=DEFAULT)
    parser.add_argument(
        "--legacy", action="store_true", help="Reproduce the previous 2-notice report"
    )
    args = parser.parse_args(argv)
    rows = validate(args.profile) if args.legacy else current(args.profile)
    print(
        f"Offline research only | Primary profile {args.profile} | 2015-01-01 to 2026-12-14"
    )
    print(
        "Extra bp | Profile | Roster | CAGR | Wins | Max drawdown | Invested | Ending INR | 2016–25 CAGR | Losing full years | 25% DD gate"
    )
    for cost, name, label, values in rows:
        cagr, wins, dd, used, end, decade, *_ = values
        gate = "FAIL" if dd < -25 else "PASS"
        print(
            f"{cost} | {name} | {label} | {cagr:.2f}% | {wins:.2f}% | {-dd:.2f}% | {used:.2f}% | {end:,.2f} | {decade:.2f}% | {values[9]}/11 | {gate}"
        )
    print("Membership history incomplete. No live or scheduled sizing change.")


if __name__ == "__main__":
    main()
