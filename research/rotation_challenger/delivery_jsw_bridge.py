"""Isolate a verified JSW Steel custody transfer for the direction-group trial."""

import argparse
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_direction_groups as trial
import portfolio_research as engine
from delivery_reference_diagnostic import checksum
from legacy_asof_provider import LegacyAsOfProvider

OUTPUT = Path(__file__).with_name("delivery_jsw_bridge_v1.json")
OLD, NEW = "INE019A01020", "INE019A01038"
EX, CHANGE = date(2017, 1, 4), date(2017, 1, 5)


def evidence(root):
    receipts = LegacyAsOfProvider(
        storage_root=root, as_of=engine.study.END
    ).retained_action_notices(2017)
    if not receipts:
        raise ValueError("no action notice")
    for rows in receipts.values():
        matched = [
            r
            for r in rows
            if r.get("symbol") == "JSWSTEEL" and r.get("exDate") == "04-Jan-2017"
        ]
        if (
            len(matched) != 1
            or matched[0].get("isin") != OLD
            or matched[0].get("recDate") != "05-Jan-2017"
            or matched[0].get("subject", "").strip() != "Fv Splt Frm Rs 10 To Re 1"
        ):
            raise ValueError("conflicting split notice")
    provider = engine.NseBhavcopyProvider(storage_root=root)
    quotes = []
    for day, isin, close in [
        (date(2017, 1, 3), OLD, "1644.55"),
        (EX, OLD, "163.05"),
        (CHANGE, NEW, "175.65"),
    ]:
        archive = provider._read_cached_session(day)
        rows = [r for r in archive.rows if r.symbol == "JSWSTEEL" and r.series == "EQ"]
        if (
            len(rows) != 1
            or rows[0].isin != isin
            or Decimal(str(rows[0].close)) != Decimal(close)
            or {isin, "JSWSTEEL"}.intersection(archive.invalid_keys)
        ):
            raise ValueError("unverified EQ quote")
        quotes.append([str(day), isin, close, archive.sha256])
    return {"notices": sorted(receipts), "quotes": quotes}


def bridge(args):
    ids = args[10]
    inverse = {isin: key for key, isin in ids.items()}
    if len(inverse) != len(ids) or not {OLD, NEW}.issubset(inverse):
        raise ValueError("ambiguous or missing stable identity")
    old, new = inverse[OLD], inverse[NEW]
    raw = args[1][0]
    inputs = list(args[9])
    actions, locks = inputs[:2]
    transfers = inputs[6]
    if not (
        old in raw
        and new in raw
        and max(raw[old].date_to_idx) == EX
        and min(raw[new].date_to_idx) == CHANGE
    ):
        raise ValueError(
            f"raw identity dates differ: {max(raw[old].date_to_idx)}, {min(raw[new].date_to_idx)}"
        )
    booked = [
        (d, s, actions[d][s])
        for d in (EX, CHANGE)
        for s in (old, new)
        if s in actions.get(d, {})
    ]
    if booked and booked != [(EX, old, 10)]:
        raise ValueError("conflicting booked share terms")
    inputs[0] = {**actions, EX: {**actions.get(EX, {}), old: 10}}
    for d in (EX, CHANGE):
        current = transfers.get(d, {})
        if {old, new}.intersection(current) or {old, new}.intersection(
            current.values()
        ):
            raise ValueError("duplicate transfer")
    inputs[1] = {
        **locks,
        **{d: set(locks.get(d, ())) | {old, new} for d in (EX, CHANGE)},
    }
    inputs[6] = {**transfers, CHANGE: {**transfers.get(CHANGE, {}), old: new}}
    return (*args[:9], tuple(inputs), *args[10:])


def main(original):
    proof = evidence(Path.home() / "SwingTradingAIAssistantData")
    reference = json.loads(trial.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(trial.__file__)) != reference["runner"]:
        raise ValueError("control changed")
    native = trial.run
    results = []

    def run(replay, args, independent, prepared):
        control = native(replay, args, independent, prepared)
        adjusted = bridge(args)
        capacity = trial.base.peer.study.capacity
        audit = capacity.audit_run
        units = []

        def observe(*items):
            old, new = next(
                (a, b) for a, b in adjusted[9][6][CHANGE].items() if args[10][a] == OLD
            )
            trace = engine.split_successor_units(items[3], old, new, EX, CHANGE, 10)
            units.append({k: v for k, v in trace.items() if k.startswith("units_")})
            return audit(*items)

        with patch.object(capacity, "audit_run", observe):
            result = native(replay, adjusted, independent, prepared)
        if result["account"]["status"] == "VERIFIED" and len(units) != 1:
            raise ValueError("missing share evidence")
        result["split_units"] = units
        print(result["account"]["status"], flush=True)
        results.append(result)
        return control

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(trial, "OUTPUT", Path(tmp) / "reference.json"),
        patch.object(trial, "run", run),
    ):
        trial.main(original)
        if json.loads(trial.OUTPUT.read_bytes()) != reference or len(results) != 2:
            raise ValueError("failed to reproduce reference")
    with OUTPUT.open("x") as handle:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "source": checksum(trial.OUTPUT),
                "evidence": proof,
                "results": results,
            },
            handle,
            indent=2,
            allow_nan=False,
        )
        handle.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
