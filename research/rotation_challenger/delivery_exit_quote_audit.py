"""Read the synchronized replay at the close without changing reservations."""

import json
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_exit_quotes as quotes
import delivery_exit_runs as exits
import delivery_fill_bridge as bridge
import delivery_portfolio_view as portfolio


def compare(v, history, account, context, observer, counts, extra):
    observed = quotes.Evidence(
        v.research.NseBhavcopyProvider(
            storage_root=Path.home() / "SwingTradingAIAssistantData"
        )
    )
    original_outcomes = exits.outcomes

    def checked(plan, symbols, actual, history, day, context, clips):
        rows = original_outcomes(plan, symbols, actual, history, day, context, clips)
        observed.observe(rows, symbols, day, context)
        return rows

    with patch.object(exits, "outcomes", checked):
        result = exits.audit(history, account, context, observer.issuer, counts)
    baseline = json.loads(
        Path(__file__).with_name("delivery_exit_runs_v1.json").read_bytes()
    )
    if (
        dict(result) != baseline["results"][str(extra)]
        or sum(observed.counts.values())
        != counts["EXIT_unfilled"] + counts["EXIT_different"]
    ):
        raise ValueError("unmatched exits")
    return {
        "counts": observed.counts,
        "receipt_digest": observed.receipts.hexdigest(),
    }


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
            history[day] = bridge.freeze(states)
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
        reference = json.loads(
            Path(__file__).with_name("delivery_fill_bridge_v1.json").read_bytes()
        )
        counts = bridge.reconcile(history, account, context, observer.issuer)
        if dict(counts) != reference["results"][str(extra)] or reference[
            "bridge"
        ] != v.checksum(Path(bridge.__file__)):
            raise ValueError("fill discrepancy")
        results[extra] = compare(v, history, account, context, observer, counts, extra)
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
    with Path(__file__).with_name("delivery_exit_quotes_v1.json").open("x") as f:
        json.dump(
            {
                "results": results,
                "quotes": v.checksum(Path(quotes.__file__)),
                "runs": v.checksum(Path(exits.__file__)),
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
