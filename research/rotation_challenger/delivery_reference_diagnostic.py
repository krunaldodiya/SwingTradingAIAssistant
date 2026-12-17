"""Explain missing participation references without changing the delivery replay."""

import hashlib
import json
from collections import Counter, defaultdict
from functools import cache, lru_cache
from pathlib import Path
from unittest.mock import patch

import delivery_costs
import portfolio_research as research
import precommitted

HERE = Path(__file__).resolve().parent
BASELINES = {
    "nifty500_daily_angel_one_delivery_v1.json": (
        "3f7012cc907c5e7697143aa15db8ba652d1c8dacd7bf0b274b719ccbe1ba1b9a"
    ),
    "nifty500_daily_delivery_closeout_v1.json": (
        "1bb3772dd303a02ad4f6307725ac8c8607571b6701725da5e92eeb7bd83a55ef"
    ),
}
OUTPUT = HERE / "delivery_reference_diagnostic_v1.json"


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def references():
    result = []
    for name, digest in BASELINES.items():
        path = HERE / name
        if checksum(path) != digest:
            raise ValueError(f"changed benchmark receipt: {name}")
        result.append(json.loads(path.read_bytes()))
    baseline, _ = result
    for name, digest in baseline["sources"].items():
        if checksum(HERE / name) != digest:
            raise ValueError(f"changed benchmark source: {name}")
    return tuple(result)


def prior_window(grid, location):
    if location < 0 or location >= len(grid):
        raise ValueError("execution index outside grid")
    return grid[max(0, location - 20) : location]


def archive_state(source, isin):
    """Classify a gap by exact exchange identifier, with no alternate series used."""
    if source is None:
        return "archive_unavailable"
    rows = [row for row in source.rows if row.isin == isin]
    if isin in source.invalid_keys or any(
        row.symbol in source.invalid_keys for row in rows
    ):
        return "archive_identity_quarantined"
    if any(row.series == "EQ" and row.volume > 0 for row in rows):
        return "positive_eq_outside_replay"
    if any(row.series == "EQ" for row in rows):
        return "zero_volume_eq"
    if rows:
        return "non_eq_series_only"
    return "no_exact_isin_row"


def window_facts(series, window, day, isin, read_archive, transfers, symbol):
    if any(prior >= day for prior in window):
        raise ValueError("reference window includes execution or future data")
    admitted, gaps = Counter(), Counter()
    for prior in window:
        idx = series.date_to_idx.get(prior)
        if idx is None:
            gaps[archive_state(read_archive(prior), isin)] += 1
        else:
            bar = series.bars[idx]
            admitted["positive" if bar.close * bar.volume > 0 else "nonpositive"] += 1
    first = min(series.date_to_idx)
    # A transfer is corroborating custody evidence; it does not license splicing.
    documented_transfer = any(
        symbol in transfers.get(d, {}).values() for d in (*window, day)
    )
    if len(window) < 20:
        cause = "fewer_than_20_market_sessions"
    elif admitted["positive"] > 9:
        raise ValueError("zero reference contradicts positive 20-session median")
    elif documented_transfer and first >= window[0]:
        cause = "thin_successor_history_with_documented_transfer"
    elif first >= window[0]:
        cause = "thin_history_at_first_admission"
    else:
        cause = "gaps_after_first_admission"
    return cause, admitted["positive"], gaps


def missing_fills(fills, reasons, reference):
    """Group gross fills at the same instrument-session and reconcile reason rows."""
    by_reason = Counter(tuple(row[:5]) for row in reasons)
    by_fill = Counter(
        (day, symbol, side, qty, price)
        for day, _, symbol, side, qty, price, _, _ in fills
    )
    if by_reason != by_fill:
        raise ValueError("fill reasons differ from the execution ledger")
    group = defaultdict(Counter)
    for day, symbol, side, _, _, reason in reasons:
        value = reference(symbol, day)
        if value < 0:
            raise ValueError("negative reference")
        if value == 0:
            group[day, symbol][f"{side}:{reason}"] += 1
    return group


def describe(groups, facts):
    causes, archive_gaps, positive_days, years = (
        Counter(),
        Counter(),
        Counter(),
        Counter(),
    )
    fill_reasons, instrument_day_reasons, cause_and_side = (
        Counter(),
        Counter(),
        Counter(),
    )
    for key, reasons in groups.items():
        day, _ = key
        cause, count, gaps = facts(key)
        causes[cause] += 1
        archive_gaps.update(gaps)
        positive_days[count] += 1
        years[day.year] += 1
        fill_reasons.update(reasons)
        instrument_day_reasons.update(reasons.keys())
        cause_and_side.update(
            f"{cause}/{side}" for side in {r.split(":")[0] for r in reasons}
        )
    return {
        "instrument_days_missing": len(groups),
        "distinct_instruments": len({symbol for _, symbol in groups}),
        "distinct_sessions": len({day for day, _ in groups}),
        "missing_instrument_days_by_year": dict(years),
        "cause_by_instrument_day": dict(causes),
        "positive_prior_days_histogram": dict(positive_days),
        "prior_archive_gaps_by_evidence": dict(archive_gaps),
        "fill_counts_by_reason": dict(fill_reasons),
        "instrument_day_counts_by_reason": dict(instrument_day_reasons),
        "cause_and_side_by_instrument_day": dict(cause_and_side),
    }


def compare(
    engine,
    panel,
    features,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    verified,
    *,
    fee_context,
    **options,
):
    baseline, closeout = references()
    expected = {row["extra_round_trip_bps"]: row for row in closeout["accounts"]}
    grid = features[1][0]
    indexes = {day: idx for idx, day in enumerate(grid)}
    reference = precommitted.prior_traded_value(panel[0], grid)
    original = engine.matrix_account
    groups = {}
    participation = {}
    provider = engine.NseBhavcopyProvider(storage_root=fee_context["root"])

    @cache
    def facts(key):
        day, symbol = key
        return window_facts(
            panel[0][symbol],
            prior_window(grid, indexes[day]),
            day,
            fee_context["security_ids"][symbol],
            read_archive,
            transfers or {},
            symbol,
        )

    @lru_cache(maxsize=24)
    def read_archive(day):
        return provider._read_cached_session(day)

    def measure(*call_args, **kwargs):
        account = kwargs.get("delivery_execution")
        if account is None:
            return original(*call_args, **kwargs)
        reasons = []
        curve, fills = original(*call_args, fill_reasons=reasons, **kwargs)
        extra = int(account.stress * 20_000)
        if extra in groups:
            raise ValueError("duplicate delivery account")
        groups[extra] = missing_fills(fills, reasons, reference)
        turnover = sum(qty * price for _, _, _, _, qty, price, _, _ in fills)
        reported = engine.capacity_fill_audit(fills, reference, None, turnover)
        if (
            reported != expected[extra]["participation"]
            or len(groups[extra])
            != (reported["traded_instrument_sessions_without_prior_reference"])
        ):
            raise ValueError("participation differs from the matched closeout")
        participation[extra] = reported["gross_traded_instrument_sessions"]
        print(f"Verified delivery participation at +{extra} bps.", flush=True)
        return curve, fills

    with patch.object(engine, "matrix_account", measure):
        actual = delivery_costs.compare_accounts(
            engine,
            panel,
            features,
            actions,
            locks,
            blocked,
            marks,
            announced,
            cross,
            transfers,
            bonus,
            uncertain,
            verified,
            fee_context=fee_context,
            **options,
        )
    if actual["control_sha256"] != baseline["control_sha256"] or (
        engine.paper_digest(actual["results"])
        != engine.paper_digest(baseline["results"])
    ):
        raise ValueError("baseline delivery or flat control results differ")
    if sorted(groups) != sorted(expected) or set(groups) != {0, 25}:
        raise ValueError("delivery accounts unavailable or mismatched")
    evidence = {
        "window": actual["window"],
        "sessions": len(panel[-1]),
        "reference_window_sessions": 20,
        "frozen_inputs": BASELINES,
        "diagnostic_sha256": checksum(Path(__file__)),
        "matched_controls": [
            {
                k: row[k]
                for k in (
                    "flat_round_trip_bps",
                    "delivery_extra_bps",
                    "nav_sha256",
                    "fills_sha256",
                    "valid",
                )
            }
            for row in actual["results"]
        ],
        "shared_missing_instrument_days": len(groups[0].keys() & groups[25].keys()),
        "accounts": [
            {
                "delivery_extra_bps": extra,
                "all_traded_instrument_days": participation[extra],
                **describe(group, facts),
            }
            for extra, group in sorted(groups.items())
        ],
    }
    with OUTPUT.open("x") as handle:
        json.dump(evidence, handle, indent=2, sort_keys=True)
        handle.write("\n")


def main():
    references()
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    with patch.object(delivery_costs, "run_study", compare):
        research.run_historical_quote_recovery(
            Path.home() / "SwingTradingAIAssistantData",
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            calendar_restore=True,
            residual_trial="daily_delivery_replay",
        )


if __name__ == "__main__":
    main()
