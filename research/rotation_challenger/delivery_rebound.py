"""Use the same-industry comparison engine with a close-known rebound flag."""

import argparse
import json
from math import isfinite
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_peer_drawdown as peer
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_rebound_v1.json")
NATIVE = peer.select


def ema(values, n):
    result = [fmean(values[:n])]
    for v in values[n:]:
        result.append(result[-1] + 2 / (n + 1) * (v - result[-1]))
    return result


def signal(series, window):
    _, returns = peer.framework.signal_funnel.aligned_eq_returns(series, window)
    if not returns:
        return None
    end = series.date_to_idx[window[-1]]
    bars = series.bars[end - 60 : end + 1]
    previous, today = bars[-2:]
    for b in (previous, today):
        if (
            any(
                v is None or not isfinite(v) or v <= 0
                for v in (b.low, b.high, b.open, b.volume)
            )
            or not b.low <= min(b.open, b.close) <= max(b.open, b.close) <= b.high
        ):
            return None
    closes = [b.close for b in bars]
    fast = ema(closes, 20)
    slow = ema(closes, 50)
    return (
        fast[-2] > slow[-2]
        and fast[-2] > fast[-3]
        and closes[-3] > fast[-3]
        and previous.low <= fast[-2] <= previous.high
        and today.close > max(today.open, previous.high, fast[-1])
    )


def select(ranks, native, industries, scores):
    priority = {
        s: (not v, s not in native) if v is not None else None
        for s, v in scores.items()
    }
    return NATIVE(ranks, native, industries, priority)


def main(repo):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as d,
        patch.object(peer, "OUTPUT", Path(d) / "rebound.json"),
        patch.object(peer, "loss", signal),
        patch.object(peer, "select", select),
    ):
        peer.main(repo)
        result = json.loads(peer.OUTPUT.read_bytes())
    result["peer_engine"] = result.pop("runner")
    result["runner"] = checksum(Path(__file__))
    with OUTPUT.open("x") as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--original-repo", type=Path, required=True)
    main(p.parse_args().original_repo)
