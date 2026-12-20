"""CLI for the unified research profile catalog and selector."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import research_profiles as profiles


def _list(args: argparse.Namespace) -> int:
    rows = profiles.list_profiles(include_legacy=args.legacy)
    if args.output == "json":
        payload = profiles.catalog_dict(include_legacy=args.legacy)
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print("id | display | engine | universes | workflows")
        for p in rows:
            workflows = ",".join(w.workflow for w in p.workflows)
            universes = ",".join(sorted({u for w in p.workflows for u in w.universes}))
            print(f"{p.id} | {p.display_name} | {p.engine} | {universes} | {workflows}")
    return 0


def _show(args: argparse.Namespace) -> int:
    p = profiles.resolve_profile(args.profile)
    print(json.dumps(p.as_dict(), indent=2, sort_keys=True))
    return 0


def _run(args: argparse.Namespace) -> int:
    p = profiles.validate_selection(
        args.profile,
        universe=args.universe,
        workflow=args.workflow,
        fixture=args.fixture,
    )
    report = profiles.run_profile(
        p.id,
        universe=args.universe,
        storage_root=Path(args.storage_root) if args.storage_root else None,
        fixture=args.fixture,
        cost_bps=args.cost_bps,
        capital_inr=args.capital_inr,
        workflow=args.workflow,
        options={"provider": args.provider} if args.provider else {},
    )
    if args.report:
        profiles.save_report(Path(args.report), report)
    if args.output == "json":
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        result = report["result"]
        metrics = result.get("metrics") or result.get("report", {})
        print(
            f"{report['display_name']} [{report['profile']}] · {report['engine']} · "
            f"{args.universe}"
        )
        print(json.dumps(metrics, indent=2, sort_keys=True, default=str))
    return 0


def _save_config(args: argparse.Namespace) -> int:
    payload = profiles.save_config(
        Path(args.path),
        args.profile,
        universe=args.universe,
        workflow=args.workflow,
        options={"cost_bps": args.cost_bps, "capital_inr": args.capital_inr},
    )
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def _show_config(args: argparse.Namespace) -> int:
    print(json.dumps(profiles.load_config(Path(args.path)), indent=2, sort_keys=True))
    return 0


def _load_report(args: argparse.Namespace) -> int:
    print(json.dumps(profiles.load_report(Path(args.path)), indent=2, sort_keys=True))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="list the seven core research profiles")
    p_list.add_argument("--legacy", action="store_true", help="include legacy profiles")
    p_list.add_argument("--output", choices=("table", "json"), default="table")
    p_list.set_defaults(func=_list)

    p_show = sub.add_parser("show", help="show one profile and its capabilities")
    p_show.add_argument("profile")
    p_show.set_defaults(func=_show)

    p_run = sub.add_parser("run", help="run a profile through its real engine")
    p_run.add_argument("profile")
    p_run.add_argument(
        "--universe", choices=("NIFTY_500", "NIFTY_200"), default="NIFTY_500"
    )
    p_run.add_argument("--storage-root")
    p_run.add_argument(
        "--fixture", action="store_true", help="run the built-in synthetic fixture"
    )
    p_run.add_argument("--cost-bps", type=float, default=25.0)
    p_run.add_argument("--capital-inr", type=float, default=1_000_000.0)
    p_run.add_argument("--workflow", default="historical_backtest")
    p_run.add_argument("--provider", default=None)
    p_run.add_argument("--report", help="save the report to this path")
    p_run.add_argument("--output", choices=("table", "json"), default="json")
    p_run.set_defaults(func=_run)

    p_save = sub.add_parser("save-config", help="save a profile configuration")
    p_save.add_argument("path")
    p_save.add_argument("--profile", required=True)
    p_save.add_argument(
        "--universe", choices=("NIFTY_500", "NIFTY_200"), default="NIFTY_500"
    )
    p_save.add_argument("--workflow", default="historical_backtest")
    p_save.add_argument("--cost-bps", type=float, default=25.0)
    p_save.add_argument("--capital-inr", type=float, default=1_000_000.0)
    p_save.set_defaults(func=_save_config)

    p_sc = sub.add_parser("show-config", help="reopen a saved configuration")
    p_sc.add_argument("path")
    p_sc.set_defaults(func=_show_config)

    p_lr = sub.add_parser("show-report", help="reopen a saved report")
    p_lr.add_argument("path")
    p_lr.set_defaults(func=_load_report)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (profiles.ProfileError, ValueError, FileNotFoundError) as exc:
        sys.stderr.write(f"research-profile error: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
