"""Retrospective composition. Weights are observed after replay and never passed into selection."""

import argparse
import json
from collections import Counter
from functools import partial
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_bear_hold_capacity as bear
import delivery_capacity_drawdowns as loss
import delivery_capacity_exposure as exposure
import delivery_costs
import delivery_reference_capacity as capacity
import portfolio_research as research
from delivery_reference_diagnostic import checksum

HERE = Path(__file__).parent
OUTPUT = HERE / "delivery_industry_exposure_v1.json"


def composition(holdings, nav, report):
    metadata, bound, total = report
    invested = fsum(holdings.values())
    if not 0 <= invested <= nav + 0.01 or nav <= 0:
        raise ValueError("invalid portfolio marks")
    parts = Counter()
    for industry, cap in bound.values():
        parts[industry] += cap
    top = sorted(bound, key=lambda code: (-bound[code][1], code))[:10]
    leading = max(parts, key=parts.get)
    portfolio = Counter()
    for code, value in holdings.items():
        if code in bound:
            portfolio[bound[code][0]] += value
    return {
        "portfolio_top10_pct": 100 * fsum(holdings.get(code, 0) for code in top) / nav,
        "index_top10_pct": 100 * sum(bound[code][1] for code in top) / total,
        "largest_industry": leading,
        "index_largest_industry_pct": 100 * parts[leading] / total,
        "portfolio_in_largest_industry_pct": 100 * portfolio[leading] / nav,
        "matched_industries_pct": {
            s: [100 * v / total, 100 * portfolio[s] / nav] for s, v in parts.items()
        },
        "unmatched_portfolio_pct": 100 * (invested - fsum(portfolio.values())) / nav,
        "unmatched_index_pct": metadata["missing_pct"],
        "cash_pct": 100 * (nav - invested) / nav,
    }


def observe_account(panel, curve, fills, inputs, ids, identity, row, reports):
    actions, _, transfers, _, verified, marks = inputs
    balances = dict(zip(panel[-1], curve[1:], strict=True))
    results = {}
    original = exposure.close_values

    def capture(day, book, raw, gaps, verified, issuer):
        values, prices = original(day, book, raw, gaps, verified, issuer)
        if day in reports:
            held = Counter()
            for (_, symbol), lots in book.items():
                held[ids[symbol]] += prices[symbol] * fsum(q for _, q in lots)
            if (
                abs(fsum(held.values()) - fsum(values.values())) > 0.01
                or day in results
            ):
                raise ValueError("inconsistent held equity")
            results[day] = composition(held, balances[day], reports[day])
        return values, prices

    with patch.object(exposure, "close_values", capture):
        (full,) = exposure.measure(
            panel,
            curve,
            fills,
            actions,
            transfers,
            marks,
            verified,
            identity,
            full=True,
        )
    exposure.verify_full(full, row)
    if results.keys() != reports.keys():
        raise ValueError("missing monthly portfolio")
    return {str(k): v for k, v in results.items()}


def compare(
    engine,
    panel,
    features,
    *args,
    fee_context,
    receipts,
    temp,
    reports,
    binding_digest,
    **options,
):
    expected = loss.checked_accounts()
    original = capacity.audit_run
    ids = fee_context["security_ids"]
    identity = research.dated_retry_issuer_lookup(
        panel[0], {isin: name for name, isin in ids.items()}
    )
    results = []

    def observe(engine, panel, curve, fills, account, terminal, budget, inputs):
        row = original(engine, panel, curve, fills, account, terminal, budget, inputs)
        if budget is not None:
            ref = expected.pop((row["nav_sha256"], row["fills_sha256"]))
            if row["status"] != "VERIFIED" or row["metrics"] != ref["metrics"]:
                raise ValueError("changed account")
            results.append(
                {
                    **{
                        k: ref[k]
                        for k in (
                            "cohort",
                            "extra_round_trip_bps",
                            "nav_sha256",
                            "fills_sha256",
                        )
                    },
                    "monthly": observe_account(
                        panel, curve, fills, inputs, ids, identity, row, reports
                    ),
                }
            )
        return row

    with (
        patch.object(capacity, "audit_run", observe),
        patch.object(bear, "OUTPUT", temp / "reference.json"),
    ):
        bear.compare(
            engine,
            panel,
            features,
            *args,
            fee_context=fee_context,
            receipts=receipts,
            **options,
        )
    if expected:
        raise ValueError("missing reference")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "accounts": results,
                "runner": checksum(Path(__file__)),
                "accounts_digest": loss.RECEIPT_SHA256,
                "binding_digest": binding_digest,
            },
            f,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        f.write("\n")


def main(original_repo):
    import industry_month_end as history  # noqa: PLC0415 - main checkout provides verified month-end inputs

    original = original_repo.resolve(strict=True) / "research/rotation_challenger"
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    reports = history.monthly()
    saved = json.loads((history.HERE / "industry_month_end_v1.json").read_bytes())
    if (
        saved["runner"] != checksum(Path(history.__file__))
        or saved["source"] != checksum(history.RECEIPT)
        or saved["months"] != {str(k): v[0] for k, v in reports.items()}
    ):
        raise ValueError("monthly binding drift")
    receipts = bear.frozen_receipts(original)
    with (
        TemporaryDirectory(
            prefix="delivery-industry.",
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp",
        ) as temp,
        capacity.retained_index_evidence(original),
        patch.object(
            delivery_costs,
            "run_study",
            partial(
                compare,
                binding_digest=checksum(history.HERE / "industry_month_end_v1.json"),
                reports=reports,
                receipts=receipts,
                temp=Path(temp),
            ),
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
