"""Predeclared weak-close new-issuer sizing under synchronized delivery capacity."""

import argparse
import hashlib
import json
import shutil
import subprocess
from collections import Counter
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import delivery_bear_hold_capacity as bear
import delivery_costs
import delivery_reference_capacity as capacity
import delivery_weak_new_issuer as scope
import portfolio_research as research
import precommitted
from delivery_reference_diagnostic import checksum

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "delivery_weak_new_issuer_v3.json"
SCOPE_COMMIT = "4c57511d7a8d4cf88c44465197569eb49173db1c"
ENGINE_V3 = ("portfolio_research.py", "precommitted.py")
SUMMARY_METRICS = (
    "cagr",
    "dd",
    "win_rate_pct",
    "closed_round_trips",
    "fees_inr",
    "turnover_inr",
    "mean_exposure_pct",
    "mean_cash_pct",
)


def verified_input():
    path = HERE / scope.CONTROL
    if checksum(path) != scope.CONTROL_SHA:
        raise ValueError("frozen capped delivery receipt changed")
    previous = json.loads(path.read_bytes())
    for filename, frozen in previous["execution_sha256"].items():
        if filename in ENGINE_V3:
            git = shutil.which("git")
            if git is None:
                raise ValueError("Git is required to verify the frozen v2 sources")
            original = subprocess.check_output(  # noqa: S603 - resolved Git and allowlisted commit paths
                [
                    git,
                    "show",
                    f"{SCOPE_COMMIT}:research/rotation_challenger/{filename}",
                ],
                cwd=HERE,
            )
            measured = hashlib.sha256(original).hexdigest()
        else:
            measured = checksum(HERE / filename)
        if measured != frozen:
            raise ValueError(f"frozen delivery source changed: {filename}")
    if (
        checksum(Path(bear.delivery_bear_hold.__file__))
        != previous["bear_hold_source_sha256"]
    ):
        raise ValueError("frozen weak-market retention decision differs")
    return previous


class ExitBudget(capacity.AuditedBudget):
    def __init__(self, reference):
        super().__init__(reference)
        self.sell_attempts = []

    def take(self, day, symbol, side, quantity, price):
        executed = super().take(day, symbol, side, quantity, price)
        if side == "SELL" and quantity != executed:
            self.sell_attempts.append((str(day), symbol, quantity, price, executed))
        return executed


class ClosingObserver:
    def __init__(self, issuer, regimes, stress, enabled):
        self.issuer = issuer
        self.regimes = regimes
        self.stress = stress
        self.enabled = enabled
        self.held = {}
        self.counts = Counter()
        self.released = Decimal(0)

    def __call__(self, states, day, sleeve):
        occupied, unknown = precommitted.issuer_retry_snapshot(states, day, self.issuer)
        self.held[day] = (
            {issuer for issuer, flags in occupied.items() if "held" in flags},
            bool(unknown),
        )
        buys = next(
            state["pending"][1] for state in states if state["sleeve"] == sleeve
        )
        if not self.enabled:
            return buys
        reduced, audit = scope.halve_new_reservations(
            states, day, sleeve, self.regimes[day][-1], self.issuer, self.stress
        )
        self.counts["weak_closes"] += audit["regime"] == "WEAK"
        self.counts["median_unavailable"] += audit["regime"] == "UNAVAILABLE"
        self.counts["closes_with_reduced_reservations"] += bool(audit.get("halved"))
        for key in (
            "halved",
            "rounded_to_zero",
            "existing_or_other_pending",
            "released_shares",
        ):
            self.counts[key] += audit.get(key, 0)
        self.released += Decimal(audit.get("released_cash_inr", "0"))
        return reduced

    def actual_company_openings(self, days, fills, until):
        previous = {
            opening: close for close, opening in zip(days[:-1], days[1:], strict=True)
        }
        result, issuer_days = Counter(), set()
        for day, _, symbol, side, *_ in fills:
            if side != "BUY" or day > until:
                continue
            review = previous[day]
            identity = self.issuer(review, symbol)
            held, unknown = self.held[review]
            if identity is None or (identity not in held and unknown):
                result["unresolved_buy_fills"] += 1
            elif identity in held:
                result["existing_issuer_buy_fills"] += 1
            else:
                issuer_days.add((day, identity))
                result["new_issuer_buy_fills"] += 1
        result["new_issuer_openings"] = len(issuer_days)
        result["days_with_new_issuer_openings"] = len({day for day, _ in issuer_days})
        return dict(result)


def assert_parity(base, sync):
    scope.verify_synchronized_control(
        (base["curve"], base["fills"], base["sell_reasons"]),
        (sync["curve"], sync["fills"], sync["sell_reasons"]),
    )
    if (
        sorted(base["budget"].sell_attempts) != sorted(sync["budget"].sell_attempts)
        or sorted_rows(base["budget"].terminal) != sorted_rows(sync["budget"].terminal)
        or base["terminal"] != sync["terminal"]
    ):
        raise ValueError("synchronized control delayed sell obligations differ")
    if base["account"]["metrics"] != sync["account"]["metrics"]:
        raise ValueError("synchronized control historical metrics differ")


def sorted_rows(rows):
    return sorted(json.dumps(row, sort_keys=True) for row in rows)


def replay(context, extra, observer):
    engine, panel, features, orders, schedule, fixed, capital, prior, ids, review = (
        context
    )
    (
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
    ) = fixed
    terminal, fills, reasons = {}, [], []
    fee_book = delivery_costs.DeliveryExecution(fills, ids, extra_bps=extra)
    budget = ExitBudget(prior)
    guarded = capacity.VerifiedMarks(marks, verified)
    curve, fills = engine.matrix_account(
        panel,
        features,
        {},
        orders,
        "breadth_buffer",
        0,
        capital,
        actions,
        locks,
        entry_blocked=blocked,
        gap_marks=guarded,
        announced_exits=announced,
        liquidity=budget,
        reserve_by_rank=True,
        whole_shares=True,
        terminal_state=terminal,
        position_transfers=transfers,
        bonus_trade_restrictions=bonus,
        selection_events=[],
        fill_reasons=reasons,
        review_schedule=schedule,
        rebalance_weights=review,
        delivery_execution=fee_book,
        delivery_capacity_v2=True,
        delivery_capacity_v3_observer=observer,
    )
    original_order = list(fills)
    # Metrics use the same serialization as v2. Fee calculation has already completed.
    fills.sort(key=lambda row: research.rotation.PHASES.index(int(row[-1])))
    result = capacity.audit_run(
        engine,
        panel,
        curve,
        fills,
        fee_book,
        terminal,
        budget,
        (actions, cross, transfers, uncertain, verified, guarded),
    )
    if result["status"] != "VERIFIED":
        raise ValueError(
            f"delivery v3 account has unresolved evidence: {result['status']}"
        )
    result["capacity"].pop("liquidity_surcharge_inr")
    result["closing_queue"] = bear.closing_queue(
        panel[-1][-1], budget, terminal, panel[0], guarded
    )
    return {
        "curve": curve,
        "fills": fills,
        "native_order_changed": original_order != fills,
        "terminal": terminal,
        "budget": budget,
        "account": result,
        "sell_reasons": [row for row in reasons if row[2] == "SELL"],
    }


def aggregate_periods(context, row, observer):
    engine, panel, _, _, _, fixed, _, _, _, _ = context
    actions, _, _, marks, _, cross, transfers, _, _, verified = fixed
    days = panel[-1]
    curve, fills = row["curve"], row["fills"]
    full = row["account"]
    stop = max(i for i, day in enumerate(days, 1) if day.year < days[-1].year)
    end = days[stop - 1]
    prefix, _ = engine.execution_closeout(
        (*panel[:-1], days[:stop]),
        curve[: stop + 1],
        [r for r in fills if r[0] <= end],
        0,
        cross,
        actions,
        transfers,
        marks,
        verified,
    )
    return {
        "full_period": {
            **{key: full["metrics"][key] for key in SUMMARY_METRICS},
            "recovery": full["recovery"],
            "company_openings": observer.actual_company_openings(days, fills, days[-1]),
        },
        "complete_years": {
            "through": str(end),
            **{key: prefix[key] for key in SUMMARY_METRICS},
            "recovery": engine.peak_drawdown_recovery(days[:stop], curve[: stop + 1]),
            "company_openings": observer.actual_company_openings(days, fills, end),
        },
    }


def compare(engine, panel, features, *inputs, fee_context, frozen, **options):
    days = panel[-1]
    fixed, control_hash = engine.daily_switching_frozen_source()
    if (
        frozen["window"] != [str(days[0]), str(days[-1])]
        or frozen["sessions"] != len(days)
        or control_hash
        != "9dcc29e42ebcf0294e73c5ac7db5065ee86ed540f195ac045657ba79e6fe2cc1"
    ):
        raise ValueError("changed date grid or strategy freeze")
    schedule = engine.daily_rank_first_schedule(days)
    orders, rankings = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(days))
    )
    regimes = engine.daily_retention_decision_regimes(features, orders)
    if [[str(d), *e] for d, e in regimes.items()] != fixed["decision_regime_evidence"]:
        raise ValueError("changed weak-market decision regime evidence")
    changed = []
    review = bear.retention_review(
        True,
        changed,
        engine,
        rankings,
        {day: i for i, day in enumerate(days)},
        regimes,
        features[2],
        inputs[4],
    )
    prior = precommitted.prior_traded_value(panel[0], features[1][0])
    identity = engine.dated_retry_issuer_lookup(
        panel[0], {isin: name for name, isin in fee_context["security_ids"].items()}
    )
    context = (
        engine,
        panel,
        features,
        orders,
        schedule,
        inputs,
        fixed["capital_inr"],
        prior,
        fee_context["security_ids"],
        review,
    )
    references = {
        r["extra_round_trip_bps"]: r
        for r in frozen["results"]
        if r["cohort"] == "bear_hold" and r["cap_fraction"] == capacity.PARTICIPATION
    }
    results = []
    for extra in (0, 25):
        print(
            f"Verifying v2 and synchronized v3 capped controls at +{extra} bps.",
            flush=True,
        )
        base = replay(context, extra, None)
        bear.match_account(base["account"], references[extra])
        if base["account"]["closing_queue"] != references[extra]["closing_queue"]:
            raise ValueError("frozen v2 closing exit queue differs")
        observer = ClosingObserver(identity, regimes, Decimal(extra) / 20000, False)
        synchronized = replay(context, extra, observer)
        assert_parity(base, synchronized)
        match = synchronized["account"]
        results.append(
            {
                "arm": "synchronized_control",
                "extra_round_trip_bps": extra,
                "matched_reference": True,
                "serialization_reordered": synchronized["native_order_changed"],
                "clipped_exit_attempts_checked": len(base["budget"].sell_attempts),
                "nav_sha256": match["nav_sha256"],
                "fills_sha256": match["fills_sha256"],
                "closing_queue": match["closing_queue"],
                **aggregate_periods(context, synchronized, observer),
            }
        )
    for extra in (0, 25):
        print(f"Running weak-close new-issuer candidate at +{extra} bps.", flush=True)
        observer = ClosingObserver(identity, regimes, Decimal(extra) / 20000, True)
        candidate = replay(context, extra, observer)
        row = candidate["account"]
        results.append(
            {
                "arm": "half_new_issuer_weak_close",
                "extra_round_trip_bps": extra,
                "nav_sha256": row["nav_sha256"],
                "fills_sha256": row["fills_sha256"],
                "closing_queue": row["closing_queue"],
                "reservation_counts": dict(observer.counts),
                "released_reservation_cash_inr": str(observer.released),
                "participation": row["capacity"],
                **aggregate_periods(context, candidate, observer),
            }
        )
    with OUTPUT.open("x") as handle:
        json.dump(
            {
                "engine_version": "synchronized_delivery_capacity_v3",
                "predeclared_prd_commit": scope.PRD_COMMIT,
                "frozen_reference_sha256": scope.CONTROL_SHA,
                "window": frozen["window"],
                "sessions": len(days),
                "current_sources_sha256": {
                    name: checksum(HERE / name)
                    for name in (*ENGINE_V3, Path(__file__).name)
                },
                "results": results,
            },
            handle,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        handle.write("\n")


def main(original_repo):
    original = original_repo.resolve(strict=True) / "research/rotation_challenger"
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    frozen = verified_input()
    with (
        capacity.retained_index_evidence(original),
        patch.object(
            delivery_costs,
            "run_study",
            lambda *a, **kw: compare(*a, frozen=frozen, **kw),
        ),
    ):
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-repo", required=True, type=Path)
    main(parser.parse_args().original_repo)
