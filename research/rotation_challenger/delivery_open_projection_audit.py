"""Read the synchronized replay at the close without changing reservations."""

import json
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_fill_bridge as bridge
import delivery_open_projection as carry
import delivery_portfolio_view as portfolio


def snapshot(states):
    return [
        dict(row, cash=state["cash"])
        for row, state in zip(bridge.freeze(states), states, strict=True)
    ]


def main(original):
    import delivery_weak_new_issuer_v3 as v  # noqa: PLC0415 - frozen engine

    observe = v.research.observe_delivery_capacity_close
    replay = v.replay
    results = {}
    source = v.OUTPUT

    def run(context, extra, observer):
        if observer is None or observer.enabled:
            return replay(context, extra, observer)
        history = {}
        tally = Counter()
        days = context[1][-1]

        def close(states, day, sleeve, callback):
            observe(states, day, sleeve, callback)
            history[day] = snapshot(states)
            if day == days[-1]:
                return
            if days[tally["sessions"]] != day:
                raise ValueError("nonsequential review")
            portfolio.count_close(states, lambda s: observer.issuer(day, s), tally)

        with patch.object(v.research, "observe_delivery_capacity_close", close):
            account = replay(context, extra, observer)
        if tally["sessions"] != len(days) - 1:
            raise ValueError("missing reviews")
        previous = json.loads(
            Path(__file__).with_name("delivery_portfolio_view_v1.json").read_bytes()
        )
        if dict(tally) != previous["results"][str(extra)]:
            raise ValueError("plan discrepancy")
        previous_fills = json.loads(
            Path(__file__).with_name("delivery_fill_bridge_v1.json").read_bytes()
        )
        if (
            dict(bridge.reconcile(history, account, context, observer.issuer))
            != previous_fills["results"][str(extra)]
        ):
            raise ValueError("fill bridge changed")
        results[extra] = carry.audit(history, account, context, extra)
        return account

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(v, "OUTPUT", Path(tmp) / "result.json"),
        patch.object(v, "replay", run),
    ):
        v.main(original)
        if json.loads(v.OUTPUT.read_bytes()) != json.loads(source.read_bytes()) or set(
            results
        ) != {0, 25}:
            raise ValueError("synchronized accounts changed")
    with Path(__file__).with_name("delivery_open_projection_v1.json").open("x") as f:
        json.dump(
            {
                "results": results,
                "carry": v.checksum(Path(carry.__file__)),
                "settlement": v.checksum(
                    Path(__file__).with_name("delivery_cash_carry.py")
                ),
                "runner": v.checksum(Path(__file__)),
                "bridge": v.checksum(Path(bridge.__file__)),
                "view": v.checksum(Path(portfolio.__file__)),
                "control": v.checksum(source),
            },
            f,
            indent=2,
        )
        f.write("\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
