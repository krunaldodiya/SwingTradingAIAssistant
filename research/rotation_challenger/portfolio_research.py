"""Frozen 2015–2026 candidate study with instrument-wide fill accounting."""

import base64
import csv
import hashlib
import io
import json
import re
import statistics
import sys
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from fractions import Fraction
from math import isclose, isfinite
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

import breadth_buffer_study as buffer
import portfolio_utilization as utilization
import practical_gates
import precommitted
import precommitted_controls
import regime_metrics
import return_quality
import rotation
import round_trips
import study

from swing_trading_ai_assistant.fundamentals.fetch import (
    ALLOWED_XBRL_HOSTS,
    explain_point_in_time_quality,
    point_in_time_roe,
    public_filing_time,
    retained_annual_quality,
    retained_pdf_quality,
)
from swing_trading_ai_assistant.historical_evaluation import shared_strategy as shared
from swing_trading_ai_assistant.historical_evaluation.membership import (
    load_membership_evidence,
)
from swing_trading_ai_assistant.market_data.nse_bhavcopy import (
    NseBhavcopyProvider,
    _valid_isin,
)

MODELS = (
    "swing-growth-v3",
    "swing-growth-v4",
    "fast",
    "fast_guard",
    "fast_40",
    "breadth",
    "breadth_buffer",
    "breadth_narrow75",
    "breadth_40",
    "defensive",
    "defensive_recovery",
    "defensive_40",
)


def build_orders(panel):
    days = panel[-1]
    result = {}
    for i in range(0, len(days), 5):
        row = rotation.targets(panel, i)
        broad = panel[1][4][days[i]] >= 50
        row["fast_guard"] = {
            x: w * (1 if broad else 0.5) for x, w in row["fast"].items()
        }
        row["breadth_narrow75"] = {
            x: w * (1 if broad else 1.5) for x, w in row["breadth"].items()
        }
        row["defensive_recovery"] = {
            x: w * (0.75 if broad else 0.5) for x, w in row["breadth"].items()
        }
        result[i] = row
    return result


def run_rotation(
    panel,
    orders,
    model,
    bps,
    fills,
    diagnostics,
    *,
    capital=1_000_000,
    share_actions=None,
    peak_exit_features=None,
    locked_symbols=None,
    entry_blocked=None,
    gap_marks=None,
    announced_exits=None,
    liquidity=None,
):
    mapping = {
        "fast": "fast",
        "fast_guard": "fast_guard",
        "fast_40": "fast",
        "breadth": "breadth",
        "breadth_buffer": "breadth",
        "breadth_narrow75": "breadth_narrow75",
        "breadth_40": "breadth",
        "defensive": "breadth",
        "defensive_recovery": "defensive_recovery",
        "defensive_40": "breadth",
    }
    selected = mapping[model]
    remapped = {i: {**r, "breadth": r[selected]} for i, r in orders.items()}
    policy = "defensive" if model in ("defensive", "defensive_40") else "breadth"
    interval = 40 if model.endswith("_40") else 20
    plan = buffer.buffered_plan if model == "breadth_buffer" else buffer.ORIGINAL_PLAN
    with patch.object(precommitted, "plan", plan):
        parts = [
            precommitted.simulate(
                panel,
                remapped,
                policy,
                phase,
                bps,
                {},
                fills=fills,
                rebalance_interval=interval,
                diagnostics=diagnostics,
                capital=capital / len(rotation.PHASES),
                share_actions=share_actions,
                peak_exit_features=peak_exit_features,
                locked_symbols=locked_symbols,
                entry_blocked=entry_blocked,
                gap_marks=gap_marks,
                announced_exits=announced_exits,
                liquidity=liquidity,
            )
            for phase in rotation.PHASES
        ]
    return [sum(row) for row in zip(*(part[0] for part in parts), strict=True)]


def regime_name(day, cross):
    index = cross[0].index(day)
    value = cross[1].get(cross[0][index - 1]) if index else None
    return (
        "unknown"
        if value is None
        else "rally"
        if value > 2
        else "bear"
        if value < -2
        else "sideways"
    )


def main():  # noqa: C901 - matched portfolio evidence reporting
    panel = study.load(Path(sys.argv[1]))
    data, cross, sectors, membership, days = panel
    orders = build_orders(panel)
    ranks = {}
    for i, day in enumerate(cross[0]):
        if study.START <= day <= study.END:
            ranks[day] = shared.rankings(
                data,
                cross,
                i,
                study.cohort(data, membership, day),
                profiles=("swing-growth-v3", "swing-growth-v4"),
            )
            ranks[day]["regime"] = study.regime(cross, day)
    rows = []
    fill_path = study.HERE / "portfolio_fills.csv"
    trip_path = study.HERE / "portfolio_round_trips.csv"
    open_path = study.HERE / "portfolio_open_positions.csv"
    diagnostic_path = study.HERE / "portfolio_diagnostics.csv"
    with (
        fill_path.open("w", newline="") as ff,
        trip_path.open("w", newline="") as tf,
        open_path.open("w", newline="") as of,
        diagnostic_path.open("w", newline="") as df,
    ):
        fw = csv.writer(ff)
        tw = csv.writer(tf)
        ow = csv.writer(of)
        dw = csv.writer(df)
        dw.writerow(
            (
                "model",
                "bps",
                "day",
                "sleeve",
                "stage",
                "count_a",
                "count_b",
                "count_c",
                "target_weight",
            )
        )
        fw.writerow(
            (
                "model",
                "bps",
                "day",
                "phase",
                "symbol",
                "side",
                "quantity",
                "price",
                "fee",
                "sleeve",
            )
        )
        tw.writerow(
            ("model", "bps", "symbol", "entry", "exit", "net_pnl", "entry_regime")
        )
        ow.writerow(
            (
                "model",
                "bps",
                "symbol",
                "quantity",
                "basis",
                "estimated_liquidation_value",
                "partial_realized",
                "entry",
            )
        )
        for bps in (25, 50, 100):
            for model in MODELS:
                fills = []
                diagnostics = []
                if model.startswith("swing-growth"):
                    curve, _, _, _ = precommitted_controls.replay(
                        data,
                        cross[0],
                        ranks,
                        sectors,
                        model,
                        study.START,
                        study.END,
                        bps,
                        fills=fills,
                        diagnostics=diagnostics,
                    )
                else:
                    curve = run_rotation(panel, orders, model, bps, fills, diagnostics)
                for event in diagnostics:
                    dw.writerow((model, bps, *event))
                symbols = {row[2] for row in fills}
                marks = {
                    x: data[x].bars[data[x].date_to_idx[days[-1]]].close
                    for x in symbols
                    if days[-1] in data[x].date_to_idx
                }
                book = round_trips.aggregate(fills, marks, bps / 20000)
                if abs(book["nav"] - curve[-1]) > 0.01:
                    raise ValueError(
                        f"NAV mismatch {model} {bps}: {book['nav'] - curve[-1]}"
                    )
                for fill in fills:
                    fw.writerow((model, bps, *fill))
                regime = defaultdict(lambda: {"closed": 0, "wins": 0, "net_pnl": 0.0})
                trips = book["round_trips"]
                for t in trips:
                    label = regime_name(
                        __import__("datetime").date.fromisoformat(t["entry"]), cross
                    )
                    g = regime[label]
                    g["closed"] += 1
                    g["wins"] += t["net_pnl"] > 0
                    g["net_pnl"] += t["net_pnl"]
                    tw.writerow(
                        (
                            model,
                            bps,
                            t["symbol"],
                            t["entry"],
                            t["exit"],
                            t["net_pnl"],
                            label,
                        )
                    )
                for position in book["open_positions"]:
                    ow.writerow(
                        (
                            model,
                            bps,
                            position["symbol"],
                            position["quantity"],
                            position["basis"],
                            position["estimated_liquidation_value"],
                            position["partial_realized"],
                            position["entry"],
                        )
                    )
                annual = {}
                for year in sorted({day.year for day in days}):
                    indexes = [i for i, day in enumerate(days) if day.year == year]
                    annual[str(year)] = 100 * (
                        curve[indexes[-1] + 1] / curve[indexes[0]] - 1
                    )
                rows.append(
                    {
                        "model": model,
                        "bps": bps,
                        **rotation.summary(curve, (study.END - study.START).days + 1),
                        "closed_round_trips": len(trips),
                        "win_rate_pct": 100
                        * sum(t["net_pnl"] > 0 for t in trips)
                        / len(trips)
                        if trips
                        else None,
                        "open_instruments": len(book["open_positions"]),
                        "nav": book["nav"],
                        "cash": book["cash"],
                        "realized_pnl": book["realized_pnl"],
                        "unrealized_pnl": book["unrealized_pnl"],
                        "nav_error": book["nav"] - curve[-1],
                        "annual_return_pct": annual,
                        "turnover_inr": sum(
                            qty * price for _, _, _, _, qty, price, _, _ in fills
                        ),
                        "fees_inr": sum(fee for _, _, _, _, _, _, fee, _ in fills),
                        "return_quality": return_quality.summarize(curve),
                        "daily_regimes": regime_metrics.summarize(days, curve, cross),
                        "entry_regimes": dict(regime),
                    }
                )
    sources = (
        __file__,
        precommitted.__file__,
        precommitted_controls.__file__,
        round_trips.__file__,
        rotation.__file__,
        shared.__file__,
        buffer.__file__,
        study.__file__,
        regime_metrics.__file__,
        return_quality.__file__,
    )
    result = {
        "status": "retrospective_exploratory_not_promotable",
        "start": str(study.START),
        "end": str(study.END),
        "data_sha256": study.META["sha256"],
        "source_sha256": {
            Path(p).name: hashlib.sha256(Path(p).read_bytes()).hexdigest()
            for p in sources
        },
        "limitations": [
            "fixed current-cohort survivor bias and incomplete historical membership",
            "adjusted prices and unresolved distributions and demergers",
            "no partial execution or historical live safety evidence",
            "simultaneous sleeve fills retain gross modeled fees",
            "model variants predeclared after previous results were observed",
        ],
        "results": rows,
    }
    (study.HERE / "portfolio_research.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )


PROFILES = ("swing-growth-v3", "swing-growth-v4")
UNIVERSE_MODELS = (
    *PROFILES,
    "fast",
    "breadth",
    "defensive",
    "fast_guard",
    "breadth_buffer",
    "breadth_narrow75",
    "defensive_recovery",
)


def snapshot(root, label, filename, count):
    record = json.loads((root / "universe_snapshots" / filename).read_text())
    raw = base64.b64decode(record[f"{label}_source_csv_base64"], validate=True)
    digest = hashlib.sha256(raw).hexdigest()
    if digest != record[f"{label}_source_sha256"]:
        raise ValueError(f"{label} constituent digest mismatch")
    rows = list(csv.DictReader(raw.decode("utf-8-sig").splitlines()))
    symbols = {r["Symbol"]: (r["ISIN Code"], r["Industry"], r["Series"]) for r in rows}
    if (
        len(rows) != count
        or len(symbols) != count
        or len({r[0] for r in symbols.values()}) != count
        or not all(_valid_isin(v[0]) for v in symbols.values())
    ):
        raise ValueError(f"{label} invalid constituent identities")
    return symbols, {
        "source_url": record[f"{label}_source_url"],
        "sha256": digest,
        "retrieved_at": record["retrieved_at"],
        "declared_window_end": record["window_end"],
        "constituents": count,
    }


def archived_prices(root, isins, expected, *, noticed_symbols=None, observations=None):
    """Read the integrated adapter's digest-validated raw archive."""
    sessions = {}
    for path in (root / "bhavcopy-raw").rglob("*.json"):
        metadata = json.loads(path.read_text())
        day = date.fromisoformat(metadata["session"])
        if date(2014, 1, 1) <= day < study.START or str(day) in expected:
            sessions.setdefault(day, set()).add(metadata["sha256"])
    provider = NseBhavcopyProvider(storage_root=root)
    discovered = set(isins)
    prices = defaultdict(dict)
    accepted, rejected = {}, {}
    for day, candidates in sorted(sessions.items()):
        source = provider._read_cached_session(day)
        if len(candidates) != 1 or source is None or {source.sha256} != candidates:
            rejected[str(day)] = "conflicting_or_unreadable_archive"
            continue
        accepted[day] = source.sha256
        for row in source.rows:
            valid = (
                row.isin not in source.invalid_keys
                and row.symbol not in source.invalid_keys
            )
            noticed = (
                noticed_symbols is not None
                and row.symbol in noticed_symbols
                and row.series == "EQ"
                and valid
                and _valid_isin(row.isin)
            )
            if noticed:
                noticed_symbols[row.symbol].add(row.isin)
            track = (
                observations is not None
                and valid
                and (row.isin in discovered or row.symbol in noticed_symbols)
            )
            if track:
                discovered.add(row.isin)
                if row.volume > 0:
                    observations[day].setdefault(row.symbol, []).append(
                        (row.isin, row.series)
                    )
            if (row.isin in isins or noticed or track) and valid:
                prices[row.isin][day] = study.w.DailyBar(
                    day,
                    float(row.open),
                    float(row.high),
                    float(row.low),
                    float(row.close),
                    row.volume,
                )
    return prices, accepted, rejected


def build_panel(symbols, prices, sessions):
    """Keep a common, continuously marked sample after each security first appears."""
    data, industries, coverage = {}, {}, []
    for symbol, (isin, industry, series) in sorted(symbols.items()):
        bars = prices.get(isin, {})
        usable_dates = sorted(bars)
        first = usable_dates[0] if usable_dates else None
        missing = sum(
            d >= first and d not in bars for d in sessions if first is not None
        )
        reason = (
            "snapshot_series_not_EQ"
            if series != "EQ"
            else "missing_industry"
            if not industry
            else "no_same_isin_bars"
            if not bars
            else "gaps_after_first_bar"
            if missing
            else "insufficient_bars"
            if len(bars) < 241
            else "included"
        )
        coverage.append(
            {
                "symbol": symbol,
                "isin": isin,
                "first_bar": str(first) if first else "",
                "last_bar": str(usable_dates[-1]) if first else "",
                "bars": len(bars),
                "missing_after_first": missing,
                "status": reason,
            }
        )
        if reason == "included":
            industries[symbol] = industry
            data[symbol] = study.w.prepare_symbol_series(
                [bars[d] for d in usable_dates]
            )
    cross = study.w.compute_daily_cross_section(data)
    days = [day for day in sessions if study.START <= day <= study.END]
    if not set(days) <= set(cross[0]):
        absent = sorted(set(days) - set(cross[0]))
        print(
            f"Admitted {len(data)} listings with {len(absent)} whole-cohort gaps. First gap dates: {absent[:8]}",
            flush=True,
        )
        raise ValueError("cohort lacks marks for entire sessions")
    return (
        data,
        cross,
        industries,
        SimpleNamespace(snapshot_for=lambda day: None),
        days,
    ), coverage


def account(panel, model, bps, orders, variants, ranks, *, capital=1_000_000):
    import signal_exit_study  # noqa: PLC0415 - research runner shares this module

    data, cross, industries, _, _ = panel
    fills = []
    if model in PROFILES:
        curve, *_ = precommitted_controls.replay(
            data,
            cross[0],
            ranks,
            industries,
            model,
            study.START,
            study.END,
            bps,
            capital=capital,
            fills=fills,
        )
    elif model in signal_exit_study.FAMILY:
        if capital != 1_000_000:
            raise ValueError("capital sensitivity is limited to base profiles")
        curve, fills = signal_exit_study.selective_study.run(
            panel, variants, model, bps
        )
    else:
        curve = run_rotation(panel, orders, model, bps, fills, [], capital=capital)
    return curve, fills


def terminal_unit_fills(fills, actions):
    """Express executed fills in a common unit for episode accounting only."""
    if not actions:
        return fills
    events = defaultdict(list)
    for day, changes in actions.items():
        for symbol, multiplier in changes.items():
            events[symbol].append((day, multiplier))
    converted = []
    for day, phase, symbol, side, quantity, price, fee, sleeve in fills:
        scale = 1
        for event, multiplier in events[symbol]:
            if event > day:
                scale *= multiplier
        converted.append(
            (day, phase, symbol, side, quantity * scale, price / scale, fee, sleeve)
        )
    return converted


def check_annual_entries(daily, trips, opened):
    daily_entries = Counter()
    for row in daily:
        daily_entries[row["day"][:4]] += row["new_entries"]
    ledger_entries = Counter(row["entry"][:4] for row in (*trips, *opened))
    if daily_entries != ledger_entries:
        raise ValueError(
            "annual entry count differs between daily and instrument fill ledgers"
        )
    return dict(daily_entries)


def annual_fill_audit(daily, book, curve, annual):
    trips = book["round_trips"]
    opening_counts = check_annual_entries(daily, trips, book["open_positions"])
    periods = defaultdict(list)
    closures = defaultdict(list)
    for row in daily:
        periods[row["day"][:4]].append(row)
    for trip in trips:
        closures[trip["exit"][:4]].append(trip["net_pnl"])
    for year, days in periods.items():
        initial, ending = annual[year]
        nav = [initial, *(r["nav"] for r in days)]
        outcomes = closures[year]
        yield {
            "period": year,
            "first_session": days[0]["day"],
            "last_session": days[-1]["day"],
            "partial_period": int(year) == study.END.year
            and study.END.month == 12
            and study.END.day < 31,
            "opening_nav_inr": initial,
            "ending_nav_inr": ending,
            "net_return_pct": 100 * (ending / initial - 1),
            "max_drawdown_pct": -rotation.summary(nav, len(days))["dd"],
            **utilization.summarize(days),
            **closed_fill_accuracy(outcomes),
            "buy_fills": sum(r["buy_fills"] for r in days),
            "sell_fills": sum(r["sell_fills"] for r in days),
            "independent_entry_count": opening_counts[year],
        }
    outcomes = [t["net_pnl"] for t in trips]
    yield {
        "period": "full",
        "first_session": daily[0]["day"],
        "last_session": daily[-1]["day"],
        "partial_period": False,
        "opening_nav_inr": curve[0],
        "ending_nav_inr": curve[-1],
        "net_return_pct": 100 * (curve[-1] / curve[0] - 1),
        "max_drawdown_pct": -rotation.summary(curve, len(daily))["dd"],
        **utilization.summarize(daily),
        **closed_fill_accuracy(outcomes),
        "buy_fills": sum(r["buy_fills"] for r in daily),
        "sell_fills": sum(r["sell_fills"] for r in daily),
        "independent_entry_count": sum(opening_counts.values()),
    }


def closed_fill_accuracy(outcomes):
    wins = sum(amount > 0 for amount in outcomes)
    losses = -sum(min(amount, 0) for amount in outcomes)
    return {
        "closed_round_trips": len(outcomes),
        "closed_wins": wins,
        "win_rate_pct": 100 * wins / len(outcomes) if outcomes else None,
        "profit_factor": sum(max(amount, 0) for amount in outcomes) / losses
        if losses
        else None,
    }


def summarize(
    panel,
    curve,
    fills,
    bps,
    report_cross,
    *,
    share_actions=None,
    gap_marks=None,
    audit_rows=None,
):
    data, cross, _, _, days = panel
    raw = [
        dict(
            zip(
                (
                    "day",
                    "phase",
                    "symbol",
                    "side",
                    "quantity",
                    "price",
                    "fee",
                    "sleeve",
                ),
                (str(f[0]), *f[1:]),
                strict=True,
            )
        )
        for f in fills
    ]
    daily = utilization.reconstruct(
        days,
        data,
        cross,
        raw,
        bps,
        starting_equity=curve[0],
        share_actions=share_actions,
        gap_marks=gap_marks,
    )
    if any(
        abs(row["nav"] - nav) > 0.01 for row, nav in zip(daily, curve[1:], strict=True)
    ):
        raise ValueError("daily NAV differs from reconstructed ledger")
    close_day = days[-1]
    marks = {
        symbol: series.bars[series.date_to_idx[close_day]].close
        for symbol, series in data.items()
        if close_day in series.date_to_idx
    }
    if gap_marks is not None:
        marks.update(gap_marks.get(close_day, {}))
    book = round_trips.aggregate(
        terminal_unit_fills(fills, share_actions),
        marks,
        bps / 20000,
        starting_equity=curve[0],
    )
    if abs(book["nav"] - curve[-1]) > 0.01:
        raise ValueError("terminal NAV differs from instrument ledger")
    trips = book["round_trips"]
    annual = {}
    months = defaultdict(list)
    for i, row in enumerate(daily):
        year = row["day"][:4]
        annual.setdefault(year, [curve[i], 0])
        annual[year][1] = curve[i + 1]
        months[row["day"][:7]].append(row)
    if audit_rows is not None:
        audit_rows.extend(annual_fill_audit(daily, book, curve, annual))
    gap_audit = {}
    if gap_marks is not None:
        gap_audit = {
            "held_unpriced_sessions": sum(
                bool(row["unpriced_positions"]) for row in daily
            ),
            "held_unpriced_instrument_sessions": sum(
                len(row["unpriced_positions"]) for row in daily
            ),
            "ever_unpriced_symbols": sorted(
                {s for row in daily for s in row["unpriced_positions"]}
            ),
            "terminal_unpriced_positions": [
                position
                for position in book["open_positions"]
                if position["symbol"] in daily[-1]["unpriced_positions"]
            ],
        }
    return {
        **rotation.summary(curve, (study.END - study.START).days + 1),
        **utilization.summarize(daily),
        "win_rate_pct": 100 * sum(t["net_pnl"] > 0 for t in trips) / len(trips)
        if trips
        else None,
        "closed_round_trips": len(trips),
        "open_instruments": len(book["open_positions"]),
        "annual_return_pct": {
            year: 100 * (last / first - 1) for year, (first, last) in annual.items()
        },
        "return_quality": return_quality.summarize(curve),
        "daily_regimes": regime_metrics.summarize(days, curve, report_cross),
        **gap_audit,
    }, months


def run_universes(root, *, capital_only=False):  # noqa: C901 - shared research matrix
    import signal_exit_study  # noqa: PLC0415 - research runner shares this module

    specs = (
        ("nifty200", "nifty-universe-v3.json", 200),
        ("nifty500", "nifty100-nifty500.json", 501),
    )
    snapshots = {
        label: snapshot(root, label, filename, count)
        for label, filename, count in specs
    }
    with (study.HERE / "portfolio_utilization_daily.csv").open() as stream:
        expected = {
            row["day"]
            for row in csv.DictReader(stream)
            if row["model"] == PROFILES[0] and row["bps"] == "25"
        }
    prices, archives, rejected = archived_prices(
        root,
        {v[0] for symbols, _ in snapshots.values() for v in symbols.values()},
        expected,
    )
    panels, provenance, coverage_rows = {}, {}, []
    for label, (symbols, provenance[label]) in snapshots.items():
        panels[label], coverage = build_panel(symbols, prices, list(archives))
        coverage_rows.extend(dict(universe=label, **row) for row in coverage)
    if not capital_only:
        study.write_csv(study.HERE / "universe_coverage.csv", coverage_rows)
    missing = sorted(expected - {str(d) for d in archives})
    print(
        f"Raw archives: {len(archives)}. Previously observed sessions absent: {len(missing)}. Admitted: {[(label, len(panel[0])) for label, panel in panels.items()]}",
        flush=True,
    )
    metadata = {
        "snapshots": provenance,
        "archive_digests": {str(d): h for d, h in archives.items()},
        "rejected_archives": rejected,
        "missing_reference_sessions": missing,
    }
    source_path = study.HERE / "universe_sources.json"
    if capital_only:
        if json.loads(source_path.read_text()) != metadata:
            raise ValueError("capital sensitivity sources differ from universe report")
    else:
        source_path.write_text(json.dumps(metadata, indent=2) + "\n")
    if missing:
        raise ValueError(f"{len(missing)} reference sessions missing from raw archives")
    results, month_rows = [], []
    capital_models = (*PROFILES, "fast", "breadth", "defensive")
    report_cross = panels["nifty500"][1]
    for label, panel in panels.items():
        data, cross, _, _, days = panel
        ranks = {
            day: shared.rankings(data, cross, i, data.keys(), profiles=PROFILES)
            for i, day in enumerate(cross[0])
            if study.START <= day <= study.END
        }
        orders = build_orders(panel)
        variants = None if capital_only else signal_exit_study.build(panel)
        if capital_only:
            results.extend(
                capital_accounts(
                    panel, label, orders, ranks, report_cross, capital_models
                )
            )
            continue
        for bps in (25, 50, 100):
            for model in (*UNIVERSE_MODELS, *signal_exit_study.FAMILY):
                print(label, bps, model, flush=True)
                curve, fills = account(panel, model, bps, orders, variants, ranks)
                stats, months = summarize(panel, curve, fills, bps, report_cross)
                results.append(dict(universe=label, model=model, bps=bps, **stats))
                previous = curve[0]
                for month, values in months.items():
                    nav = values[-1]["nav"]
                    month_rows.append(
                        dict(
                            universe=label,
                            model=model,
                            bps=bps,
                            month=month,
                            partial=month == str(days[-1])[:7],
                            return_pct=100 * (nav / previous - 1),
                            **utilization.summarize(values),
                        )
                    )
                    previous = nav
    if capital_only:
        publish_capital(results, source_path)
        return
    by_id = {(r["universe"], r["model"], r["bps"]): r for r in results}
    for row in results:
        row["return_band"] = practical_gates.return_band(row["cagr"])
        if row["universe"] == "nifty500":
            row["comparison_vs_nifty200"] = practical_gates.compare(
                row, by_id["nifty200", row["model"], row["bps"]]
            )
    study.write_csv(study.HERE / "universe_monthly.csv", month_rows)
    files = (
        __file__,
        signal_exit_study.selective_study.__file__,
        rotation.__file__,
        signal_exit_study.__file__,
        precommitted.__file__,
        precommitted_controls.__file__,
        round_trips.__file__,
        practical_gates.__file__,
        utilization.__file__,
    )
    (study.HERE / "universe_results.json").write_text(
        json.dumps(
            {
                "status": "exploratory_fixed_snapshot_unadjusted_prices",
                "source_sha256": {
                    Path(f).name: hashlib.sha256(Path(f).read_bytes()).hexdigest()
                    for f in files
                },
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


def capital_accounts(panel, label, orders, ranks, report_cross, models):
    for bps in (25, 50, 100):
        for model in models:
            for capital in (1_000_000, 2_500_000):
                curve, fills = account(
                    panel, model, bps, orders, None, ranks, capital=capital
                )
                stats, _ = summarize(panel, curve, fills, bps, report_cross)
                yield dict(
                    universe=label,
                    model=model,
                    bps=bps,
                    starting_equity=capital,
                    ending_equity=curve[-1],
                    net_profit_inr=curve[-1] - capital,
                    total_return_pct=100 * (curve[-1] / capital - 1),
                    buy_fills=sum(f[3] == "BUY" for f in fills),
                    sell_fills=sum(f[3] == "SELL" for f in fills),
                    **stats,
                )
                print(label, bps, model, capital, flush=True)


def publish_capital(results, source_path):
    original = json.loads((study.HERE / "universe_results.json").read_text())["results"]
    by_key = {(r["universe"], r["model"], r["bps"]): r for r in original}
    bases = {}
    for row in results:
        key = (row["universe"], row["model"], row["bps"])
        if row["starting_equity"] == 1_000_000:
            for metric in practical_gates.METRICS:
                if abs(row[metric] - by_key[key][metric]) > 1e-9:
                    raise ValueError(f"₹10 lakh baseline failed reproduction for {key}")
            bases[key] = row
        else:
            row["comparison_vs_10_lakh"] = practical_gates.compare(row, bases[key])
    result = {
        "status": "exploratory_capital_sensitivity",
        "price_manifest_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
        "source_sha256": {
            Path(f).name: hashlib.sha256(Path(f).read_bytes()).hexdigest()
            for f in (
                __file__,
                precommitted.__file__,
                precommitted_controls.__file__,
                utilization.__file__,
                round_trips.__file__,
                practical_gates.__file__,
            )
        },
        "results": results,
    }
    (study.HERE / "capital_sensitivity.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
    render_capital(results, bases)


def render_capital(results, bases):
    lines = [
        "# Starting capital sensitivity",
        "",
        "Matched Nifty 200 and Nifty 500 survivor-cohort simulations from 1 January 2015 to 14 December 2026. Controls and rotation families use the same raw archives, date grid and rules at ₹10 lakh and ₹25 lakh. All 30 ₹10 lakh accounts reproduce their prior CAGR, win rate and drawdown. Both the independent daily NAV reconstruction and terminal position ledger reconcile within ₹0.01.",
        "",
        "| Universe | Strategy | Net CAGR % ₹10L → ₹25L | Win % ₹10L → ₹25L | Drawdown % ₹10L → ₹25L | Mean invested % ₹10L → ₹25L | Closed positions ₹10L → ₹25L |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for higher in results:
        if higher["starting_equity"] != 2_500_000 or higher["bps"] != 25:
            continue
        key = (higher["universe"], higher["model"], higher["bps"])
        lower = bases[key]
        cells = [
            f"{lower[k]:.2f} → {higher[k]:.2f}"
            for k in (*practical_gates.METRICS, "mean_exposure_pct")
        ]
        cells.append(f"{lower['closed_round_trips']} → {higher['closed_round_trips']}")
        lines.append(f"| {key[0]} | {key[1]} | " + " | ".join(cells) + " |")
    differences = [
        r["comparison_vs_10_lakh"]["deltas_pp"]
        for r in results
        if "comparison_vs_10_lakh" in r
    ]
    lines += [
        "",
        "Largest absolute movement across all three cost settings was "
        + ", ".join(
            f"{max(abs(d[k]) for d in differences):.2f} pp for {label}"
            for k, label in zip(
                practical_gates.METRICS, ("CAGR", "win rate", "drawdown"), strict=True
            )
        )
        + ".",
        "",
        "V3 and V4 use prior NAV risk and position percentages with cash reserved at the buy limit. Rotation holds one quarter of capital in each sleeve and uses proportional target weights. Fees scale with notional. Whole-share rounding in quantity, reservations and cash availability can change holdings, which can then alter later portfolio choices. The stock price, turnover, sector limits and price gap rules are the same at both balances. The simulation assumes available auction liquidity for the modeled quantity and omits capacity, price impact and fixed or tiered brokerage. The percentage sensitivity here therefore does not measure real execution at either account size.",
        "",
        "The [full results](capital_sensitivity.json) include total percent profit, rupee profit, trade counts, exposure, fees, turnover and every matched difference. [Universe and data limitations](UNIVERSE_REPORT.md).",
        "",
        "Reproduce with the existing command `portfolio_research.py <retained-data-root> --capital-sensitivity` in the project environment.",
    ]
    (study.HERE / "CAPITAL_SENSITIVITY.md").write_text("\n".join(lines) + "\n")


def notice_terms(row, nse):
    text = str(row.get("subject") or "").strip()
    lower = text.casefold()
    share_words = ("split", "sub-division", "subdivision", "bonus", "consolidation")
    material_words = (
        "demerger",
        "merger",
        "amalgamation",
        "scheme",
        "right",
        "distribution",
        "reduction",
        "spin-off",
        "delisting",
    )
    if any(word in lower for word in share_words):
        if any(word in lower for word in material_words) or (
            nse._BONUS.search(text) and nse._SPLIT.search(text)
        ):
            return "other_entitlement", None
        try:
            factor = nse._event_factor(text)
        except nse.DailyProviderError:
            return "other_entitlement", None
        if factor is None or factor <= 0:
            return "other_entitlement", None
        multiplier = (1 / Fraction(factor)).limit_denominator(1000000)
        if (
            multiplier.denominator != 1
            or abs(float(multiplier) * float(factor) - 1) > 1e-12
            or multiplier <= 1
        ):
            return "other_entitlement", None
        return "verified_share_candidate", int(multiplier)
    if any(word in lower for word in material_words):
        return "other_entitlement", None
    if "dividend" in lower or "divdend" in lower or "dividned" in lower:
        return "dividend", None
    return None, None


def match_retained_actions(root, symbols, prices, sessions):  # noqa: C901 - explicit notice admission rules
    from legacy_asof_provider import LegacyAsOfProvider, nse  # noqa: PLC0415

    provider = LegacyAsOfProvider(storage_root=root, as_of=study.END)
    by_isin = {row[0]: symbol for symbol, row in symbols.items()}
    session_set = set(sessions)
    previous = dict(zip(sessions[1:], sessions[:-1], strict=True))
    admitted, unresolved, sources = defaultdict(dict), defaultdict(dict), {}
    audit = []
    for year in range(sessions[0].year, study.END.year + 1):
        revisions = provider.retained_action_notices(year)
        sources[str(year)] = sorted(revisions)
        seen = defaultdict(set)
        for digest, rows in revisions.items():
            for row in rows:
                if row.get("series") not in {"EQ", "BE"}:
                    continue
                source_isin = str(row.get("isin") or "")
                source_symbol = str(row.get("symbol") or "")
                symbol = by_isin.get(source_isin) or (
                    source_symbol if source_symbol in symbols else None
                )
                if symbol is None:
                    continue
                category, multiplier = notice_terms(row, nse)
                if category is None:
                    continue
                try:
                    day = nse._parse_session_date(
                        row.get("exDate"), ("%d-%b-%Y", "%d-%m-%Y")
                    )
                except ValueError:
                    audit.append(
                        {
                            "symbol": symbol,
                            "date": None,
                            "status": "unparsed_ex_date",
                            "subject": str(row.get("subject")),
                        }
                    )
                    continue
                if day <= study.END and day.year == year:
                    seen[day, symbol, source_isin, category, multiplier].add(digest)
        candidates = defaultdict(list)
        for (day, symbol, isin, category, multiplier), hashes in seen.items():
            candidates[day, symbol].append((isin, category, multiplier, hashes))
        for (day, symbol), records in candidates.items():
            share_terms = [record for record in records if record[1] != "dividend"]
            if share_terms:
                isin, category, multiplier, hashes = share_terms[0]
                valid = (
                    len(share_terms) == 1
                    and category == "verified_share_candidate"
                    and hashes == set(revisions)
                    and isin == symbols[symbol][0]
                    and day in session_set
                    and day in prices.get(isin, {})
                    and previous.get(day) in prices.get(isin, {})
                )
                if valid:
                    admitted[day][symbol] = multiplier
                elif day in session_set:
                    unresolved[day][symbol] = "other_entitlement"
                audit.append(
                    {
                        "date": str(day),
                        "symbol": symbol,
                        "status": "admitted" if valid else "unresolved",
                        "notices": [
                            {
                                "category": r[1],
                                "isin": r[0],
                                "multiplier": r[2],
                                "hashes": sorted(r[3]),
                            }
                            for r in share_terms
                        ],
                    }
                )
            if (
                any(record[1] == "dividend" for record in records)
                and day in session_set
            ):
                unresolved[day].setdefault(symbol, "dividend")
    return admitted, unresolved, sources, audit


def causal_feature_panel(panel, actions, *, compute_cross=True):
    """Build forward-normalized indicators without back-adjusting earlier days."""
    raw, cross, industries, members, days = panel
    data = {}
    for symbol, series in raw.items():
        scale = 1
        bars = []
        for bar in series.bars:
            scale *= actions.get(bar.session, {}).get(symbol, 1)
            bars.append(
                study.w.DailyBar(
                    bar.session,
                    bar.open * scale,
                    bar.high * scale,
                    bar.low * scale,
                    bar.close * scale,
                    round(bar.volume / scale),
                )
            )
        data[symbol] = study.w.prepare_symbol_series(bars)
    if compute_cross:
        cross = study.w.compute_daily_cross_section(data)
    return data, cross, industries, members, days


def breadth_replay(panel, bps, actions=None, report_cross=None, stress_notices=None):
    feature_panel = (
        causal_feature_panel(panel, actions) if actions is not None else panel
    )
    orders = {
        i: rotation.targets(
            feature_panel, i, raw_series=panel[0] if actions is not None else None
        )
        for i in range(0, len(panel[-1]), 5)
    }
    fills = []
    curve = run_rotation(
        panel, orders, "breadth", bps, fills, [], share_actions=actions
    )
    result, _ = summarize(
        panel, curve, fills, bps, report_cross or panel[1], share_actions=actions
    )
    if stress_notices is not None:
        result["unresolved_event_price_stress"] = action_stress(
            panel, curve, fills, actions, stress_notices
        )
    return result, fills


def action_stress(  # noqa: C901 - chronological residual event diagnostics
    panel, curve, fills, actions, notices, dividend_amounts=None, *, held_only=False
):  # noqa: C901 - chronological entitlement and price stress
    """Keep fills fixed and remove only the observed material-event price move."""
    data, _, _, _, days = panel
    quantities = defaultdict(float)
    by_day = defaultdict(list)
    for fill in fills:
        by_day[fill[0]].append(fill)
    stress = [curve[0]]
    audited = []
    dividends_held = 0
    share_events, dividend_events = [], []
    for index, day in enumerate(days):
        factors = actions.get(day, {})
        previous = {symbol: quantities[symbol] for symbol in notices.get(day, {})}
        for symbol, multiplier in factors.items():
            held = quantities[symbol]
            if held:
                share_events.append(
                    {
                        "day": str(day),
                        "symbol": symbol,
                        "prior_qty": held,
                        "new_qty": held * multiplier,
                    }
                )
            quantities[symbol] *= multiplier
        adjustments = {}
        for symbol, kind in notices.get(day, {}).items():
            if symbol not in data:
                continue
            series = data[symbol]
            i = series.date_to_idx.get(day)
            if not i:
                continue
            close = series.bars[i].close
            fills_for_symbol = [f for f in by_day[day] if f[2] == symbol]
            if kind == "dividend":
                if previous[symbol]:
                    dividends_held += 1
                    amount = (dividend_amounts or {}).get((day, symbol))
                    dividend_events.append(
                        {
                            "day": str(day),
                            "symbol": symbol,
                            "prior_qty": previous[symbol],
                            "indicated_gross_inr": float(amount * int(previous[symbol]))
                            if amount is not None
                            else None,
                        }
                    )
                continue
            contribution = (
                quantities[symbol] * close - previous[symbol] * series.bars[i - 1].close
            )
            contribution += sum(
                (q if side == "BUY" else -q) * (close - price)
                for _, _, _, side, q, price, _, _ in fills_for_symbol
            )
            if held_only:
                # An ex-date buyer's subsequent price move does not belong to
                # the opening holder's entitlement exposure. Covered old units
                # stop accruing price changes at their actual sale prices.
                held_units = previous[symbol]
                if not held_units:
                    continue
                if factors.get(symbol, 1) != 1:
                    raise ValueError(
                        "overlapping share action and unresolved notice needs separate attribution"
                    )
                remaining = held_units
                realized = 0.0
                phase_order = {"OPEN": 0, "INTRADAY": 1}
                for f in sorted(fills_for_symbol, key=lambda f: phase_order[f[1]]):
                    if f[3] == "SELL":
                        old = min(f[4], remaining)
                        realized += old * f[5]
                        remaining -= old
                contribution = (
                    remaining * close + realized - held_units * series.bars[i - 1].close
                )
            if previous[symbol] or (fills_for_symbol and not held_only):
                adjustments[symbol] = contribution
                audited.append(
                    {
                        "day": str(day),
                        "symbol": symbol,
                        "removed_price_move_inr": contribution,
                        "prior_qty": previous[symbol],
                        "prior_market_value_inr": previous[symbol]
                        * series.bars[i - 1].close,
                    }
                )
        for _, _, symbol, side, quantity, _, _, _ in by_day[day]:
            quantities[symbol] += quantity if side == "BUY" else -quantity
        stress.append(
            stress[-1] * (curve[index + 1] - sum(adjustments.values())) / curve[index]
        )
    return {
        "modeled_with_material_event_price_moves_removed": rotation.summary(
            stress, (study.END - study.START).days + 1
        ),
        "affected_material_symbol_days": len(audited),
        "dividend_symbol_days_held_before_open": dividends_held,
        "events": audited,
        "share_events_held": share_events,
        "dividend_events_held": dividend_events,
        "indicated_dividend_gross_inr": sum(
            row["indicated_gross_inr"] or 0 for row in dividend_events
        ),
        "dividend_credits_booked_inr": 0.0,
    }


def match_symbol_sessions(raw, adjusted, market_sessions):
    """Compare both price bases only where the same instrument-days are present."""
    left, right, differences = {}, {}, []
    for name, raw_history in raw.items():
        adjusted_history = adjusted[name]
        first = max(raw_history.bars[0].session, adjusted_history.bars[0].session)
        dates = {day for day in market_sessions if day >= first}
        common = (
            set(raw_history.date_to_idx) & set(adjusted_history.date_to_idx) & dates
        )
        if dates != common or len(common) < 241:
            differences.append(
                {
                    "symbol": name,
                    "status": "excluded",
                    "missing_sessions": len(dates - common),
                }
            )
            continue
        if (
            first != raw_history.bars[0].session
            or first != adjusted_history.bars[0].session
        ):
            differences.append(
                {
                    "symbol": name,
                    "status": "trimmed_to_common_first_bar",
                    "first": str(first),
                }
            )
        left[name] = study.w.prepare_symbol_series(
            [b for b in raw_history.bars if b.session in common]
        )
        right[name] = study.w.prepare_symbol_series(
            [b for b in adjusted_history.bars if b.session in common]
        )
    return left, right, differences


def reconcile_breadth(root):  # noqa: C901 - fixed research matrix
    source = json.loads((study.HERE / "universe_sources.json").read_text())
    specs = (
        ("nifty200", "nifty-universe-v3.json", 200),
        ("nifty500", "nifty100-nifty500.json", 501),
    )
    snapshots = {
        label: snapshot(root, label, path, count) for label, path, count in specs
    }
    for label, (_, meta) in snapshots.items():
        if meta != source["snapshots"][label]:
            raise ValueError("snapshot changed since the paired universe run")
    # Preserve warm-up and the exact scored session grid from the paired run.
    sessions = [date.fromisoformat(value) for value in source["archive_digests"]]
    wanted = {str(day) for day in sessions if day >= study.START}
    prices, accepted, rejected = archived_prices(
        root,
        {row[0] for symbols, _ in snapshots.values() for row in symbols.values()},
        wanted,
    )
    if (
        rejected
        or {str(d): h for d, h in accepted.items()} != source["archive_digests"]
    ):
        raise ValueError("raw archive revision differs from paired run")
    adjusted = study.load(root)
    static = SimpleNamespace(snapshot_for=lambda day: None)
    results, evidence = [], {}
    all_fills = []
    for label, (symbols, _) in snapshots.items():
        panel, _ = build_panel(symbols, prices, sessions)
        acts, unresolved, hashes, event_audit = match_retained_actions(
            root, symbols, prices, sessions
        )
        branches = {
            "raw_reference": (panel, None),
            "raw_with_verified_share_actions": (panel, acts),
        }
        pair_differences = []
        if label == "nifty200":
            data, _, _, _, days = adjusted
            align = set(sessions)
            trimmed = {
                name: study.w.prepare_symbol_series(
                    [bar for bar in series.bars if bar.session in align]
                )
                for name, series in data.items()
            }
            common = {name: trimmed[name] for name in panel[0] if name in trimmed}
            if set(common) != set(panel[0]) or days != panel[-1]:
                raise ValueError(
                    "adjusted/raw comparison is not on the same symbols and scored dates"
                )
            paired_industries = {
                name: symbols[name][1] for name in trimmed if name in symbols
            }
            if set(paired_industries) != set(trimmed):
                raise ValueError(
                    "official snapshots do not describe the adjusted cohort"
                )
            paired_raw, paired_adjusted, pair_differences = match_symbol_sessions(
                panel[0], common, sessions
            )
            for branch, paired in (
                ("raw_identical_symbol_sessions", paired_raw),
                ("adjusted_identical_symbol_sessions", paired_adjusted),
            ):
                branches[branch] = (
                    (
                        paired,
                        study.w.compute_daily_cross_section(paired),
                        paired_industries,
                        static,
                        days,
                    ),
                    None,
                )
            branches.update(
                {
                    "adjusted_reference": (adjusted, None),
                    "adjusted_aligned_static_all": (
                        (
                            trimmed,
                            study.w.compute_daily_cross_section(trimmed),
                            paired_industries,
                            static,
                            days,
                        ),
                        None,
                    ),
                    "adjusted_aligned_static_matched": (
                        (
                            common,
                            study.w.compute_daily_cross_section(common),
                            paired_industries,
                            static,
                            days,
                        ),
                        None,
                    ),
                }
            )
        evidence[label] = {
            "revisions_by_year": hashes,
            "admitted": sum(map(len, acts.values())),
            "paired_symbol_session_differences": pair_differences,
            "notices": event_audit,
            "missing_years": [year for year, digests in hashes.items() if not digests],
        }
        for branch, (branch_panel, actions) in branches.items():
            print(label, branch, flush=True)
            for bps in (25, 50, 100):
                result, fills = breadth_replay(
                    branch_panel,
                    bps,
                    actions,
                    stress_notices=unresolved if actions is not None else None,
                )
                results.append(
                    dict(
                        universe=label,
                        branch=branch,
                        bps=bps,
                        names=len(branch_panel[0]),
                        **result,
                    )
                )
                if actions is not None:
                    all_fills.extend(
                        dict(
                            zip(
                                (
                                    "universe",
                                    "bps",
                                    "day",
                                    "phase",
                                    "symbol",
                                    "side",
                                    "qty",
                                    "raw_open",
                                    "fee",
                                    "sleeve",
                                ),
                                (label, bps, *fill),
                                strict=True,
                            )
                        )
                        for fill in fills
                    )
    study.write_csv(study.HERE / "breadth_reconciliation_raw_fills.csv", all_fills)
    (study.HERE / "breadth_reconciliation.json").write_text(
        json.dumps(
            {
                "status": "retrospective_partial_action_coverage",
                "adjusted_sha256": study.META["sha256"],
                "raw_manifest_sha256": hashlib.sha256(
                    (study.HERE / "universe_sources.json").read_bytes()
                ).hexdigest(),
                "action_evidence": evidence,
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


_RUPEES_PER_SHARE = re.compile(
    r"\b(?:rs|re)\.?\s*([0-9]+(?:\.[0-9]+)?)\s*(?:/[-–]?\s*)?per\s+(?:equity\s+)?share\b",
    re.IGNORECASE,
)
ACTION_MATRIX_MODELS = (*PROFILES, "fast", "defensive", "breadth", "breadth_buffer")


def indicated_dividends(provider, symbols, sources, notices):  # noqa: C901 - conservative evidence checks
    """Require identity, record date, amount and agreement for an unbooked estimate."""
    by_isin = {row[0]: symbol for symbol, row in symbols.items()}
    accepted = {}
    for year, hashes in sources.items():
        revisions = provider.retained_action_notices(int(year))
        if set(revisions) != set(hashes):
            raise ValueError("action revisions changed during replay")
        observations = defaultdict(lambda: defaultdict(list))
        for digest, records in revisions.items():
            for row in records:
                symbol = by_isin.get(row.get("isin"))
                if symbol is None or row.get("series") not in {"EQ", "BE"}:
                    continue
                terms = str(row.get("subject") or "")
                lower = terms.casefold()
                if "dividend" not in lower:
                    continue
                try:
                    day = datetime.strptime(str(row.get("exDate")), "%d-%b-%Y").date()
                except ValueError:
                    continue
                if notices.get(day, {}).get(symbol) != "dividend":
                    continue
                amounts = _RUPEES_PER_SHARE.findall(terms)
                try:
                    record_date = datetime.strptime(
                        str(row.get("recDate")), "%d-%b-%Y"
                    ).date()
                except ValueError:
                    record_date = None
                value = None
                if (
                    len(amounts) == 1
                    and record_date is not None
                    and record_date >= day
                    and not any(
                        word in lower
                        for word in (
                            "cancel",
                            "withdraw",
                            "%",
                            "special and",
                            "per adr",
                            "bonus",
                            "split",
                        )
                    )
                ):
                    value = Decimal(amounts[0]), record_date
                observations[day, symbol][digest].append(value)
        for key, observed in observations.items():
            if set(observed) != set(hashes) or any(
                len(values) != 1 for values in observed.values()
            ):
                continue
            values = {value[0] for value in observed.values()}
            if len(values) == 1 and None not in values:
                amount, _ = values.pop()
                if amount > 0:
                    accepted[key] = amount
    return accepted


def matrix_inputs(root, *, extra_isins=(), noticed_symbols=None, observations=None):
    previous = json.loads((study.HERE / "universe_sources.json").read_text())
    snapshots = {
        label: snapshot(root, label, filename, count)
        for label, filename, count in (
            ("nifty200", "nifty-universe-v3.json", 200),
            ("nifty500", "nifty100-nifty500.json", 501),
        )
    }
    if {label: meta for label, (_, meta) in snapshots.items()} != previous["snapshots"]:
        raise ValueError("constituent snapshot differs from original paired run")
    sessions = [date.fromisoformat(value) for value in previous["archive_digests"]]
    prices, accepted, rejected = archived_prices(
        root,
        {v[0] for symbols, _ in snapshots.values() for v in symbols.values()}
        | set(extra_isins),
        {str(d) for d in sessions if d >= study.START},
        noticed_symbols=noticed_symbols,
        observations=observations,
    )
    if (
        rejected
        or {str(d): sha for d, sha in accepted.items()} != previous["archive_digests"]
    ):
        raise ValueError("raw price archive differs from original paired run")
    return snapshots, prices, sessions


def matrix_decisions(panel, actions, *, cupid_cutoff=False, dated_membership=False):
    featured = (
        panel
        if actions is None
        else causal_feature_panel(panel, actions, compute_cross=not dated_membership)
    )
    if cupid_cutoff:
        featured = cupid_membership_sensitivity(featured)
    if dated_membership:
        featured = membership_cross_section(featured)
    data, cross, _, _, days = featured
    raw = panel[0]
    raw_safety = study.w._MIN_PRICE_INR
    ranks = {}
    for index, day in enumerate(cross[0]):
        if not study.START <= day <= study.END:
            continue
        members = (
            data
            if actions is None
            else [
                name
                for name, series in (
                    (name, raw[name]) for name in study.cohort(raw, panel[3], day)
                )
                if day in series.date_to_idx
                and series.bars[series.date_to_idx[day]].close >= raw_safety
            ]
        )
        ranks[day] = shared.rankings(data, cross, index, members, profiles=PROFILES)
    orders = {
        i: rotation.targets(featured, i, raw_series=None if actions is None else raw)
        for i in range(0, len(days), 5)
    }
    return featured, ranks, orders


def matrix_account(
    panel,
    featured,
    ranks,
    orders,
    model,
    bps,
    capital,
    actions,
    locked_symbols=None,
    *,
    entry_blocked=None,
    gap_marks=None,
    announced_exits=None,
    liquidity=None,
):
    data, cross, industries, _, _ = panel
    fills = []
    if model in PROFILES:
        curve, *_ = precommitted_controls.replay(
            data,
            cross[0],
            ranks,
            industries,
            model,
            study.START,
            study.END,
            bps,
            capital=capital,
            fills=fills,
            share_actions=actions,
            feature_data=featured[0] if actions is not None else None,
            locked_symbols=locked_symbols,
            entry_blocked=entry_blocked,
            gap_marks=gap_marks,
            announced_exits=announced_exits,
            liquidity=liquidity,
        )
    else:
        curve = run_rotation(
            panel,
            orders,
            model,
            bps,
            fills,
            [],
            capital=capital,
            share_actions=actions,
            locked_symbols=locked_symbols,
            entry_blocked=entry_blocked,
            gap_marks=gap_marks,
            announced_exits=announced_exits,
            liquidity=liquidity,
        )
    for day, phase, symbol, side, _, price, _, _ in fills:
        series = data[symbol]
        bar = series.bars[series.date_to_idx[day]]
        if (
            symbol in (actions or {}).get(day, {})
            or symbol in (locked_symbols or {}).get(day, ())
            or (side == "BUY" and symbol in (entry_blocked or {}).get(day, ()))
            or (phase == "OPEN" and abs(price - bar.open) > 1e-8)
            or not bar.low - 1e-8 <= price <= bar.high + 1e-8
        ):
            raise ValueError(
                f"fill inconsistent with raw session or action: {symbol} {day}"
            )
    return curve, fills


def run_action_matrix(root):  # noqa: C901 - fixed research matrix
    from legacy_asof_provider import LegacyAsOfProvider  # noqa: PLC0415

    snapshots, prices, sessions = matrix_inputs(root)
    provider = LegacyAsOfProvider(storage_root=root)
    study_path = study.HERE
    panels = {}
    evidence = {}
    for label, (symbols, _) in snapshots.items():
        panels[label], coverage = build_panel(symbols, prices, sessions)
        actions, notices, revisions, audit = match_retained_actions(
            root, symbols, prices, sessions
        )
        amounts = indicated_dividends(provider, symbols, revisions, notices)
        evidence[label] = (
            actions,
            notices,
            amounts,
            {"coverage": coverage, "revisions": revisions, "audit": audit},
        )
    results, month_rows = [], []
    raw_fills = study_path / "action_matrix_fills.csv"
    with raw_fills.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            (
                "universe",
                "variant",
                "model",
                "capital",
                "bps",
                "day",
                "phase",
                "symbol",
                "side",
                "qty",
                "price",
                "fee",
                "sleeve",
            )
        )
        for label, panel in panels.items():
            checked_actions, notices, amounts, _ = evidence[label]
            for variant, actions in (
                ("raw_control", None),
                ("verified_actions", checked_actions),
            ):
                print(f"{label} {variant} decisions", flush=True)
                featured, ranks, orders = matrix_decisions(panel, actions)
                for model in ACTION_MATRIX_MODELS:
                    for capital in (1_000_000, 2_500_000):
                        for bps in (25, 50, 100):
                            curve, fills = matrix_account(
                                panel,
                                featured,
                                ranks,
                                orders,
                                model,
                                bps,
                                capital,
                                actions,
                            )
                            result, months = summarize(
                                panel,
                                curve,
                                fills,
                                bps,
                                panels["nifty500"][1],
                                share_actions=actions,
                            )
                            key = {
                                "universe": label,
                                "variant": variant,
                                "model": model,
                                "capital": capital,
                                "bps": bps,
                            }
                            result.update(key, ending_equity=curve[-1])
                            if actions is not None:
                                result["entitlements"] = action_stress(
                                    panel, curve, fills, actions, notices, amounts
                                )
                            results.append(result)
                            writer.writerows(
                                (label, variant, model, capital, bps, *fill)
                                for fill in fills
                            )
                            if actions is not None:
                                previous = curve[0]
                                for month, rows in months.items():
                                    nav = rows[-1]["nav"]
                                    month_rows.append(
                                        dict(
                                            **key,
                                            month=month,
                                            net_return_pct=100 * (nav / previous - 1),
                                            **utilization.summarize(rows),
                                        )
                                    )
                                    previous = nav
                    print(f"{label} {variant} {model} complete", flush=True)
    study.write_csv(study_path / "action_matrix_monthly.csv", month_rows)
    sources = (
        __file__,
        precommitted.__file__,
        precommitted_controls.__file__,
        rotation.__file__,
        round_trips.__file__,
        utilization.__file__,
        study_path / "legacy_asof_provider.py",
    )
    audit = {
        "raw_manifest_sha256": hashlib.sha256(
            (study_path / "universe_sources.json").read_bytes()
        ).hexdigest(),
        "source_sha256": {
            Path(path).name: hashlib.sha256(Path(path).read_bytes()).hexdigest()
            for path in sources
        },
        "fills_sha256": hashlib.sha256(raw_fills.read_bytes()).hexdigest(),
        "evidence": {
            label: {**parts[3], "qualified_unbooked_dividend_amounts": len(parts[2])}
            for label, parts in evidence.items()
        },
        "results": results,
    }
    (study_path / "action_matrix.json").write_text(json.dumps(audit, indent=2) + "\n")


GAP_FAMILIES = ("fast", "breadth", "defensive")
GAP_VARIANTS = (
    "reference",
    "persistent_leadership",
    "one_per_industry",
    "peak_close_exit",
)


def worst_drawdown_indexes(curve):
    peak = start = trough = 0
    worst = 0.0
    for i, nav in enumerate(curve):
        if nav >= curve[peak]:
            peak = i
        elif nav / curve[peak] - 1 < worst:
            worst = nav / curve[peak] - 1
            start, trough = peak, i
    return start, trough


def marked_loss_attribution(panel, curve, fills, actions, bps):  # noqa: C901 - independently reconcile marked P&L
    raw, _, industries, _, days = panel
    westart, weend = worst_drawdown_indexes(curve)
    fee_rate = bps / 20000
    byday = defaultdict(list)
    for row in fills:
        byday[row[0]].append(row)
    previous = {}
    quantities = defaultdict(int)
    by_name = defaultdict(float)
    drawdown = defaultdict(float)
    exposure = defaultdict(float)
    peak_exposure = defaultdict(float)
    rebalance_count = 0
    for index, day in enumerate(days):
        for symbol, factor in actions.get(day, {}).items():
            if symbol in quantities:
                quantities[symbol] *= factor
        cash_change = defaultdict(float)
        for _, _, symbol, side, qty, price, fee, _ in byday[day]:
            delta = qty if side == "BUY" else -qty
            quantities[symbol] += delta
            cash_change[symbol] -= delta * price + fee
            if quantities[symbol] == 0:
                del quantities[symbol]
        marks = {
            s: q * raw[s].bars[raw[s].date_to_idx[day]].close
            for s, q in quantities.items()
        }
        session = {
            s: (marks.get(s, 0.0) - previous.get(s, 0.0)) * (1 - fee_rate)
            + cash_change[s]
            for s in previous.keys() | marks.keys() | cash_change.keys()
        }
        if abs(sum(session.values()) - (curve[index + 1] - curve[index])) > 0.01:
            raise ValueError("issuer contribution does not reconcile to daily NAV")
        today = defaultdict(float)
        for symbol, pnl in session.items():
            by_name[symbol] += pnl
            if westart < index + 1 <= weend:
                drawdown[symbol] += pnl
        for symbol, value in marks.items():
            today[industries[symbol]] += value / curve[index + 1]
        for sector, weight in today.items():
            exposure[sector] += weight
            peak_exposure[sector] = max(peak_exposure[sector], weight)
        previous = marks
        rebalance_count += bool(byday[day])
    sectors = defaultdict(float)
    sector_drawdown = defaultdict(float)
    for symbol, pnl in by_name.items():
        sectors[industries[symbol]] += pnl
    for symbol, pnl in drawdown.items():
        sector_drawdown[industries[symbol]] += pnl
    return {
        "nav_change_inr": curve[-1] - curve[0],
        "symbol_net_pnl_inr": dict(by_name),
        "industry_net_pnl_inr": dict(sectors),
        "industry_mean_exposure_pct": {
            name: 100 * v / len(days) for name, v in exposure.items()
        },
        "industry_peak_exposure_pct": {
            name: 100 * v for name, v in peak_exposure.items()
        },
        "drawdown_peak": str(days[westart - 1]) if westart else "initial_cash",
        "drawdown_trough": str(days[weend - 1]) if weend else "initial_cash",
        "drawdown_change_inr": curve[weend] - curve[westart],
        "drawdown_symbol_pnl_inr": dict(drawdown),
        "drawdown_industry_pnl_inr": dict(sector_drawdown),
        "sessions_with_fills": rebalance_count,
    }


def leadership_outcomes(panel, features, fills, actions, bps):
    """Close-to-close outcomes from executed entries, with explicit censoring."""
    raw, _, _, _, days = panel
    adjusted = features[0]
    final = days[-1]
    marks = {
        s: series.bars[series.date_to_idx[final]].close for s, series in raw.items()
    }
    account = round_trips.aggregate(
        terminal_unit_fills(fills, actions), marks, bps / 20000
    )
    opening_prices = {}
    for day, _, symbol, side, _, price, _, _ in sorted(
        fills, key=lambda row: (row[0], row[1] != "OPEN")
    ):
        if side == "BUY":
            opening_prices.setdefault((str(day), symbol), price)
    tags = {
        "mature": 0,
        "negative": 0,
        "censored": 0,
        "negative_and_realized_losses": 0,
    }
    losses_by_industry = defaultdict(float)
    for position in [*account["round_trips"], *account["open_positions"]]:
        start = date.fromisoformat(position["entry"])
        symbol = position["symbol"]
        series = adjusted[symbol]
        entry_index = series.date_to_idx[start]
        cash_bar = raw[symbol].bars[raw[symbol].date_to_idx[start]]
        if entry_index + 19 >= len(series.bars):
            tags["censored"] += 1
            continue
        buy = opening_prices[str(start), symbol] * (
            series.bars[entry_index].close / cash_bar.close
        )
        terminal = series.bars[entry_index + 19].close
        net = (terminal / buy) * (1 - bps / 20000) / (1 + bps / 20000) - 1
        tags["mature"] += 1
        if net < 0:
            tags["negative"] += 1
            if position.get("net_pnl", 0) < 0:
                tags["negative_and_realized_losses"] += 1
                industry = panel[2][symbol]
                losses_by_industry[industry] += position["net_pnl"]
    tags["realized_losses_among_failed_leadership_inr"] = dict(losses_by_industry)
    return tags


def run_performance_gap(root):  # noqa: C901 - fixed test and attribution matrix
    snapshots, prices, sessions = matrix_inputs(root)
    prior = json.loads((study.HERE / "action_matrix.json").read_text())
    lookup = {
        (r["universe"], r["model"], r["bps"]): r
        for r in prior["results"]
        if r["variant"] == "verified_actions" and r["capital"] == 1_000_000
    }
    panels, evidence = {}, {}
    for label, (symbols, _) in snapshots.items():
        panels[label], coverage = build_panel(symbols, prices, sessions)
        actions, notices, revisions, _ = match_retained_actions(
            root, symbols, prices, sessions
        )
        if (
            revisions != prior["evidence"][label]["revisions"]
            or coverage != prior["evidence"][label]["coverage"]
        ):
            raise ValueError("action or cohort evidence differs from baseline")
        evidence[label] = actions, notices
    results, attribution = [], []
    for label, panel in panels.items():
        print(label, "building frozen targets", flush=True)
        actions, notices = evidence[label]
        feature_panel = causal_feature_panel(panel, actions)
        raw = panel[0]
        options = {
            "reference": {},
            "persistent_leadership": {"persistence": True},
            "one_per_industry": {"sector_cap": 1},
        }
        options_by_review = {
            name: {
                i: rotation.targets(feature_panel, i, raw_series=raw, **params)
                for i in range(0, len(panel[-1]), 5)
            }
            for name, params in options.items()
        }
        for model in GAP_FAMILIES:
            for variant in GAP_VARIANTS:
                for bps in (25, 50, 100):
                    orders = options_by_review[
                        "reference" if variant == "peak_close_exit" else variant
                    ]
                    fills = []
                    curve = run_rotation(
                        panel,
                        orders,
                        model,
                        bps,
                        fills,
                        [],
                        share_actions=actions,
                        peak_exit_features=feature_panel[0]
                        if variant == "peak_close_exit"
                        else None,
                    )
                    row, _ = summarize(
                        panel,
                        curve,
                        fills,
                        bps,
                        panels["nifty500"][1],
                        share_actions=actions,
                    )
                    baseline = lookup[label, model, bps]
                    if variant == "reference":
                        for metric in practical_gates.METRICS:
                            if abs(row[metric] - baseline[metric]) > 1e-9:
                                raise ValueError(
                                    f"unmodified control changed: {label} {model} {bps} {metric}"
                                )
                        if bps == 25:
                            a = marked_loss_attribution(
                                panel, curve, fills, actions, bps
                            )
                            a["leadership_20_session"] = leadership_outcomes(
                                panel, feature_panel, fills, actions, bps
                            )
                            a["unbooked_entitlements"] = baseline["entitlements"]
                            attribution.append(dict(universe=label, model=model, **a))
                    row.update(
                        universe=label,
                        model=model,
                        variant=variant,
                        bps=bps,
                        band=practical_gates.return_band(row["cagr"]),
                        versus={
                            name: practical_gates.compare(row, lookup[label, name, bps])
                            for name in (model, *PROFILES)
                        },
                    )
                    results.append(row)
                print(label, model, variant, "complete", flush=True)
    evidence_files = (
        study.HERE / "action_matrix.json",
        study.HERE / "universe_sources.json",
        study.HERE / "practical_hypotheses.md",
    )
    source_paths = (
        __file__,
        precommitted.__file__,
        rotation.__file__,
        round_trips.__file__,
        utilization.__file__,
    )
    (study.HERE / "performance_gap.json").write_text(
        json.dumps(
            {
                "starting_equity_inr": 1_000_000,
                "scored_dates": len(panels["nifty200"][-1]),
                "inputs_sha256": {
                    path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in evidence_files
                },
                "source_sha256": {
                    Path(path).name: hashlib.sha256(Path(path).read_bytes()).hexdigest()
                    for path in source_paths
                },
                "attribution": attribution,
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


# Event-specific cross-references, never a general symbol-only identity join.
BONUS_IDENTITY_EVIDENCE = (
    (
        "CUPID",
        "2026-03-09",
        "INE509F01011",
        "INE509F01029",
        5,
        "2026-03-11",
        "https://nsearchives.nseindia.com/content/circulars/CML73156.pdf",
    ),
    (
        "GODFRYPHLP",
        "2025-09-16",
        "INE260B01010",
        "INE260B01028",
        3,
        "2025-09-18",
        "https://nsearchives.nseindia.com/content/circulars/CML70099.pdf",
    ),
    (
        "IEX",
        "2021-12-03",
        "INE022Q01012",
        "INE022Q01020",
        3,
        "2021-12-13",
        "https://www.bseindia.com/bseplus/AnnualReport/540750/74089540750.pdf#page=130",
    ),
    (
        "BLS",
        "2022-12-08",
        "INE153T01019",
        "INE153T01027",
        2,
        "2022-12-22",
        "https://demo.blsinternational.com/assets/pdf/shareholder-general-meetings/annual-general-meeting/39th/Annual-Report-For-FY2022-23.pdf#page=69",
    ),
    (
        "BLS",
        "2022-05-13",
        "INE153T01019",
        "INE153T01027",
        2,
        "2022-05-27",
        "https://demo.blsinternational.com/assets/pdf/shareholder-general-meetings/annual-general-meeting/39th/Annual-Report-For-FY2022-23.pdf#page=69",
    ),
)

# A distribution is a claim on a separate security, not a parent share factor.
# Fractions remain unvalued. The holding overlay never sells or reinvests a child.
DEMERGER_EVIDENCE = (
    (
        "ADANIENT",
        "INE423A01024",
        "2015-06-03",
        "2015-06-04",
        (
            ("ADANIPORTS", "INE742F01042", 14123, 10000, "2015-06-16"),
            ("ADANIPOWER", "INE814H01011", 18596, 10000, "2015-06-16"),
            ("ADANITRANS", "INE931S01010", 1, 1, "2015-07-31"),
        ),
        (
            "https://bsmedia.business-standard.com/_media/bs/data/announcements/bse/30012015/Adani_Enterprises_Ltd2_300115.pdf",
            "https://nsearchives.nseindia.com/content/circulars/CML30372.pdf",
            "https://www.business-standard.com/article/news-cm/adani-ports-sez-and-adani-power-slip-after-listing-of-fresh-shares-115061600281_1.html",
        ),
    ),
    (
        "ADANIENT",
        "INE423A01024",
        "2018-09-06",
        "2018-09-07",
        (("ADANIGAS", "INE399L01023", 1, 1, "2018-11-05"),),
        (
            "https://www.adanienterprises.com/-/media/project/enterprises/investors/corporate-governance/scheme-of-arrangement-between-ael-and-agel/demerger-cost-apportionment.pdf",
            "https://www.adani.com/newsroom/media-releases/adani-gas-ltd-gets-listed-slated-to-be-the-largest-cgd-company-in-india",
        ),
    ),
    (
        "VEDL",
        "INE205A01025",
        "2026-04-30",
        "2026-05-01",
        (
            ("VAML", "INE1CDF01017", 1, 1, "2026-06-15"),
            ("VOGL", "INE704J01044", 1, 1, "2026-06-15"),
            ("VEDPOWER", "INE694L01019", 1, 1, "2026-06-15"),
            ("VISL", "INE1CLE01013", 1, 1, "2026-06-15"),
        ),
        (
            "https://www.vedantalimited.com/uploads/shareholder-information/scheme-arrangement/VEDLSEIntimationRecordDate20April2026signed.pdf",
            "https://nsearchives.nseindia.com/content/circulars/CML74703.pdf",
            "https://nsearchives.nseindia.com/corporate/VedantaPower_23092026152313_VPLPostalBallotNotice23062026Signed.pdf",
        ),
    ),
)
CHILD_SPLIT_DATE = date(2025, 9, 22)
CHILD_SPLIT_ISIN = "INE814H01029"


def verified_bonus_exceptions(panel, symbols, actions, notices, revisions, audit):
    locked, accepted = defaultdict(set), []
    raw, _, _, _, days = panel
    for (
        symbol,
        token,
        old_isin,
        exchange_isin,
        factor,
        trade_token,
        source,
    ) in BONUS_IDENTITY_EVIDENCE:
        if symbol not in raw:
            continue
        day, trade = date.fromisoformat(token), date.fromisoformat(trade_token)
        candidates = [a for a in audit if a["date"] == token and a["symbol"] == symbol]
        terms = candidates[0]["notices"] if len(candidates) == 1 else []
        series = raw[symbol]
        if not (
            len(terms) == 1
            and terms[0]["isin"] == old_isin
            and terms[0]["category"] == "verified_share_candidate"
            and terms[0]["multiplier"] == factor
            and terms[0]["hashes"] == revisions[str(day.year)]
            and symbols[symbol][0] == exchange_isin
            and day in series.date_to_idx
            and series.date_to_idx[day] > 0
            and trade in series.date_to_idx
            and trade > day
        ):
            raise ValueError(
                f"official event override no longer matches retained sources: {symbol} {day}"
            )
        actions[day][symbol] = factor
        notices[day].pop(symbol, None)
        for session in days:
            if day <= session < trade:
                locked[session].add(symbol)
        accepted.append(
            {
                "symbol": symbol,
                "ex_date": token,
                "tradable_from": trade_token,
                "multiplier": factor,
                "notice_isin": old_isin,
                "exchange_isin": exchange_isin,
                "official_source": source,
            }
        )
    return locked, accepted


def verified_child_claims(panel, symbols, fills, actions, child_prices, audit, bps):  # noqa: C901 - in-kind claim and quote timeline
    data, _, _, _, days = panel
    claims_by_ex = defaultdict(list)
    for parent, isin, ex, record, legs, sources in DEMERGER_EVIDENCE:
        if parent not in data:
            continue
        notice = [r for r in audit if r["date"] == ex and r["symbol"] == parent]
        if (
            symbols[parent][0] != isin
            or len(notice) != 1
            or not any(term["isin"] == isin for term in notice[0]["notices"])
        ):
            raise ValueError(
                f"missing exact retained parent action identity: {parent} {ex}"
            )
        claims_by_ex[date.fromisoformat(ex)].append((parent, record, legs, sources))
    by_day = defaultdict(list)
    for fill in fills:
        by_day[fill[0]].append(fill)
    holdings, claims = defaultdict(int), []
    marked_values, complete_flags = [], []
    for day in days:
        for parent, record, legs, sources in claims_by_ex.get(day, ()):
            if not holdings[parent]:
                continue
            for child, isin, num, den, first in legs:
                units, fraction = divmod(holdings[parent] * num, den)
                claims.append(
                    {
                        "parent": parent,
                        "observed_ex_session": str(day),
                        "record_date": record,
                        "prior_parent_shares": holdings[parent],
                        "child": child,
                        "isin": isin,
                        "shares": units,
                        "fraction_numerator": fraction,
                        "fraction_denominator": den,
                        "mark_not_before": first,
                        "official_sources": sources,
                        "first_mark": None,
                        "terminal_mark": None,
                    }
                )
        for symbol, multiplier in actions.get(day, {}).items():
            holdings[symbol] *= multiplier
        for _, _, symbol, side, qty, _, _, _ in by_day[day]:
            holdings[symbol] += qty if side == "BUY" else -qty
        total = 0.0
        complete = True
        for claim in claims:
            if not claim["shares"]:
                continue
            after_power_split = (
                claim["child"] == "ADANIPOWER" and day >= CHILD_SPLIT_DATE
            )
            quote_isin = CHILD_SPLIT_ISIN if after_power_split else claim["isin"]
            quantity = claim["shares"] * (5 if after_power_split else 1)
            bar = child_prices.get(quote_isin, {}).get(day)
            if str(day) < claim["mark_not_before"] or bar is None:
                complete = False
                continue
            value = quantity * bar.close * (1 - bps / 20000)
            mark = {
                "session": str(day),
                "isin": quote_isin,
                "qty": quantity,
                "raw_close": bar.close,
                "net_mark": value,
            }
            if claim["first_mark"] is None:
                claim["first_mark"] = mark
            if day == days[-1]:
                claim["terminal_mark"] = mark
            total += value
        marked_values.append(total)
        complete_flags.append(complete)
    return claims, marked_values, complete_flags


def cupid_membership_sensitivity(panel):
    """Remove one future constituent before its documented 2026 admission."""
    data, cross, sectors, _, days = panel
    cutoff = date(2026, 9, 30)
    early_members = frozenset(data) - {"CUPID"}
    early_cross = study.w.compute_daily_cross_section(
        {s: data[s] for s in sorted(early_members)}
    )
    combined = (
        cross[0],
        *(
            {
                d: (before if d < cutoff else full)[d]
                for d in cross[0]
                if d in (before if d < cutoff else full)
            }
            for full, before in zip(cross[1:], early_cross[1:], strict=True)
        ),
    )
    previous = SimpleNamespace(members=early_members)
    membership = SimpleNamespace(
        snapshot_for=lambda day: previous if day < cutoff else None
    )
    return data, combined, sectors, membership, days


def membership_cross_section(panel):
    """Use each session's eligible names for breadth and relative-strength inputs."""
    data, cross, sectors, membership, days = panel
    dated = ({}, {}, {}, {})
    for day in cross[0]:
        eligible = {
            name: data[name] for name in sorted(study.cohort(data, membership, day))
        }
        values = study.w._aggregate_date_cross_section(day, eligible)
        for metric, value in zip(dated, values, strict=True):
            if value is not None:
                metric[day] = value
    return data, (cross[0], *dated), sectors, membership, days


def membership_notices(path):
    events = defaultdict(dict)
    with path.open(newline="") as stream:
        for row in csv.DictReader(stream):
            label, symbol = row["index"], row["symbol"]
            published = date.fromisoformat(row["published"])
            effective = date.fromisoformat(row["effective"])
            change = row["state_change"]
            if (
                label not in {"nifty200", "nifty500"}
                or not re.fullmatch(r"[A-Z0-9&-]+", symbol)
                or published >= effective
                or change not in {"add", "remove", "cancel_add", "cancel_remove"}
                or not re.fullmatch(
                    r"https://(?:www\.)?niftyindices\.com/Press_Release/[^/]+\.pdf",
                    row["source"],
                )
            ):
                raise ValueError(f"unrecognized membership notice: {row}")
            key = (symbol, effective, change.removeprefix("cancel_"))
            previous = events[label].get(key)
            if previous is None or previous[0] < published:
                events[label][key] = (published, change, row["source"])
            elif previous[0] == published and previous[1] != change:
                raise ValueError(f"ambiguous same-day membership revision: {row}")
    return events


def membership_intervals(events, anchor_day, anchored):  # noqa: C901 - chronological evidence bounds
    """Construct bounded per-name intervals from surviving effective changes."""
    changes = defaultdict(dict)
    for (symbol, effective, _), (published, change, _) in events.items():
        if change.startswith("cancel_"):
            continue
        if effective in changes[symbol]:
            raise ValueError(f"conflicting membership on {effective}: {symbol}")
        changes[symbol][effective] = published, change == "add"
    windows, discrepancies = [], []
    for symbol, effective_dates in sorted(changes.items()):
        timeline = sorted(effective_dates)
        for i, effective in enumerate(timeline):
            published, added = effective_dates[effective]
            previous = timeline[i - 1] if i else None
            following = timeline[i + 1] if i + 1 < len(timeline) else None
            start = published
            if previous:
                start = max(start, previous + timedelta(days=1))
            if start < effective:
                windows.append(
                    (symbol, start, effective, not added, "notice_pre_effective")
                )
            same_anchor_state = (symbol in anchored) == added
            end = effective + timedelta(days=120)
            basis = "bounded_after_effective"
            if (
                following
                and effective_dates[following][1] != added
                and (following - effective).days <= 220
            ):
                end = following
                basis = "between_opposite_notices"
            elif (not following or following > anchor_day) and (
                effective <= anchor_day <= end
            ):
                if same_anchor_state:
                    basis = "corroborated_at_snapshot"
                else:
                    discrepancies.append(
                        (symbol, str(effective), "post_notice_state_differs")
                    )
                    end = anchor_day
            if following:
                end = min(end, following)
                if effective_dates[following][1] == added:
                    end = min(
                        end,
                        max(
                            effective + timedelta(days=1), effective_dates[following][0]
                        ),
                    )
            if end > effective:
                windows.append((symbol, effective, end, added, basis))
    return windows, discrepancies


def membership_panel(panel, base_symbols, anchor_symbols, anchor_day, windows):
    data, cross, sectors, _, days = panel
    dates = cross[0]
    states = defaultdict(dict)
    for symbol, first, end, included, _ in windows:
        for day in dates:
            if first <= day < end:
                states[day][symbol] = included
    # A dated snapshot supersedes notice-based inference on its own market session.
    states[anchor_day] = {
        symbol: symbol in anchor_symbols for symbol in set(data) | set(anchor_symbols)
    }
    scheduled, counts = {}, []
    baseline = set(data) & set(base_symbols)
    for day in dates:
        evidence = states.get(day, {})
        include = {s for s, active in evidence.items() if active}
        exclude = set(evidence) - include
        eligible = frozenset((baseline | (include & data.keys())) - exclude)
        scheduled[day] = SimpleNamespace(members=eligible)
        if study.START <= day <= study.END:
            counts.append(
                {
                    "session": str(day),
                    "admitted_members": len(eligible),
                    "priced_members": sum(day in data[s].date_to_idx for s in eligible),
                    "added_to_baseline": len(eligible - baseline),
                    "removed_from_baseline": len(baseline - eligible),
                    "positive_evidence": len(include),
                    "negative_evidence": len(exclude),
                    "known_member_not_admitted": len(include - data.keys()),
                    "retained_default_without_evidence": len(eligible - include),
                    "official_snapshot": day == anchor_day,
                }
            )
    membership = SimpleNamespace(snapshot_for=scheduled.get)
    blocked = {day: data.keys() - scheduled[day].members for day in days}
    return (data, cross, sectors, membership, days), blocked, counts


def membership_security_panel(label, snapshots, prices, sessions, noticed, events):
    anchored, _ = snapshots[label]
    known = {
        symbol: row for table, _ in snapshots.values() for symbol, row in table.items()
    }
    symbols = anchored.copy()
    quote_status = {}
    for symbol in sorted({key[0] for key in events} - anchored.keys()):
        ids = noticed[symbol]
        if len(ids) != 1:
            quote_status[symbol] = (
                "multiple_archive_isins" if ids else "no_archive_eq_identity"
            )
            continue
        isin = next(iter(ids))
        if symbol in known and known[symbol][0] != isin:
            quote_status[symbol] = "cross_snapshot_identity_conflict"
            continue
        if isin in {v[0] for v in symbols.values()}:
            quote_status[symbol] = "archive_isin_already_bound"
            continue
        symbols[symbol] = (
            isin,
            known[symbol][1] if symbol in known else "Unclassified",
            "EQ",
        )
    panel, coverage = build_panel(symbols, prices, sessions)
    for row in coverage:
        quote_status[row["symbol"]] = row["status"]
    return symbols, panel, quote_status


def membership_aliases(events, anchored, noticed):
    """Resolve a notice ticker to an anchored instrument only on a unique EQ ISIN."""
    anchored_by_isin = {v[0]: symbol for symbol, v in anchored.items() if v[2] == "EQ"}
    aliases = {
        symbol: anchored_by_isin[next(iter(ids))]
        for symbol, ids in noticed.items()
        if symbol not in anchored
        and len(ids) == 1
        and next(iter(ids)) in anchored_by_isin
    }
    by_date = defaultdict(set)
    for (symbol, day, kind), (_, change, _) in events.items():
        if not change.startswith("cancel_"):
            by_date[aliases.get(symbol, symbol), day].add(kind)
    ambiguous = {symbol for (symbol, _), kinds in by_date.items() if len(kinds) > 1}
    aliases = {name: alias for name, alias in aliases.items() if alias not in ambiguous}
    normalized = {}
    for (symbol, day, kind), value in events.items():
        key = (aliases.get(symbol, symbol), day, kind)
        if key not in normalized or normalized[key][0] < value[0]:
            normalized[key] = value
    return normalized, aliases


def run_membership_sensitivity(root):  # noqa: C901 - one fixed matched matrix
    notice_path = study.HERE / "historical_membership_notices.csv"
    baseline_path = study.HERE / "resolved_events.json"
    baseline = json.loads(baseline_path.read_text())
    controls = {
        (r["universe"], r["model"], r["capital"], r["bps"]): r["after"]
        for r in baseline["results"]
    }
    events = membership_notices(notice_path)
    noticed = {symbol: set() for rows in events.values() for symbol, _, _ in rows}
    snapshots, prices, sessions = matrix_inputs(root, noticed_symbols=noticed)
    common_panel, _ = build_panel(snapshots["nifty500"][0], prices, sessions)
    report_cross = common_panel[1]
    original = json.loads((study.HERE / "action_matrix.json").read_text())
    results, summary, coverage_rows, windows_rows, symbol_rows = [], {}, [], [], []
    for label, (anchored, meta) in snapshots.items():
        captured = datetime.fromisoformat(meta["retrieved_at"]).date()
        anchor_day = max(day for day in sessions if day <= captured)
        resolved, aliases = membership_aliases(events[label], anchored, noticed)
        symbols, raw, statuses = membership_security_panel(
            label, snapshots, prices, sessions, noticed, resolved
        )
        windows, conflicts = membership_intervals(resolved, anchor_day, anchored)
        if label == "nifty500":
            # Fund's 31 March dated Nifty Microcap 250 list excludes overlapping Nifty 500 holdings.
            windows.insert(
                0,
                (
                    "CUPID",
                    date(2026, 3, 31),
                    date(2026, 9, 30),
                    False,
                    "march_snapshot_september_admission",
                ),
            )
        panel, blocked, coverage = membership_panel(
            raw, anchored, anchored, anchor_day, windows
        )
        actions, unresolved, revisions, audit = match_retained_actions(
            root, symbols, prices, sessions
        )
        if revisions != original["evidence"][label]["revisions"]:
            raise ValueError("retained annual action notice revisions changed")
        locks, bonus = verified_bonus_exceptions(
            panel, symbols, actions, unresolved, revisions, audit
        )
        featured, ranks, orders = matrix_decisions(
            panel, actions, dated_membership=True
        )
        named = sorted({key[0] for key in events[label]})
        actual = {name: aliases.get(name, name) for name in named}
        symbol_rows.extend(
            {
                "universe": label,
                "symbol": symbol,
                "in_october_snapshot": symbol in anchored,
                "archive_symbol_for_replay": actual[symbol],
                "status": statuses[actual[symbol]],
                "archive_eq_isins": "|".join(sorted(noticed[symbol])),
                "admitted_isin": symbols[actual[symbol]][0]
                if statuses[actual[symbol]] == "included"
                else "",
                "industry": symbols[actual[symbol]][1]
                if actual[symbol] in symbols
                else "",
            }
            for symbol in named
        )
        for symbol, first, end, included, basis in windows:
            windows_rows.append(
                {
                    "universe": label,
                    "symbol": symbol,
                    "start": str(first),
                    "end_exclusive": str(end),
                    "member": included,
                    "evidence": basis,
                }
            )
        coverage_rows.extend(dict(universe=label, **row) for row in coverage)
        summary[label] = {
            "snapshot": meta,
            "assigned_anchor_session": str(anchor_day),
            "sessions": len(coverage),
            "positive_or_negative_evidence_sessions": sum(
                bool(row["positive_evidence"] or row["negative_evidence"])
                for row in coverage
            ),
            "changed_eligible_sessions": sum(
                bool(row["added_to_baseline"] or row["removed_from_baseline"])
                for row in coverage
            ),
            "positive_evidence_member_sessions": sum(
                row["positive_evidence"] for row in coverage
            ),
            "admitted_default_without_evidence_member_sessions": sum(
                row["retained_default_without_evidence"] for row in coverage
            ),
            "positive_evidence_member_sessions_not_admitted": sum(
                row["known_member_not_admitted"] for row in coverage
            ),
            "notice_count": len({v[2] for v in events[label].values()}),
            "net_transitions": sum(
                not v[1].startswith("cancel_") for v in events[label].values()
            ),
            "canceled_transitions": sum(
                v[1].startswith("cancel_") for v in events[label].values()
            ),
            "named_securities": len(named),
            "named_security_price_status": dict(
                Counter(statuses[actual[s]] for s in named)
            ),
            "same_isin_notice_aliases": {
                s: a for s, a in aliases.items() if s in named
            },
            "additional_admitted_names": sorted(panel[0].keys() - anchored.keys()),
            "baseline_admitted_names": len(panel[0].keys() & anchored.keys()),
            "snapshot_conflicts": conflicts,
            "verified_bonus_evidence": bonus,
        }
        print(
            label,
            "membership evidence",
            len(named),
            "names",
            len(panel[0]),
            "priced series",
            flush=True,
        )
        for model in ACTION_MATRIX_MODELS:
            for capital in (1_000_000, 2_500_000):
                for bps in (25, 50, 100):
                    curve, fills = matrix_account(
                        panel,
                        featured,
                        ranks,
                        orders,
                        model,
                        bps,
                        capital,
                        actions,
                        locks,
                        entry_blocked=blocked,
                    )
                    result, _ = summarize(
                        panel, curve, fills, bps, report_cross, share_actions=actions
                    )
                    results.append(
                        {
                            "universe": label,
                            "model": model,
                            "capital": capital,
                            "bps": bps,
                            "frozen": controls[label, model, capital, bps],
                            "dated_sensitivity": result,
                            "ending_nav_inr": curve[-1],
                            "matched_delta": practical_gates.compare(
                                result, controls[label, model, capital, bps]
                            ),
                            "fills_from_non_snapshot_names": sum(
                                fill[2] not in anchored for fill in fills
                            ),
                            "non_snapshot_symbols_traded": sorted(
                                {fill[2] for fill in fills} - anchored.keys()
                            ),
                        }
                    )
            print(label, model, "complete", flush=True)
    for filename, rows in (
        ("membership_daily_coverage.csv", coverage_rows),
        ("membership_intervals.csv", windows_rows),
        ("membership_quote_coverage.csv", symbol_rows),
        ("membership_comparison.csv", list(membership_comparison_rows(results))),
    ):
        study.write_csv(study.HERE / filename, rows)
    (study.HERE / "membership_sensitivity.json").write_text(
        json.dumps(
            {
                "start": str(study.START),
                "end": str(study.END),
                "notices_sha256": hashlib.sha256(notice_path.read_bytes()).hexdigest(),
                "baseline_sha256": hashlib.sha256(
                    baseline_path.read_bytes()
                ).hexdigest(),
                "sources_sha256": {
                    path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in map(
                        Path,
                        (
                            __file__,
                            precommitted.__file__,
                            precommitted_controls.__file__,
                            rotation.__file__,
                            study.w.__file__,
                            shared.__file__,
                        ),
                    )
                },
                "coverage": summary,
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


def membership_comparison_rows(results):
    numerical = (
        "cagr",
        "win_rate_pct",
        "dd",
        "mean_exposure_pct",
        "median_exposure_pct",
        "mean_cash_pct",
        "new_entries",
        "closed_round_trips",
        "turnover_inr",
        "fees_inr",
    )
    for result in results:
        row = {
            key: result[key]
            for key in (
                "universe",
                "model",
                "capital",
                "bps",
                "ending_nav_inr",
                "fills_from_non_snapshot_names",
            )
        }
        for label in ("frozen", "dated_sensitivity"):
            account = result[label]
            row.update({f"{label}_{key}": account[key] for key in numerical})
            row.update(
                {
                    f"{label}_{regime}_mean_daily_bps": account["daily_regimes"][
                        regime
                    ]["mean_daily_bps"]
                    for regime in ("rally", "sideways", "bear")
                }
            )
            row[f"{label}_longest_underwater_sessions"] = account["return_quality"][
                "longest_underwater_sessions"
            ]
        assessment = result["matched_delta"]
        row.update(
            {f"delta_{key}_pp": val for key, val in assessment["deltas_pp"].items()}
        )
        row.update(
            {
                f"materiality_{key}": assessment.get("comparisons", {}).get(key, "")
                for key in practical_gates.METRICS
            }
        )
        yield row


def historical_identity_sessions(observations, sessions):
    """Resolve each ticker using the current or most recent unambiguous exchange print."""
    known, result = {}, {}
    for day in sessions:
        rows = observations.get(day, {})
        ambiguous = {symbol for symbol, quotes in rows.items() if len(quotes) != 1}
        quoted = {
            symbol: quotes[0]
            for symbol, quotes in rows.items()
            if symbol not in ambiguous
        }
        for symbol in ambiguous:
            known.pop(symbol, None)
        known.update({symbol: isin for symbol, (isin, _) in quoted.items()})
        result[day] = quoted, known.copy()
    return result


def historical_quote_panel(
    anchored, known, prices, identity, report_cross, notice_names
):
    """Preserve intermittent and discontinued identities with real prints only."""
    anchor_by_isin = {row[0]: ticker for ticker, row in anchored.items()}
    industry_by_isin = {row[0]: row[1] for row in known.values()}
    relevant = set(anchor_by_isin)
    relevant.update(
        isin
        for quoted, _ in identity.values()
        for ticker, (isin, _) in quoted.items()
        if ticker in notice_names
    )
    observations_by_isin = defaultdict(dict)
    for day, (quoted, _) in identity.items():
        for isin, _ in quoted.values():
            if isin in relevant:
                observations_by_isin[isin][day] = prices[isin][day]
    keys = {isin: anchor_by_isin.get(isin, isin) for isin in observations_by_isin}
    data = {
        keys[isin]: study.w.prepare_symbol_series(list(bars.values()))
        for isin, bars in observations_by_isin.items()
    }
    symbols = {
        symbol: (isin, industry_by_isin.get(isin, "Unclassified"), "EQ")
        for isin, symbol in keys.items()
    }
    days = [day for day in identity if study.START <= day <= study.END]
    return (
        (data, report_cross, {s: v[1] for s, v in symbols.items()}, None, days),
        symbols,
        keys,
    )


def sparse_membership_schedule(
    panel, keys, anchored, anchor_day, identity, windows, *, derived=None
):
    data, cross, sectors, _, days = panel
    states = defaultdict(dict)
    for ticker, start, end, member, _ in windows:
        for day in identity:
            if start <= day < end:
                states[day][ticker] = member
    anchors = {v[0] for v in anchored.values()}
    scheduled, blocked, coverage, ticker_coverage = {}, {}, [], defaultdict(Counter)
    for day, (quoted, known) in identity.items():
        daily_series = dict(quoted.values())
        snapshot = derived.snapshot_for(day) if derived is not None else None
        use_derived = snapshot is not None and day != anchor_day
        changes = states.get(day, {})
        if use_derived:
            positive = set(snapshot.members)
            base = set()
        elif day == anchor_day:
            positive = set(anchored)
            base = set(anchors)
        else:
            positive = {ticker for ticker, active in changes.items() if active}
            base = anchors - {
                known.get(ticker) for ticker, active in changes.items() if not active
            }
            # An observed different ISIN for a current-snapshot ticker is
            # never silently replaced by tomorrow's security.
            base -= {
                v[0]
                for ticker, v in anchored.items()
                if ticker in known and known[ticker] != v[0]
            }
        bound = {ticker: known[ticker] for ticker in positive if ticker in known}
        if day != anchor_day:
            base |= set(bound.values())
        eligible = frozenset(
            keys[isin] for isin in base if daily_series.get(isin) == "EQ"
        )
        scheduled[day] = SimpleNamespace(members=eligible)
        if study.START <= day <= study.END:
            blocked[day] = data.keys() - eligible
            for ticker in positive:
                count = ticker_coverage[ticker]
                isin = bound.get(ticker)
                count["positive_member_sessions"] += 1
                count["sessions_with_identity"] += isin is not None
                count["sessions_with_eq_quote"] += daily_series.get(isin) == "EQ"
                count["sessions_with_be_quote"] += daily_series.get(isin) == "BE"
            coverage.append(
                {
                    "session": str(day),
                    "derived_list_used": use_derived,
                    "official_list_anchor": day == anchor_day,
                    "positive_tickers": len(positive),
                    "positive_tickers_with_eq": sum(
                        daily_series.get(isin) == "EQ" for isin in bound.values()
                    ),
                    "eligible_with_eq": len(eligible),
                    "eq_ids_outside_anchor": len(
                        eligible - {keys[i] for i in anchors if i in keys}
                    ),
                }
            )
    return (
        (data, cross, sectors, SimpleNamespace(snapshot_for=scheduled.get), days),
        blocked,
        coverage,
        ticker_coverage,
    )


def historical_gap_marks(data, days, carry=False):
    # These are valuation-only overlays. Raw bars remain the sole fill source.
    marks = defaultdict(dict)
    for symbol, series in data.items():
        latest = 0.0
        for day in days:
            bar_index = series.date_to_idx.get(day)
            if bar_index is not None:
                latest = series.bars[bar_index].close
            elif latest:
                marks[day][symbol] = latest if carry else 0.0
    return marks


def historical_verified_actions(root, panel, symbols, sessions):
    action_prices = {
        symbols[s][0]: series.date_to_idx for s, series in panel[0].items()
    }
    actions, _, revisions, _ = match_retained_actions(
        root, symbols, action_prices, sessions
    )
    # The ordinary action matcher prioritizes a notice's ISIN when it exists
    # in the panel. In a historical panel that can be the older listing.
    # Validate the issuer-specific exceptions against their already pinned
    # trading identities, then apply each verified entitlement once.
    key_by_isin = {v[0]: k for k, v in symbols.items()}
    overrides = {
        name: key_by_isin[isin]
        for name, _, _, isin, *_ in BONUS_IDENTITY_EVIDENCE
        if isin in key_by_isin
    }
    override_symbols = {name: symbols[key] for name, key in overrides.items()}
    verified, unresolved, _, audit = match_retained_actions(
        root, override_symbols, action_prices, sessions
    )
    subset = ({name: panel[0][key] for name, key in overrides.items()}, *panel[1:])
    locks, accepted = verified_bonus_exceptions(
        subset, override_symbols, verified, unresolved, revisions, audit
    )
    for row in accepted:
        day = date.fromisoformat(row["ex_date"])
        name = row["symbol"]
        holding_key = overrides[name]
        old_name = key_by_isin.get(row["notice_isin"])
        if old_name and old_name != holding_key:
            actions[day].pop(old_name, None)
        actions[day][holding_key] = verified[day][name]
    return (
        actions,
        {day: {overrides[name] for name in names} for day, names in locks.items()},
        accepted,
    )




def official_nifty500_price(days, source):
    """Admit the official price index on exactly the observed replay grid."""
    quotes = {}
    for response in json.loads(source.read_bytes()):
        raw = response["raw_response"].encode()
        if (
            not response["url"].startswith("https://www.nseindia.com/api/historicalOr/indicesHistory?")
            or hashlib.sha256(raw).hexdigest() != response["sha256"]
        ):
            raise ValueError("official benchmark response provenance mismatch")
        for row in json.loads(raw)["data"]:
            if row["EOD_INDEX_NAME"].upper() not in {"NIFTY 500", "CNX 500"}:
                raise ValueError("official response contains a different benchmark")
            day = datetime.strptime(row["EOD_TIMESTAMP"], "%d-%b-%Y").date()
            close = float(row["EOD_CLOSE_INDEX_VAL"])
            if day in quotes or not isfinite(close) or close <= 0:
                raise ValueError("duplicate or invalid official index closing value")
            quotes[day] = close
    supplement = source.with_name("official_nifty500_special_session.json")
    payload = json.loads(supplement.read_text())
    raw = payload["raw_response"].encode()
    if (
        payload["url"] != "https://nsearchives.nseindia.com/content/indices/ind_close_all_02032024.csv"
        or hashlib.sha256(raw).hexdigest() != payload["sha256"]
    ):
        raise ValueError("special session record provenance mismatch")
    rows = [r for r in csv.DictReader(io.StringIO(raw.decode())) if r["Index Name"].upper() == "NIFTY 500"]
    if len(rows) != 1:
        raise ValueError("ambiguous special-session price")
    day = datetime.strptime(rows[0]["Index Date"], "%d-%m-%Y").date()
    close = float(rows[0]["Closing Index Value"])
    if day != date(2024, 3, 2) or day in quotes or not isfinite(close) or close <= 0:
        raise ValueError("invalid special-session close")
    quotes[day] = close
    missing, extra = set(days) - quotes.keys(), quotes.keys() - set(days)
    if missing or extra != {date(2020, 7, 13)}:
        raise ValueError(f"unexpected benchmark coverage: {sorted(missing)} missing, {sorted(extra)} extra")
    return quotes



def official_nifty500_total_return(days, source):
    """Admit the official gross return index with exact scored-session coverage."""
    quotes = {}
    for response in json.loads(source.read_bytes()):
        raw = response["raw_response"].encode()
        if (
            response["url"] != "https://www.niftyindices.com/BackPage/getTotalReturnIndexString"
            or hashlib.sha256(raw).hexdigest() != response["sha256"]
        ):
            raise ValueError("official total-return response provenance mismatch")
        start = datetime.strptime(response["start"], "%d-%b-%Y").date()
        end = datetime.strptime(response["end"], "%d-%b-%Y").date()
        rows = json.loads(raw)
        if response["row_count"] != len(rows):
            raise ValueError("total-return response count mismatch")
        for row in rows:
            if row["Index Name"].upper() != "NIFTY 500":
                raise ValueError("official total-return response contains a different index")
            day = datetime.strptime(row["Date"], "%d %b %Y").date()
            close = float(row["TotalReturnsIndex"])
            if not start <= day <= end or day in quotes or not isfinite(close) or close <= 0:
                raise ValueError("duplicate, out-of-window or invalid total-return index level")
            quotes[day] = close
    missing, extra = set(days) - quotes.keys(), quotes.keys() - set(days)
    if missing or extra != {date(2020, 7, 13)}:
        raise ValueError(f"unexpected total-return coverage: {sorted(missing)} missing, {sorted(extra)} extra")
    return [quotes[day] for day in days]

def rolling_benchmark_excess(days, nav, index):
    """Close-to-close return differences over roughly three calendar years."""
    extremes = []
    for stop, day in enumerate(days):
        if day.year - days[0].year < 3:
            continue
        try:
            anniversary = day.replace(year=day.year - 3)
        except ValueError:
            anniversary = day.replace(year=day.year - 3, day=28)
        start = bisect_right(days, anniversary) - 1
        if start >= 0:
            years = (day - days[start]).days / 365.2425
            extremes.append(100 * (
                (nav[stop] / nav[start]) ** (1 / years)
                - (index[stop] / index[start]) ** (1 / years)
            ))
    span = (days[-1] - days[0]).days + 1
    return {
        "benchmark": rotation.summary(index, span),
        "portfolio_aligned": rotation.summary(nav, span),
        "windows": len(extremes),
        "min_excess_cagr_pp": min(extremes),
        "median_excess_cagr_pp": statistics.median(extremes),
        "positive_excess_pct": 100 * sum(x > 0 for x in extremes) / len(extremes),
    }


def minimum_filing_rank_names(opportunities, *, three_year):
    """The 80% or 20% gate, rounded upward with the common 10-name floor."""
    fifths = 4 if three_year else 1
    return max(10, (fifths * opportunities + 4) // 5)


def quality_rank_arms(momentum, sectors, quality):
    """Rank on a common evidenced cohort after a predeclared coverage check."""
    eligible = {name: quality[name] for name in momentum if name in quality}
    if len(eligible) < minimum_filing_rank_names(len(momentum), three_year=True):
        return None
    roe = rotation.percentiles({name: row[0] for name, row in eligible.items()})
    stable = rotation.percentiles({name: row[1] for name, row in eligible.items()})
    strength = rotation.percentiles({name: row[2] for name, row in eligible.items() if row[2] is not None})
    rank = {name: (roe[name] + stable[name] + strength.get(name, 0.5)) / 3 for name in eligible}
    matched = {name: momentum[name] for name in eligible}
    industry = rotation.peer_relative_rank(matched, sectors)
    return {
        "matched_momentum": matched,
        "quality": rank,
        "combined": {name: (rank[name] + industry[name]) / 2 for name in eligible},
    }


def single_year_quality_rank(momentum, roe):
    """Keep the full baseline cohort and move only names with verified ROE."""
    evidenced = {name: roe[name] for name in momentum if name in roe}
    if len(evidenced) < minimum_filing_rank_names(len(momentum), three_year=False):
        return None
    baseline = rotation.percentiles(momentum)
    quality = rotation.percentiles(evidenced)
    return {name: score + 0.20 * (quality.get(name, 0.5) - 0.5)
            for name, score in baseline.items()}


def write_filing_rank_opportunities(featured, raw, orders, symbols, quotes, output):
    """Export pre-allocation filing keys and rank events, independent of returns."""
    rows = []
    for i in orders:
        day = featured[-1][i]
        by_isin = defaultdict(list)
        for ticker, (isin, series) in quotes[day][0].items():
            if series == "EQ":
                by_isin[isin].append(ticker)

        def capture(key, momentum, groups, rank_day, by_isin=by_isin):
            for name in momentum:
                isin = symbols[name][0]
                tickers = sorted(by_isin[isin])
                rows.append({
                    "date": str(rank_day), "rank": key, "isin": isin,
                    "ticker": tickers[0] if len(tickers) == 1 else "",
                    "classification": groups.get(name, "Unclassified"),
                })
            return momentum

        rotation.targets(featured, i, raw_series=raw, rank_overlay=capture)
    study.write_csv(output, rows)


def filing_source_periods(inventory, ticker):  # noqa: C901 - independent listing formats
    """Return optimistic fiscal-end and known-public-time pairs, without scores."""
    periods = {"dated_attachments": set(), "official_metadata": set()}
    digests = {}
    for endpoint in ("annual_pdf", "annual_xbrl", "legacy"):
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9.&_-]{0,31}", ticker):
            break
        path = inventory / endpoint / f"{ticker}.json"
        if not path.is_file():
            continue
        packet = json.loads(path.read_bytes())
        if packet["status"] != 200:
            continue
        text = packet["raw_response"]
        digest = hashlib.sha256(text.encode()).hexdigest()
        if digest != packet["sha256"]:
            raise ValueError("filing ceiling listing failed digest verification")
        digests[endpoint] = digest
        data = json.loads(text)
        if endpoint != "legacy":
            data = data["data"]
        for row in data:
            if endpoint == "legacy":
                if (row.get("symbol"), row.get("audited"), row.get("consolidated")) != (
                    ticker, "Audited", "Consolidated",
                ):
                    continue
                published = public_filing_time(row.get("exchdisstime"), row.get("broadCastDate"))
                if published is None:
                    continue
                start, end = (datetime.strptime(row[k], "%d-%b-%Y").date() for k in ("fromDate", "toDate"))
                if not 360 <= (end - start).days <= 370 or end > published.date():
                    continue
                dated_ends = (end,)
                urls = (row.get("xbrl"), row.get("resultDetailedDataLink"))
            else:
                if endpoint == "annual_xbrl" and row.get("submission_type") != "Consolidated":
                    continue
                published = public_filing_time(row.get("disseminationDateTime"), row.get("broadcast_dttm"))
                year = int(row["toYr"])
                if published is None or year > published.year:
                    continue
                # Assume the latest possible year-end for staleness and include
                # the preceding fiscal comparative optimistically. This is a ceiling only.
                dated_ends = (min(date(year, 12, 31), published.date()), date(year - 1, 12, 31))
                urls = (row.get("fileName"),)
            attach = any(
                urlsplit(str(url)).hostname in ALLOWED_XBRL_HOSTS
                and urlsplit(str(url)).scheme == "https"
                and urlsplit(str(url)).path.casefold().endswith((".xml", ".pdf", ".zip"))
                for url in urls if url
            )
            for end in dated_ends:
                periods["official_metadata"].add((end, published))
                if attach:
                    periods["dated_attachments"].add((end, published))
    return periods, digests


def filing_ceiling(source_csv, inventory, output):  # noqa: C901 - per-rank bounds and frequency census
    """Measure recoverability on exact rank denominators before retrieving files."""
    ranks = defaultdict(list)
    with source_csv.open(newline="") as stream:
        for row in csv.DictReader(stream):
            ranks[date.fromisoformat(row["date"]), row["rank"]].append(row)
    symbols = {row["ticker"] for event in ranks.values() for row in event if row["ticker"]}
    evidence = {ticker: filing_source_periods(inventory, ticker) for ticker in sorted(symbols)}
    by_year = defaultdict(Counter)
    priority = defaultdict(Counter)
    limiting_events = {}
    clock = timezone(timedelta(hours=5, minutes=30))
    for (day, key), candidates in sorted(ranks.items()):
        if day.year > 2022:
            continue
        annual = by_year[day.year]
        count = len(candidates)
        annual["rank_events"] += 1
        annual["opportunities"] += count
        single_min = minimum_filing_rank_names(count, three_year=False)
        triple_min = minimum_filing_rank_names(count, three_year=True)
        same = Counter()
        for candidate in candidates:
            ticker = candidate["ticker"]
            priority[day.year][ticker] += 1
            if not ticker:
                annual["unknown_quote_ticker"] += 1
                continue
            for source, dated in evidence[ticker][0].items():
                available = [
                    end for end, published in dated
                    if published <= datetime.combine(day, time(15, 30), tzinfo=clock)
                ]
                if not available or (day - max(available)).days > 550:
                    continue
                same[f"{source}_single"] += 1
                years = {end.year for end in available}
                year = max(years)
                classified = candidate["classification"].strip().casefold() not in {"", "unknown", "unclassified"}
                if classified and {year, year - 1, year - 2} <= years:
                    same[f"{source}_triple"] += 1
        annual.update(same)
        for source in ("dated_attachments", "official_metadata"):
            for arm, minimum in (("single", single_min), ("triple", triple_min)):
                label = f"{source}_{arm}"
                available = same[label]
                annual[f"{label}_passing_ranks"] += available >= minimum
                annual[f"{label}_min_extra_observations"] += max(0, minimum - available)
                if available < minimum:
                    limiting_events.setdefault(f"{day.year}_{label}", {
                        "date": str(day), "rank": key, "observed_candidates": count,
                        "optimistic_available": available, "required": minimum,
                    })
    output.write_text(json.dumps({
        "input_sha256": hashlib.sha256(source_csv.read_bytes()).hexdigest(),
        "listing_set_sha256": hashlib.sha256(json.dumps(
            {k: v[1] for k, v in evidence.items()}, sort_keys=True
        ).encode()).hexdigest(),
        "annual": {year: dict(row) for year, row in sorted(by_year.items())},
        "first_limiting_events": limiting_events,
        "rank_frequency": {year: sorted(counts.items(), key=lambda row: (-row[1], row[0]))
                           for year, counts in sorted(priority.items())},
    }, indent=2) + "\n")


def filing_gate_recheck(source_csv, inventory, ledger, market, output):  # noqa: C901 - audit on retained rank candidates
    by_isin = defaultdict(set)
    structured = inventory / "verified-filings"
    for manifest in sorted(structured.glob("*/fetch-manifest.json")):
        for fact in retained_annual_quality(structured, manifest.parent.name):
            by_isin[fact.isin].add(fact)
    supplemental = retained_pdf_quality(ledger, inventory, market)
    for facts in supplemental.values():
        for fact in facts:
            by_isin[fact.isin].add(fact)
    filings = {isin: tuple(facts) for isin, facts in by_isin.items()}
    ranks = defaultdict(list)
    with source_csv.open(newline="") as stream:
        for row in csv.DictReader(stream):
            ranks[date.fromisoformat(row["date"]), row["rank"]].append(row)
    years = defaultdict(Counter)
    clock = timezone(timedelta(hours=5, minutes=30))
    for (day, _), candidates in sorted(ranks.items()):
        cutoff = datetime.combine(day, time(15, 30), tzinfo=clock)
        counts = years[day.year]
        counts["ranks"] += 1
        counts["opportunities"] += len(candidates)
        single, triple = 0, 0
        for row in candidates:
            isin = row["isin"]
            facts = filings.get(isin)
            if not facts:
                continue
            single += point_in_time_roe(facts, isin, cutoff) is not None
            group = row["classification"].strip().casefold()
            if group in {"", "unknown", "unclassified"}:
                continue
            _, quality = explain_point_in_time_quality(
                facts, isin, cutoff, financial=any(s in group for s in ("financial", "bank", "insurance")),
            )
            triple += quality is not None
        counts["single_available"] += single
        counts["triple_available"] += triple
        counts["single_passing"] += single >= minimum_filing_rank_names(len(candidates), three_year=False)
        counts["triple_passing"] += triple >= minimum_filing_rank_names(len(candidates), three_year=True)
    single_years = [year for year, row in sorted(years.items()) if row["ranks"] <= 2 * row["single_passing"]]
    output.write_text(json.dumps({
        "rank_csv_sha256": hashlib.sha256(source_csv.read_bytes()).hexdigest(),
        "ledger_sha256": hashlib.sha256(ledger.read_bytes()).hexdigest(),
        "reviewed_pdf_claims": sum(map(len, supplemental.values())),
        "distinct_annual_sets_across_isins": sum(map(len, filings.values())),
        "by_year": {year: dict(counts) for year, counts in sorted(years.items())},
        "single_year_gate": len(single_years) >= 4 and min(single_years) < 2020,
        "single_qualifying_years": single_years,
        "three_year_gate": bool(years) and all(row["ranks"] == row["triple_passing"] for row in years.values()),
    }, indent=2) + "\n")


def study_quality_orders(featured, raw, orders, identities, filings):  # noqa: C901, PLR0912, PLR0915 - matched ranks and evidence census
    """Audit rank opportunities separately from trades and exclude missing data."""
    cohort = defaultdict(set)
    for issuer in filings.values():
        for fact in issuer:
            cohort[fact.isin].add(fact)
    by_isin = {isin: tuple(facts) for isin, facts in cohort.items()}
    # Filing records are joined to the replay's exact ISIN before calculating
    # each prior-close score. Current company ratios are not admissible.
    clock = timezone(timedelta(hours=5, minutes=30))
    availability = defaultdict(Counter)
    sources_needed = defaultdict(Counter)
    triple_isins = {isin for isin, facts in by_isin.items() if len({row.period_end for row in facts}) >= 3}
    triple_traces = defaultdict(Counter)
    single_year_orders = {}
    target_arms = ("matched_momentum", "quality", "combined")
    candidate_orders = {arm: {} for arm in target_arms}

    for i in orders:
        day = featured[-1][i]
        cutoff = datetime.combine(day, time(15, 30), tzinfo=clock)
        quality = {}
        roe = {}
        reasons = {}
        for name in featured[0]:
            group = featured[2].get(name, "").strip().casefold()
            if name not in identities:
                reasons[name] = "IDENTITY_NOT_VERIFIED"
                continue
            isin = identities[name][0]
            if not (available_facts := by_isin.get(isin)):
                reasons[name] = "NO_FACTS_FOR_HISTORICAL_ISIN"
                continue
            single = point_in_time_roe(available_facts, isin, cutoff)
            if single is not None:
                roe[name] = single
            if group in {"unknown", "unclassified", ""}:
                reasons[name] = "CLASSIFICATION_UNKNOWN"
                continue
            reason, facts = explain_point_in_time_quality(
                available_facts, isin, cutoff,
                financial=("financial" in group or "bank" in group or "insurance" in group))
            reasons[name] = reason
            if facts is not None:
                quality[name] = facts
        date_scores = {}
        overlay_scores = {}

        def audit(key, momentum, sectors, rank_day, quality=quality, date_scores=date_scores,
                  reasons=reasons, roe=roe, overlay_scores=overlay_scores):
            if not momentum:
                date_scores[key], overlay_scores[key] = None, None
                return momentum
            row = availability[rank_day.year]
            row["rank_dates"] += 1
            row["momentum_opportunities"] += len(momentum)
            age_group = "2015–2019" if rank_day.year < 2020 else "2020–2026"
            for name in momentum:
                reason = reasons[name]
                row[f"triple_{reason}"] += 1
                if reason != "AVAILABLE":
                    sources_needed[age_group][name] += 1
                if name in identities and identities[name][0] in triple_isins:
                    triple_traces[name][reason] += 1
            row["quality_opportunities"] += len(quality.keys() & momentum.keys())
            row["single_year_opportunities"] += len(roe.keys() & momentum.keys())
            overlay_scores[key] = single_year_quality_rank(momentum, roe)
            if overlay_scores[key] is not None:
                row["single_year_covered_rank_dates"] += 1
            arms = quality_rank_arms(momentum, sectors, quality)
            if momentum and arms is None:
                row["blocked_rank_dates"] += 1
            date_scores[key] = arms
            return momentum

        rotation.targets(featured, i, raw_series=raw, rank_overlay=audit)
        single_year_orders[i] = dict(orders[i])
        for key, scores in overlay_scores.items():
            if scores is None:
                continue
            scale = 0.5 if key == "breadth" and featured[1][4][day] < 50 else 1.0
            names = rotation.choose(sorted(scores, key=lambda name: (-scores[name], name)), featured[2])
            single_year_orders[i][key] = dict.fromkeys(names, scale / 10)
            if single_year_orders[i][key] != orders[i][key]:
                availability[day.year]["single_year_changed_ranks"] += 1
        for arm in target_arms:
            book = {}
            for key, scored in date_scores.items():
                weights = orders[i][key]
                scale = 0.5 if key == "breadth" and featured[1][4][day] < 50 else 1.0
                if scored is None:
                    book[key] = {} if weights else weights
                    continue
                scores = scored[arm]
                selected = rotation.choose(sorted(scores, key=lambda name: (-scores[name], name)), featured[2])
                book[key] = dict.fromkeys(selected, scale / 10)
            candidate_orders[arm][i] = book

    blocked = sum(year["blocked_rank_dates"] for year in availability.values())
    overlay_years = [year for year, row in sorted(availability.items())
                     if 2 * row["single_year_covered_rank_dates"] >= row["rank_dates"] > 0]
    overlay_available = len(overlay_years) >= 4 and min(overlay_years) < 2020
    report = {
        "threshold": "At least 80% and 10 verified eligible names in every nonempty Fast/Breadth rank",
        "status": "INSUFFICIENT_POINT_IN_TIME_COVERAGE" if blocked else "AVAILABLE",
        "annual": {year: dict(summary) for year, summary in sorted(availability.items())},
        "admitted_facts": sum(map(len, filings.values())),
        "issuers_with_facts": sum(bool(facts) for facts in filings.values()),
        "distinct_fiscal_periods_by_isin": dict(Counter(
            len({row.period_end for row in facts}) for facts in by_isin.values()
        )),
        "three_period_isins": sorted(triple_isins),
        "three_period_replay_names": {
            name: {"isin": value[0], "stage_counts": dict(triple_traces[name])}
            for name, value in identities.items() if value[0] in triple_isins
        },
        "filing_recovery_priority": {label: counts.most_common(25) for label, counts in sources_needed.items()},
        "single_year_overlay": {
            "formula": "Baseline momentum midrank plus 0.20 times centered verified ROE midrank; missing facts leave baseline unchanged",
            "minimum_rank_coverage": "At least 10 names and 20% per rank; other ranks use baseline",
            "study_gate": "Coverage on at least half of nonempty ranks in four calendar years, including at least one before 2020",
            "qualifying_years": overlay_years,
            "status": "AVAILABLE" if overlay_available else "INSUFFICIENT_HISTORICAL_COVERAGE",
        },
    }
    ready = {} if blocked else candidate_orders
    if overlay_available:
        ready["single_year_roe_overlay"] = single_year_orders
    return report, ready


def industry_accounts(panel, featured, ranks, orders, actions, locks, blocked,  # noqa: C901 - matched account and evidence output
                      marks, announced, report_cross, reference, quality_orders,
                      *, monthly_only=False, quality_only=False):
    if quality_only and not quality_orders:
        return []
    peer_orders = {
        i: rotation.targets(featured, i, raw_series=panel[0], peer_relative=True)
        for i in orders
    } if not quality_only else {}
    days = panel[-1]
    source = study.HERE / "official_nifty500_price.json"
    quotes = official_nifty500_price(days, source)
    index = [quotes[day] for day in days]
    tri_source = study.HERE / "official_nifty500_tri.json"
    total_return_index = official_nifty500_total_return(days, tri_source)
    tri_sha256 = hashlib.sha256(tri_source.read_bytes()).hexdigest()
    benchmark_sha256 = hashlib.sha256(source.read_bytes()).hexdigest()
    special_sha256 = hashlib.sha256(
        source.with_name("official_nifty500_special_session.json").read_bytes()
    ).hexdigest()
    rows = []
    for model in ACTION_MATRIX_MODELS:
        key = "fast" if model == "fast" else "breadth"
        arms = {"momentum": orders, **quality_orders}
        if not quality_only:
            arms["industry_relative"] = peer_orders
        if model in PROFILES:
            arms = {"control": orders}
        elif monthly_only and model != "breadth_buffer":
            arms = {"momentum": orders}
        costs = (25, 50) if quality_only else (25,) if monthly_only else (25, 50, 100)
        for bps in costs:
            for arm, decision_orders in arms.items():
                curve, fills = matrix_account(
                    panel, featured, ranks, decision_orders, model, bps, 1_000_000,
                    actions, locks, entry_blocked=blocked, gap_marks=marks,
                    announced_exits=announced,
                )
                metrics, _ = summarize(
                    panel, curve, fills, bps, report_cross,
                    share_actions=actions, gap_marks=marks,
                )
                reference_row = reference["nifty500", model, 1_000_000, bps]
                if arm in {"control", "momentum"}:
                    for metric in ("cagr", "dd", "win_rate_pct", "new_entries"):
                        if not isclose(metrics[metric], reference_row[metric], abs_tol=1e-8):
                            raise ValueError(f"industry study baseline differs for {model} {metric}")
                comparisons = {
                    against: practical_gates.compare(
                        metrics, reference["nifty500", against, 1_000_000, bps],
                    )
                    for against in dict.fromkeys((*PROFILES, model))
                }
                rows.append(dict(
                    profile=model, arm=arm, bps=bps, changed_signal_dates=(
                        0 if model in PROFILES
                        else sum(orders[i][key] != decision_orders[i][key] for i in orders)
                    ),
                    signal_dates=len(orders), benchmark_matched_sessions=len(days), comparison=comparisons,
                    price_benchmark_sha256=benchmark_sha256,
                    price_special_session_sha256=special_sha256,
                    total_return_benchmark_sha256=tri_sha256,
                    official_price_benchmark=rolling_benchmark_excess(days, curve[1:], index),
                    official_total_return_benchmark=rolling_benchmark_excess(days, curve[1:], total_return_index),
                    **metrics,
                ))
                if monthly_only:
                    start_nav, last_nav = curve[0], curve[0]
                    monthly = {}
                    for day, nav in zip(days, curve[1:], strict=True):
                        month = day.strftime("%Y-%m")
                        if month not in monthly:
                            start_nav = last_nav
                        monthly[month] = {
                            "end_session": str(day), "start_nav_inr": start_nav,
                            "end_nav_inr": nav, "net_return_pct": 100 * (nav / start_nav - 1),
                            "direction": "flat" if isclose(nav, start_nav, rel_tol=0, abs_tol=1e-7)
                            else "profitable" if nav > start_nav else "losing",
                        }
                        last_nav = nav
                    rows[-1]["monthly_nav"] = monthly
        print("nifty500 industry experiment", model, "complete", flush=True)
    return rows


def run_historical_quote_recovery(  # noqa: C901 - offline matched sensitivity matrix
    root, *, announced=False, annual_audit=False, capacity_study=False, factor_study=False,
    fundamentals_root=None, quality_coverage_only=False, monthly_only=False, quality_pdf_ledger=None,
    filing_rank_export=None, quality_only=False,
):
    if (quality_coverage_only or monthly_only or quality_pdf_ledger is not None or quality_only) and not factor_study:
        raise ValueError("coverage and NAV exports require the factor study")
    if quality_only and (monthly_only or quality_coverage_only or filing_rank_export is not None):
        raise ValueError("choose one factor report mode")
    if monthly_only and (quality_coverage_only or quality_pdf_ledger is not None):
        raise ValueError("choose either the monthly NAV or filing report")
    if filing_rank_export is not None and not factor_study:
        raise ValueError("filing rank export requires the factor study")
    if (annual_audit or capacity_study or factor_study) and not announced:
        raise ValueError("this comparison requires the official announced-exit replay")
    if sum((annual_audit, capacity_study, factor_study)) > 1:
        raise ValueError("choose one research report")
    notice_path = study.HERE / "historical_membership_notices.csv"
    events = membership_notices(notice_path)
    derived = load_membership_evidence(root, start=study.START, end=study.END)
    if not derived.snapshots or any(
        s.evidence_quality != "THIRD_PARTY_DERIVED" for s in derived.snapshots
    ):
        raise ValueError(
            "retained derived snapshots unavailable or have mixed provenance"
        )
    names = {name for rows in events.values() for name, _, _ in rows}
    names.update(name for snapshot in derived.snapshots for name in snapshot.members)
    noticed, observations = {name: set() for name in names}, defaultdict(dict)
    snapshots, prices, sessions = matrix_inputs(
        root, noticed_symbols=noticed, observations=observations
    )
    identity = historical_identity_sessions(observations, sessions)
    print("digest-verified market sessions", len(sessions), flush=True)
    lifetime = defaultdict(dict)
    for day, (quoted, _) in identity.items():
        for ticker, (isin, series) in quoted.items():
            stamp = lifetime[ticker].setdefault(series, [day, day, set()])
            stamp[1] = day
            stamp[2].add(isin)
    legacy, _ = build_panel(snapshots["nifty500"][0], prices, sessions)
    report_cross = legacy[1]
    del legacy
    known = {
        symbol: row
        for cohort, _ in snapshots.values()
        for symbol, row in cohort.items()
    }
    prefix = (
        "historical_quote_announced_exit" if announced else "historical_quote_recovery"
    )
    prior_path = study.HERE / (
        "historical_quote_recovery.json" if announced else "membership_sensitivity.json"
    )
    prior = json.loads(prior_path.read_text())
    controls = {
        (row["universe"], row["model"], row["capital"], row["bps"]): row[
            "zero" if announced else "dated_sensitivity"
        ]
        for row in prior["results"]
        if not announced or row["mode"] == "official_overlay"
    }
    prior_quote_file = study.HERE / "membership_quote_coverage.csv"
    with prior_quote_file.open(newline="") as stream:
        prior_tickers = list(csv.DictReader(stream))
    rows, session_rows, diagnostics, bonus_evidence = [], [], [], {}
    audit_output = []
    if annual_audit or capacity_study or factor_study:
        audit_reference = {
            (r["universe"], r["model"], r["capital"], r["bps"]): r["zero"]
            for r in json.loads((study.HERE / f"{prefix}.json").read_text())["results"]
        }
    for label, (anchored, meta) in snapshots.items():
        if (capacity_study or factor_study) and label != "nifty500":
            continue
        anchor_day = max(
            day
            for day in sessions
            if day <= datetime.fromisoformat(meta["retrieved_at"]).date()
        )
        notice_names = {name for name, _, _ in events[label]}
        if label == "nifty200":
            notice_names.update(
                name for snapshot in derived.snapshots for name in snapshot.members
            )
        raw, symbols, keys = historical_quote_panel(
            anchored, known, prices, identity, report_cross, notice_names
        )
        notice_alias = (
            {"HOTELLEELA": "HOTELEELA"} if announced and label == "nifty500" else {}
        )
        active_events = {
            (notice_alias.get(name, name), day, kind): evidence
            for (name, day, kind), evidence in events[label].items()
        }
        windows, _ = membership_intervals(active_events, anchor_day, anchored)
        if label == "nifty500":
            windows.insert(
                0,
                (
                    "CUPID",
                    date(2026, 3, 31),
                    date(2026, 9, 30),
                    False,
                    "dated_fund_disclosure",
                ),
            )
        actions, locks, bonus_evidence[label] = historical_verified_actions(
            root, raw, symbols, sessions
        )
        zero = historical_gap_marks(raw[0], raw[-1])
        carry = {} if announced else historical_gap_marks(raw[0], raw[-1], carry=True)
        modes = (
            ("official_overlay", "derived_nifty200")
            if label == "nifty200" and not announced
            else ("official_overlay",)
        )
        hexaware_exit = {}
        if announced:
            hexaware = keys["INE093A01033"]
            first_open = date(2020, 10, 23)
            series = raw[0][hexaware]
            if series.bars[series.date_to_idx[first_open]].open != 470.7:
                raise ValueError(
                    "Hexaware's verified exit open differs from retained evidence"
                )
            hexaware_exit = {
                day: {hexaware}
                for day in raw[-1]
                if first_open <= day <= date(2020, 10, 30)
            }
        for mode in modes:
            panel, blocked, coverage, tickers = sparse_membership_schedule(
                raw,
                keys,
                anchored,
                anchor_day,
                identity,
                windows,
                derived=derived if mode == "derived_nifty200" else None,
            )
            session_rows.extend(
                dict(universe=label, mode=mode, **row) for row in coverage
            )
            diagnostics.extend(
                {
                    "universe": label,
                    "mode": mode,
                    "symbol": row["symbol"],
                    "trading_ticker": ticker,
                    "previous_status": row["status"],
                    "positive_member_sessions": tickers[ticker][
                        "positive_member_sessions"
                    ],
                    "sessions_with_identity": tickers[ticker]["sessions_with_identity"],
                    "sessions_with_eq_quote": tickers[ticker]["sessions_with_eq_quote"],
                    "sessions_with_be_quote": tickers[ticker]["sessions_with_be_quote"],
                    "distinct_archive_isins": "|".join(
                        sorted(
                            {
                                isin
                                for stamp in lifetime[ticker].values()
                                for isin in stamp[2]
                            }
                        )
                    ),
                    "first_eq_print": str(lifetime[ticker].get("EQ", [""])[0]),
                    "last_eq_print": str(lifetime[ticker].get("EQ", ["", ""])[1]),
                    "first_be_print": str(lifetime[ticker].get("BE", [""])[0]),
                    "last_be_print": str(lifetime[ticker].get("BE", ["", ""])[1]),
                }
                for row in prior_tickers
                if row["universe"] == label
                for ticker in (notice_alias.get(row["symbol"], row["symbol"]),)
            )
            featured, ranks, orders = matrix_decisions(
                panel, actions, dated_membership=True
            )
            print(label, mode, "prepared", flush=True)
            if factor_study:
                if filing_rank_export is not None:
                    write_filing_rank_opportunities(
                        featured, panel[0], orders, symbols, identity, filing_rank_export,
                    )
                    return
                if monthly_only:
                    rows.extend(industry_accounts(
                        panel, featured, ranks, orders, actions, locks, blocked,
                        zero, hexaware_exit, report_cross, audit_reference, {}, monthly_only=True,
                    ))
                    break
                source_root = fundamentals_root or root / "fundamentals"
                filings = {
                    manifest.parent.name: retained_annual_quality(source_root, manifest.parent.name)
                    for manifest in sorted(source_root.glob("*/fetch-manifest.json"))
                    if manifest.parent.name in notice_names or manifest.parent.name in anchored
                }
                retained_count = len(filings)
                if quality_pdf_ledger is not None:
                    supplements = retained_pdf_quality(quality_pdf_ledger, source_root.parent, root)
                    for issuer, facts in supplements.items():
                        filings[issuer] = filings.get(issuer, ()) + facts
                quality_coverage, quality_orders = study_quality_orders(
                    featured, panel[0], orders, symbols, filings,
                )
                if not quality_coverage_only:
                    rows.extend(industry_accounts(
                        panel, featured, ranks, orders, actions, locks, blocked,
                        zero, hexaware_exit, report_cross, audit_reference, quality_orders,
                        quality_only=quality_only,
                    ))
                del panel, blocked, featured, ranks, orders
                continue
            if capacity_study:
                rows.extend(
                    capacity_accounts(
                        label,
                        panel,
                        featured,
                        ranks,
                        orders,
                        actions,
                        locks,
                        blocked,
                        zero,
                        hexaware_exit,
                        report_cross,
                        audit_reference,
                    )
                )
                del panel, blocked, featured, ranks, orders
                continue
            for model in ACTION_MATRIX_MODELS:
                for capital in (1_000_000, 2_500_000):
                    for bps in (25, 50, 100):
                        record = {}
                        for mark_policy, gap_marks in (
                            ("zero", zero),
                            ("carry", carry),
                        ):
                            if mark_policy == "carry" and (
                                announced or capital != 1_000_000 or bps != 25
                            ):
                                continue
                            curve, fills = matrix_account(
                                panel,
                                featured,
                                ranks,
                                orders,
                                model,
                                bps,
                                capital,
                                actions,
                                locks,
                                entry_blocked=blocked,
                                gap_marks=gap_marks,
                                announced_exits=hexaware_exit,
                            )
                            fill_audit = [] if annual_audit else None
                            metrics, _ = summarize(
                                panel,
                                curve,
                                fills,
                                bps,
                                report_cross,
                                share_actions=actions,
                                gap_marks=gap_marks,
                                audit_rows=fill_audit,
                            )
                            if annual_audit:
                                audit_output.extend(
                                    audited_account_rows(
                                        label,
                                        model,
                                        capital,
                                        bps,
                                        metrics,
                                        curve[-1],
                                        fills,
                                        fill_audit,
                                        audit_reference,
                                    )
                                )
                            record[mark_policy] = dict(
                                ending_nav_inr=curve[-1],
                                announced_exit_fills=[
                                    [str(fill[0]), *fill[1:]]
                                    for fill in fills
                                    if fill[3] == "SELL"
                                    and fill[2] in hexaware_exit.get(fill[0], ())
                                ],
                                historical_isin_entries=sorted(
                                    {
                                        fill[2]
                                        for fill in fills
                                        if fill[3] == "BUY" and fill[2] not in anchored
                                    }
                                ),
                                **metrics,
                            )
                        rows.append(
                            dict(
                                universe=label,
                                mode=mode,
                                model=model,
                                capital=capital,
                                bps=bps,
                                previous=controls[label, model, capital, bps],
                                **record,
                            )
                        )
                print(label, mode, model, "complete", flush=True)
            del panel, blocked, featured, ranks, orders
        del raw, zero, carry
    if factor_study:
        if monthly_only:
            study.write_csv(study.HERE / "nifty500_corrected_monthly_nav.csv", [
                dict(profile=row["profile"], arm=row["arm"], capital_inr=1_000_000,
                     bps=25, month=month, partial=month == "2026-12", **record)
                for row in rows for month, record in row["monthly_nav"].items()
            ])
            return
        if quality_only:
            name = "nifty500_single_year_roe_results"
        elif quality_coverage_only:
            name = "nifty500_quality_triple_trace" if quality_pdf_ledger is None else "nifty500_quality_pdf_replay"
        else:
            name = "nifty500_industry_factor"
        output = study.HERE / f"{name}.json"
        output.write_text(json.dumps({
            "scope": "NIFTY_500",
            "window": [str(study.START), str(study.END)],
            "baseline_sha256": hashlib.sha256((study.HERE / f"{prefix}.json").read_bytes()).hexdigest(),
            "ranking": "50/50 absolute and same-industry momentum midrank, at least three peers",
            "limitations": "October 2026 classifications; recently recovered names with unknown classification use baseline handling; incomplete historical membership",
            "quality_coverage": quality_coverage,
            "coverage_only": quality_coverage_only,
            "issuer_manifests_examined": retained_count,
            "issuer_manifest_set_sha256": hashlib.sha256(
                "".join(hashlib.sha256(
                    (source_root / symbol / "fetch-manifest.json").read_bytes()
                ).hexdigest() for symbol in sorted(filings)
                if (source_root / symbol / "fetch-manifest.json").is_file()).encode()
            ).hexdigest(),
            "pdf_ledger_sha256": (
                hashlib.sha256(quality_pdf_ledger.read_bytes()).hexdigest()
                if quality_pdf_ledger is not None else None
            ),
            "results": rows,
        }, indent=2) + "\n")
        return
    if capacity_study:
        write_capacity_results(rows, study.HERE / f"{prefix}.json")
        return
    if annual_audit:
        study.write_csv(study.HERE / "current_backtest_summary.csv", audit_output)
        return
    study.write_csv(study.HERE / f"{prefix}_coverage.csv", diagnostics)
    study.write_csv(study.HERE / f"{prefix}_sessions.csv", session_rows)
    (study.HERE / f"{prefix}.json").write_text(
        json.dumps(
            {
                "notice_sha256": hashlib.sha256(notice_path.read_bytes()).hexdigest(),
                "source_sha256": {
                    path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in map(
                        Path,
                        (
                            __file__,
                            precommitted.__file__,
                            precommitted_controls.__file__,
                            utilization.__file__,
                            shared.__file__,
                        ),
                    )
                },
                "verified_bonus_evidence": bonus_evidence,
                "previous_sha256": hashlib.sha256(prior_path.read_bytes()).hexdigest(),
                "announced_hexaware_exit": {
                    "source": "https://nsearchives.nseindia.com/corporate/HEXAWARE_21102020193702_Newspaperclipping.pdf",
                    "first_modeled_open": "2020-10-23",
                    "last_eligible_open": "2020-10-30",
                    "isin": "INE093A01033",
                }
                if announced
                else None,
                "derived_source": [
                    {
                        "start": str(s.effective_from),
                        "end": str(s.effective_to),
                        "sha256": s.identity_sha256,
                        "source": s.source,
                    }
                    for s in derived.snapshots
                ],
                "results": rows,
            },
            indent=2,
        )
        + "\n"
    )


CAPACITY_CAPITALS = (1_000_000, 2_500_000, 10_000_000, 50_000_000, 100_000_000)
CAPACITY_ARMS = (("scaling", None), ("adv_1pct", 0.01), ("adv_0_5pct", 0.005))
CAPACITY_SURCHARGE_ROUND_TRIP_BPS = 20


def capacity_accounts(
    label,
    panel,
    featured,
    ranks,
    orders,
    actions,
    locks,
    blocked,
    marks,
    announced_exits,
    report_cross,
    audit_reference,
):
    reference = precommitted.prior_traded_value(panel[0], panel[1][0])
    for model in ACTION_MATRIX_MODELS:
        for capital in CAPACITY_CAPITALS:
            for bps in (25, 50):
                for arm, fraction in CAPACITY_ARMS:
                    liquidity = (
                        None
                        if fraction is None
                        else precommitted.LiquidityBudget(reference, fraction)
                    )
                    charged_bps = (
                        bps
                        if liquidity is None
                        else bps + CAPACITY_SURCHARGE_ROUND_TRIP_BPS
                    )
                    curve, fills = matrix_account(
                        panel,
                        featured,
                        ranks,
                        orders,
                        model,
                        charged_bps,
                        capital,
                        actions,
                        locks,
                        entry_blocked=blocked,
                        gap_marks=marks,
                        announced_exits=announced_exits,
                        liquidity=liquidity,
                    )
                    stats, _ = summarize(
                        panel,
                        curve,
                        fills,
                        charged_bps,
                        report_cross,
                        share_actions=actions,
                        gap_marks=marks,
                    )
                    if arm == "scaling" and capital in CAPACITY_CAPITALS[:2]:
                        prior = audit_reference[label, model, capital, bps]
                        if not isclose(
                            curve[-1], prior["ending_nav_inr"], abs_tol=0.01
                        ) or any(
                            not isclose(stats[k], prior[k], rel_tol=1e-10, abs_tol=1e-8)
                            for k in (
                                *practical_gates.METRICS,
                                "new_entries",
                                "closed_round_trips",
                            )
                        ):
                            raise ValueError(
                                f"capacity baseline mismatch: {label} {model} {capital} {bps}"
                            )
                    yield {
                        "universe": label,
                        "profile": model,
                        "capital_inr": capital,
                        "base_round_trip_bps": bps,
                        "charged_round_trip_bps": charged_bps,
                        "arm": arm,
                        "limit_fraction": fraction,
                        "ending_nav_inr": curve[-1],
                        **stats,
                        **capacity_fill_audit(
                            fills, reference, liquidity, stats["turnover_inr"]
                        ),
                    }
        print(label, model, "capacity complete", flush=True)


def capacity_fill_audit(fills, reference, liquidity, turnover):
    gross = defaultdict(float)
    for day, _, symbol, _, quantity, price, _, _ in fills:
        gross[day, symbol] += quantity * price
    if not isclose(sum(gross.values()), turnover, abs_tol=0.01):
        raise ValueError("participation ledger did not reconcile to turnover")
    shares = []
    no_reference = 0
    for (day, symbol), notional in gross.items():
        prior_value = reference(symbol, day)
        if prior_value:
            shares.append(notional / prior_value)
        else:
            no_reference += 1
        if liquidity is not None and (
            notional > liquidity.participation * prior_value + 0.01
            or not isclose(notional, liquidity.used[day, symbol], abs_tol=0.01)
        ):
            raise ValueError(f"aggregate liquidity cap mismatch: {day} {symbol}")
    ordered = sorted(shares)
    detail = {} if liquidity is None else liquidity.stats
    return {
        "buy_fills": sum(f[3] == "BUY" for f in fills),
        "sell_fills": sum(f[3] == "SELL" for f in fills),
        "gross_traded_instrument_sessions": len(gross),
        "traded_instrument_sessions_without_prior_reference": no_reference,
        "p95_gross_participation_pct": 100 * ordered[int(0.95 * (len(ordered) - 1))]
        if ordered
        else None,
        "max_gross_participation_pct": 100 * ordered[-1] if ordered else None,
        "traded_instrument_sessions_above_one_pct": sum(x > 0.01 for x in ordered),
        "buy_clipped_attempts": detail.get("buy_clipped_attempts", 0),
        "sell_clipped_attempts": detail.get("sell_clipped_attempts", 0),
        "buy_partial_attempts": detail.get("buy_partial_attempts", 0),
        "sell_partial_attempts": detail.get("sell_partial_attempts", 0),
        "buy_clipped_attempt_notional_inr": detail.get(
            "buy_clipped_attempt_notional_inr", 0.0
        ),
        "sell_clipped_attempt_notional_inr": detail.get(
            "sell_clipped_attempt_notional_inr", 0.0
        ),
        "queued_exits_at_cutoff": [] if liquidity is None else liquidity.terminal,
        "liquidity_surcharge_inr": 0
        if liquidity is None
        else turnover * CAPACITY_SURCHARGE_ROUND_TRIP_BPS / 20000,
    }


def write_capacity_results(rows, prior_path):
    (study.HERE / "portfolio_capacity.json").write_text(
        json.dumps(
            {
                "announced_exit_baseline_sha256": hashlib.sha256(
                    prior_path.read_bytes()
                ).hexdigest(),
                "runner_sha256": hashlib.sha256(
                    Path(__file__).read_bytes()
                ).hexdigest(),
                "charged_stress_surcharge_round_trip_bps": CAPACITY_SURCHARGE_ROUND_TRIP_BPS,
                "results": rows,
            },
            indent=2,
        )
        + "\n"
    )
    study.write_csv(
        study.HERE / "portfolio_capacity.csv",
        [
            {
                **{
                    key: value
                    for key, value in row.items()
                    if not isinstance(value, (list, dict))
                },
                "queued_exit_positions": len(row["queued_exits_at_cutoff"]),
                **row["return_quality"],
            }
            for row in rows
        ],
    )


def audited_account_rows(
    label, model, capital, bps, metrics, ending, fills, periods, reference
):
    prior = reference[label, model, capital, bps]
    fields = (
        *practical_gates.METRICS,
        "new_entries",
        "closed_round_trips",
        "mean_exposure_pct",
        "mean_cash_pct",
        "fees_inr",
        "turnover_inr",
    )
    if (
        not isclose(ending, prior["ending_nav_inr"], abs_tol=0.01)
        or any(
            not isclose(metrics[key], prior[key], rel_tol=1e-10, abs_tol=1e-8)
            for key in fields
        )
        or metrics["return_quality"] != prior["return_quality"]
    ):
        raise ValueError(
            f"audit differed from the saved announced-exit account: {label} {model} {capital} {bps}"
        )
    digest = hashlib.sha256(json.dumps(sorted(fills), default=str).encode()).hexdigest()
    quality = metrics["return_quality"]
    for period in periods:
        full = period["period"] == "full"
        yield {
            "universe": label,
            "profile": model,
            "starting_capital_inr": capital,
            "round_trip_bps": bps,
            **period,
            "net_cagr_pct": metrics["cagr"] if full else None,
            **{key: value if full else None for key, value in quality.items()},
            "full_account_fill_sha256": digest,
        }


def resolve_event_matrix(root, *, cupid_cutoff=False):  # noqa: C901 - matched action matrix with dated claims
    prior_file = study.HERE / "action_matrix.json"
    prior = json.loads(prior_file.read_text())
    old = {
        (r["universe"], r["model"], r["capital"], r["bps"]): r
        for r in prior["results"]
        if r["variant"] == "verified_actions"
    }
    extra = {leg[1] for _, _, _, _, legs, _ in DEMERGER_EVIDENCE for leg in legs} | {
        CHILD_SPLIT_ISIN
    }
    snapshots, prices, sessions = matrix_inputs(root, extra_isins=extra)
    panels = {
        label: build_panel(symbols, prices, sessions)[0]
        for label, (symbols, _) in snapshots.items()
    }
    all_results, evidence = [], {}
    for label, unfiltered in panels.items():
        if cupid_cutoff and label != "nifty500":
            continue
        panel = cupid_membership_sensitivity(unfiltered) if cupid_cutoff else unfiltered
        symbols = snapshots[label][0]
        actions, notices, revisions, audit = match_retained_actions(
            root, symbols, prices, sessions
        )
        if revisions != prior["evidence"][label]["revisions"]:
            raise ValueError("retained annual notice revisions changed")
        locks, accepted = verified_bonus_exceptions(
            panel, symbols, actions, notices, revisions, audit
        )
        print(label, "verified bonus identity repairs", len(accepted), flush=True)
        evidence[label] = accepted
        featured, ranks, orders = matrix_decisions(
            panel, actions, cupid_cutoff=cupid_cutoff
        )
        for model in ACTION_MATRIX_MODELS:
            for capital in (1_000_000, 2_500_000):
                for bps in (25, 50, 100):
                    curve, fills = matrix_account(
                        panel,
                        featured,
                        ranks,
                        orders,
                        model,
                        bps,
                        capital,
                        actions,
                        locks,
                    )
                    result, _ = summarize(
                        panel,
                        curve,
                        fills,
                        bps,
                        panels["nifty500"][1],
                        share_actions=actions,
                    )
                    remaining = action_stress(
                        panel, curve, fills, actions, notices, held_only=True
                    )
                    claims, marks, flags = verified_child_claims(
                        panel, symbols, fills, actions, prices, audit, bps
                    )
                    old_r = old[label, model, capital, bps]
                    combined = curve[-1] + marks[-1] if flags[-1] else None
                    years = ((study.END - study.START).days + 1) / 365.25
                    all_results.append(
                        {
                            "universe": label,
                            "model": model,
                            "capital": capital,
                            "bps": bps,
                            "before": {
                                **{k: old_r[k] for k in practical_gates.METRICS},
                                "unresolved_event_stress": old_r["entitlements"][
                                    "modeled_with_material_event_price_moves_removed"
                                ],
                            },
                            "after": result,
                            "residual": remaining,
                            "demerger_claims": claims,
                            "child_terminal_marks_inr": marks[-1],
                            "first_unpriced_claim_session": next(
                                (
                                    str(day)
                                    for day, ok in zip(panel[-1], flags, strict=True)
                                    if not ok
                                ),
                                None,
                            ),
                            "unpriced_claim_sessions": flags.count(False),
                            "child_sales_inr": 0,
                            "parent_plus_child_mark_terminal_cagr": 100
                            * ((combined / capital) ** (1 / years) - 1)
                            if combined is not None
                            else None,
                        }
                    )
            print(label, model, "complete", flush=True)
    sources = (
        __file__,
        precommitted.__file__,
        precommitted_controls.__file__,
        utilization.__file__,
        rotation.__file__,
    )
    filename = (
        "resolved_events_cupid_cutoff.json" if cupid_cutoff else "resolved_events.json"
    )
    (study.HERE / filename).write_text(
        json.dumps(
            {
                "baseline_sha256": hashlib.sha256(prior_file.read_bytes()).hexdigest(),
                "sources_sha256": {
                    Path(path).name: hashlib.sha256(Path(path).read_bytes()).hexdigest()
                    for path in sources
                },
                "bonus_evidence": evidence,
                "results": all_results,
            },
            indent=2,
        )
        + "\n"
    )


def supplement_agel_claims(root):
    """Value the verified 2018 AGEL distribution at observed listing and cutoff closes."""
    ex_date = date(2018, 4, 5)
    listing = date(2018, 6, 18)
    isin = "INE364U01010"
    provider = NseBhavcopyProvider(storage_root=root)
    marks = []
    for day in (listing, study.END):
        rows = provider._read_cached_session(day)
        matching = (
            []
            if rows is None
            else [
                row
                for row in rows.rows
                if row.symbol == "ADANIGREEN"
                and row.isin == isin
                and isin not in rows.invalid_keys
                and row.symbol not in rows.invalid_keys
            ]
        )
        if len(matching) != 1:
            raise ValueError(f"missing unambiguous official AGEL mark {day}")
        marks.append(float(matching[0].close))
    if any(
        date.fromisoformat(event[1]) <= ex_date for event in BONUS_IDENTITY_EVIDENCE
    ):
        raise ValueError(
            "earlier order path has changed; old fills cannot establish AGEL entitlement"
        )
    holdings = defaultdict(int)
    blocked = set()
    source = study.HERE / "action_matrix_fills.csv"
    with source.open() as stream:
        for row in csv.DictReader(stream):
            if row["variant"] != "verified_actions" or row["symbol"] != "ADANIENT":
                continue
            key = (row["universe"], row["model"], int(row["capital"]), int(row["bps"]))
            if row["day"] == str(ex_date):
                blocked.add(key)
            if row["day"] < str(ex_date):
                key = (
                    row["universe"],
                    row["model"],
                    int(row["capital"]),
                    int(row["bps"]),
                )
                holdings[key] += int(row["qty"]) * (1 if row["side"] == "BUY" else -1)
    rows = []
    for (universe, model, capital, bps), qty in sorted(holdings.items()):
        if qty <= 0 or (universe, model, capital, bps) in blocked:
            continue
        units, fraction = divmod(761 * qty, 1000)
        rows.append(
            {
                "universe": universe,
                "model": model,
                "capital": capital,
                "bps": bps,
                "pre_ex_adani_enterprises_shares": qty,
                "adani_green_shares": units,
                "unbooked_fraction_numerator": fraction,
                "fraction_denominator": 1000,
                "listing_day_raw_close": marks[0],
                "terminal_raw_close": marks[1],
                "listing_date_net_mark_inr": units * marks[0] * (1 - bps / 20000),
                "terminal_net_mark_inr": units * marks[1] * (1 - bps / 20000),
                "cash_proceeds_inr": 0,
            }
        )
    (study.HERE / "resolved_events_agel_claims.json").write_text(
        json.dumps(
            {
                "effective_ex_date": str(ex_date),
                "record_date": "2018-04-06",
                "first_trading_date": str(listing),
                "ratio": "761:1000",
                "isin": isin,
                "terminal_date": str(study.END),
                "scope": "frozen cohort only; uses unchanged pre-2021 parent fills; no continuous marks or cash reinvestment",
                "sources": [
                    "https://www.adanigreenenergy.com/-/media/Project/GreenEnergy/Investor-Downloads/Annual-Reports/FY19.pdf",
                    "https://www.steelcitynettrade.com/Circulars/Listing%20of%20Equity%20Shares%20of%20Adani%20Green%20Energy.pdf",
                ],
                "blocked_accounts_with_ex_date_parent_fills": sorted(blocked),
                "results": rows,
            },
            indent=2,
        )
        + "\n"
    )


def render_universe():
    sources = json.loads((study.HERE / "universe_sources.json").read_text())
    results = json.loads((study.HERE / "universe_results.json").read_text())["results"]
    with (study.HERE / "universe_coverage.csv").open() as stream:
        coverage = list(csv.DictReader(stream))
    by_id = {(r["universe"], r["model"], r["bps"]): r for r in results}
    lines = [
        "# Nifty 200 versus Nifty 500",
        "",
        "Exploratory comparison over the same 1 January 2015 through 14 December 2026 window, with ₹1 million starting cash, no leverage, prior-close decisions and 25, 50 and 100 bps round-trip modeled costs. The 2026 calendar result is partial. These are fixed official constituent snapshots and unadjusted Bhavcopy prices.",
        "",
        "| Universe | Official rows | Admitted | Exclusions |",
        "|---|---:|---:|---|",
    ]
    for label, snapshot in sources["snapshots"].items():
        counts = Counter(r["status"] for r in coverage if r["universe"] == label)
        included = counts.pop("included")
        exclusions = ", ".join(
            f"{v} {k.replace('_', ' ')}" for k, v in sorted(counts.items())
        )
        lines.append(
            f"| {label} | {snapshot['constituents']} | {included} | {exclusions} |"
        )
    lines += [
        "",
        f"Digest validation accepted {len(sources['archive_digests'])} archives including warm-up. The paired accounts share the same scored sessions. The retained official files declare the same October 15, 2026 snapshot window end, with Nifty 500 retrieved October 17 and Nifty 200 October 19. A fresh official download failed during this run. The archived snapshots are the source for both cohorts. See the [archive and index checksums](universe_sources.json) and [constituent-level coverage and exclusions](universe_coverage.csv).",
        "",
        "ISIN continuity is required. The sample excludes securities with any missing session after their first usable bar. That ex-post completeness filter adds selection bias, and a later listing enters only when its observed history satisfies the strategy gates. The liquidity filter uses at least ₹50 and ₹25 crore median 20-session turnover. The common entry safety check screens recent daily moves over 35%. Industry labels come from the snapshots. Unbooked splits, distributions, demergers and identifier changes can alter returns and rankings. Both cohorts use raw prices to avoid mixing price bases. Results cannot isolate the effect of universe size from selection, differences in constituent composition or these data limitations.",
        "",
        "## Matched results at 25 bps",
        "",
        "| Model | Nifty 200 CAGR / win / drawdown % | Nifty 500 CAGR / win / drawdown % | CAGR change, pp |",
        "|---|---:|---:|---:|",
    ]

    def display(row):
        return " / ".join(
            f"{row[key]:.2f}" if row[key] is not None else "—"
            for key in ("cagr", "win_rate_pct", "dd")
        )

    for row in results:
        if row["universe"] == "nifty500" and row["bps"] == 25:
            other = by_id["nifty200", row["model"], 25]
            lines.append(
                f"| {row['model']} | {display(other)} | {display(row)} | {row['cagr'] - other['cagr']:+.2f} |"
            )
    lines += [
        "",
        "Instrument win rate uses completed flat-to-flat episodes across sleeves, with fees. Cash and all daily holdings reconcile to modeled NAV within ₹0.01. Exact comparisons treat absolute changes below 1.00 percentage point as practical ties. The absolute 25% drawdown cap and return bands still apply. The reported regimes use the same prior-close Nifty 500 cohort median 20-session return for both portfolios. Rally is above +2%, bear is below −2%, and sideways includes both boundaries. Each strategy continues to use its own cohort data for decisions.",
        "",
        "| Universe and model | CAGR at 25 / 50 / 100 bps % | Mean invested % at 25 | Closed episodes at 25 | Fees at 25, ₹ | Worst calendar year at 25 | Completed recovery sessions at 25 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in results:
        if row["bps"] == 25:
            key = row["universe"], row["model"]
            costs = " / ".join(f"{by_id[*key, b]['cagr']:.2f}" for b in (25, 50, 100))
            annual = row["annual_return_pct"]
            year = min(annual, key=annual.get)
            recovery = row["return_quality"]["longest_completed_recovery_sessions"]
            lines.append(
                f"| {' / '.join(key)} | {costs} | {row['mean_exposure_pct']:.1f} | {row['closed_round_trips']} | {row['fees_inr']:,.0f} | {year} ({annual[year]:.2f}%) | {recovery} |"
            )
    lines += [
        "",
        "The [full JSON](universe_results.json) includes all costs, exact measurements, pairwise one-point decisions, turnover, annual results, downside and recovery, and common regime counts and mean daily returns. The [monthly CSV](universe_monthly.csv) includes fees, holdings, exposure, entries and net returns.",
        "",
        "Run `PYTHONPATH=research/rotation_challenger:. .venv/bin/python research/rotation_challenger/portfolio_research.py <retained-data-root> --compare-universes` from the repository root. The adjusted Nifty 200 [practical comparison](PRACTICAL_REPORT.md) is a separate experiment. Scheduled research continues to use Nifty 200 V3.",
    ]
    (study.HERE / "UNIVERSE_REPORT.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--filing-ceiling":
        filing_ceiling(*(Path(value) for value in sys.argv[2:]))
    elif len(sys.argv) == 7 and sys.argv[1] == "--filing-recheck":
        filing_gate_recheck(*(Path(value) for value in sys.argv[2:]))
    elif "--recover-historical-quotes" in sys.argv[2:]:
        run_historical_quote_recovery(
            Path(sys.argv[1]),
            announced="--announced-exit" in sys.argv[2:],
            annual_audit="--annual-audit" in sys.argv[2:],
            capacity_study="--capacity-study" in sys.argv[2:],
            factor_study="--factor-study" in sys.argv[2:],
            quality_coverage_only="--quality-coverage-only" in sys.argv[2:],
            monthly_only="--monthly-only" in sys.argv[2:],
            quality_only="--quality-only" in sys.argv[2:],
            filing_rank_export=(Path(sys.argv[sys.argv.index("--filing-rank-export") + 1])
                if "--filing-rank-export" in sys.argv[2:] else None),
            quality_pdf_ledger=(Path(sys.argv[sys.argv.index("--quality-pdf-ledger") + 1])
                if "--quality-pdf-ledger" in sys.argv[2:] else None),
            fundamentals_root=(Path(sys.argv[sys.argv.index("--fundamentals-root") + 1])
                if "--fundamentals-root" in sys.argv[2:] else None),
        )
    elif "--membership-sensitivity" in sys.argv[2:]:
        run_membership_sensitivity(Path(sys.argv[1]))
    elif "--supplement-agel" in sys.argv[2:]:
        supplement_agel_claims(Path(sys.argv[1]))
    elif "--resolve-events" in sys.argv[2:]:
        resolve_event_matrix(
            Path(sys.argv[1]), cupid_cutoff="--cupid-cutoff" in sys.argv[2:]
        )
    elif "--performance-gap" in sys.argv[2:]:
        run_performance_gap(Path(sys.argv[1]))
    elif "--action-matrix" in sys.argv[2:]:
        run_action_matrix(Path(sys.argv[1]))
    elif "--reconcile-breadth" in sys.argv[2:]:
        reconcile_breadth(Path(sys.argv[1]))
    elif "--capital-sensitivity" in sys.argv[2:]:
        run_universes(Path(sys.argv[1]), capital_only=True)
    elif "--compare-universes" in sys.argv[2:]:
        run_universes(Path(sys.argv[1]))
        render_universe()
    elif "--nifty200-legacy" in sys.argv[2:]:
        main()
    elif len(sys.argv) == 2:
        run_historical_quote_recovery(Path(sys.argv[1]), announced=True, factor_study=True)
    else:
        raise SystemExit("Specify a retained-data root and an optional named study.")
