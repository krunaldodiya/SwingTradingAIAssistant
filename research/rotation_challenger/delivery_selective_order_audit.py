"""Verify corrected selective order parity from private, hypothetical clear-action cases."""

import json
from collections import Counter
from decimal import Decimal
from math import isclose
from pathlib import Path

import delivery_selective_cases as capture
import delivery_selective_signal_audit as audit
from delivery_costs import buy_total
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_selective_order_audit_v1.json")
preview = audit.preview


def expected(row):
    stress = Decimal(row["stress"])
    if stress != Decimal(row["case"]["extra_bps"]) / 20000:
        raise ValueError("stress mismatch")
    buys = [
        {
            "symbol": s,
            "shares": q,
            "maximum_modeled_open_inr": p,
            "maximum_reserved_inr": float(buy_total(Decimal(str(p)), q, stress)),
        }
        for s, (q, p) in row["buys"]
    ]
    sales = dict(row["sales"])
    if len(sales) != len(row["sales"]) or len(
        {s for s, _ in row["buys"]} | sales.keys()
    ) != len(buys) + len(sales):
        raise ValueError("duplicate trade")
    return buys, sales


def confirm(view, buys, sales):
    if (
        view["additions"] != buys
        or len(view["reductions"]) != len(sales)
        or {x["symbol"]: x["shares"] for x in view["reductions"]} != sales
    ):
        raise ValueError("order mismatch")
    if not isclose(
        view["cash_reserved_inr"],
        sum(x["maximum_reserved_inr"] for x in buys),
        rel_tol=0,
        abs_tol=0.005,
    ):
        raise ValueError("cash mismatch")


def confirm_veto(original, revised, symbol, buys, sales):
    confirm(revised, buys, sales)
    expected_rows = [
        {**row, "action": "BLOCKED", "share_delta": None}
        if row["symbol"] == symbol
        else row
        for row in original["decisions"]
    ]
    if revised["decisions"] != expected_rows:
        raise ValueError("incorrect veto decision")


def check(row, model, eligible):
    case = row["case"]
    receipt = model.evening(case)
    weights = row["weights"]
    _, native = preview.daily.targets(case, profile=preview.daily.RETENTION)
    target = 100 if receipt["resized"] else native
    if (
        receipt["eligible"] != eligible
        or receipt["targets"] != [s for s, _ in weights]
        or any(
            not isclose(w * 1000, target, rel_tol=0, abs_tol=1e-10) for _, w in weights
        )
    ):
        raise ValueError("target mismatch")
    buys, sales = expected(row)
    confirm(receipt["plan"], buys, sales)
    states = case["action_states"]
    view = model.project(receipt, case, states)
    confirm(view, buys, sales)
    deltas = {r["symbol"]: r["shares"] for r in buys}
    deltas.update({s: -q for s, q in sales.items()})
    if {r["symbol"] for r in view["decisions"]} != case[
        "holdings"
    ].keys() | deltas.keys() or any(
        (r["share_delta"] or 0) != deltas.get(r["symbol"], 0) for r in view["decisions"]
    ):
        raise ValueError("share mismatch")
    if buys:
        changed = states.copy()
        s = buys[0]["symbol"]
        del changed[s]
        confirm_veto(view, model.project(receipt, case, changed), s, buys[1:], sales)
    if sales:
        changed = states.copy()
        remaining = sales.copy()
        s = next(iter(sales))
        del changed[s], remaining[s]
        confirm_veto(view, model.project(receipt, case, changed), s, buys, remaining)
    return Counter(
        reviews=1,
        eligible=int(eligible),
        resized=int(receipt["resized"]),
        buy_vetoes=int(bool(buys)),
        sale_vetoes=int(bool(sales)),
        marked=int(bool(case.get("valuation_only"))),
        buys=len(buys),
        sales=len(sales),
        with_holdings=int(bool(case["holdings"])),
    )


def evaluate(account, ref):
    extra = account["extra"]
    daily = account["daily"]
    days = [r[0] for r in daily]
    flags = account["flags"]
    if (
        len(days) != 2961
        or len(account["cases"]) != len(days) - 1
        or list(flags) != days
        or preview.digest([account["capital"], *[r[1] for r in daily]])
        != ref["daily"]["nav_sha256"]
        or extra != ref["extra"]
    ):
        raise ValueError("account drift")
    signals = audit.verify(account, flags)
    counts = Counter()
    for i, row in enumerate(account["cases"]):
        if (row["case"]["session"], row["case"]["following"]) != (days[i], days[i + 1]):
            raise ValueError("session mismatch")
        model = preview.Preview(audit.window(account, i + 1), days[: i + 1])
        counts.update(check(row, model, flags[days[i]]))
    if signals["eligible"] != ref["selective_counts"]["eligible"]:
        raise ValueError("different eligibility count")
    return {"extra": extra, "signals": signals, "orders": dict(counts)}


def calculate():
    manifest = json.loads(capture.OUTPUT.read_bytes())
    if (
        manifest["runner"] != checksum(Path(capture.__file__))
        or manifest["source"] != capture.SOURCE
        or manifest["handoff"] != checksum(capture.HANDOFF)
        or checksum(capture.trial.OUTPUT) != capture.SOURCE
        or [r["extra"] for r in manifest["results"]] != [0, 25]
    ):
        raise ValueError("changed capture")
    results = []
    refs = json.loads(capture.trial.OUTPUT.read_bytes())["results"]
    for info, ref in zip(manifest["results"], refs, strict=True):
        path = capture.PRIVATE / str(info["extra"]) / "accounts.json"
        if path.is_symlink() or checksum(path) != info["private"]:
            raise ValueError("changed history")
        doc = json.loads(path.read_bytes())
        if doc["source"] != capture.SOURCE or doc["runner"] != manifest["runner"]:
            raise ValueError("wrong source")
        row = evaluate(doc["records"], ref)
        if (
            row["orders"]["marked"] != info["marked"]
            or row["orders"]["reviews"] != info["cases"]
        ):
            raise ValueError("capture totals differ")
        results.append(row)
        print(row, flush=True)
    return {
        "source": checksum(capture.OUTPUT),
        "runner": checksum(Path(__file__)),
        "adapter": checksum(Path(preview.__file__)),
        "hypothetical_clearance": True,
        "accounts": results,
    }


if __name__ == "__main__":
    result = calculate()
    with OUTPUT.open("x") as fp:
        json.dump(result, fp, indent=2, allow_nan=False)
        fp.write("\n")
