"""Explain an isolated allocation. Do not infer an account-wide exit or an executed fill."""


def classify(book, buys, sells, marks, states, reserved):
    if buys.keys() & sells.keys() or not sells.keys() <= book.keys():
        raise ValueError("conflicting directions")
    rows = []
    for symbol in sorted(book.keys() | buys.keys()):
        held = book.get(symbol, 0)
        change = buys.get(symbol, 0) - sells.get(symbol, 0)
        if change < -held or int(change) != change or (symbol in marks and change):
            raise ValueError("invalid share delta")
        if states.get(symbol) != "ACTION_COVERAGE_VERIFIED":
            action = "BLOCKED"
        elif symbol in marks:
            action = "VALUATION_ONLY"
        elif change > 0:
            action = "ADD" if held else "BUY"
        elif change < 0:
            action = "EXIT" if held == -change else "TRIM"
        else:
            action = "HOLD"
        rows.append(
            {
                "symbol": symbol,
                "held": held,
                "action": action,
                "share_delta": None
                if action in ("BLOCKED", "VALUATION_ONLY")
                else change,
                "evening_target": symbol in reserved,
            }
        )
    return rows


def project(shadow, receipt, case, updated_states, *, profile):
    brief = shadow.morning(receipt, case, updated_states, profile=profile)
    plan = receipt["plan"]
    approvals = {
        s for s, v in updated_states.items() if v == "ACTION_COVERAGE_VERIFIED"
    }
    buys = {r["symbol"]: r["shares"] for r in plan["additions"]}
    sells = {r["symbol"]: r["shares"] for r in plan["reductions"]}
    if brief["additions"] != [r for r in plan["additions"] if r["symbol"] in approvals]:
        raise ValueError("morning additions differ")
    return {
        **brief,
        "allocation": case["phase"],
        "scope": "simulated_allocation_only",
        "reductions": [dict(r) for r in plan["reductions"] if r["symbol"] in approvals],
        "decisions": classify(
            case["holdings"],
            buys,
            sells,
            case.get("valuation_only") or {},
            updated_states,
            set(receipt["targets"]),
        ),
    }
