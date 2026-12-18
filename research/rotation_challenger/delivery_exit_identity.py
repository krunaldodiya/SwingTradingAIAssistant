"""Resolve delayed requests by full security identity rather than issuer prefix."""

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_exit_quote_audit as runner
import delivery_exit_quotes as quotes


def classify(archive, name, isin, series, day):
    if not isin or series is None or not series.bars or series.bars[0].session > day:
        return "unknown", None
    if archive is None or isin in archive.invalid_keys or name in archive.invalid_keys:
        return "invalid", None
    hits = [r for r in archive.rows if r.isin == isin]
    if not hits:
        return "missing_isin", None
    if len(hits) != 1 or hits[0].symbol in archive.invalid_keys:
        return "ambiguous", None
    item = hits[0]
    if item.open <= 0 or item.volume <= 0:
        return "no_liquidity", None
    kind = "same" if item.symbol == name else "alias"
    index = series.date_to_idx.get(day)
    if index is None:
        match = "no_replay_row"
    elif float(item.open) == float(series.bars[index].open):
        match = "open_matches"
    else:
        match = "open_differs"
    return "/".join((kind, item.series, match)), item.symbol


class Identity(quotes.Evidence):
    def __init__(self, provider):
        super().__init__(provider)
        self.detail = Counter()
        self.pairs = set()
        self.dates = set()

    def observe(self, rows, symbols, day, context):
        previous = self.active
        super().observe(rows, symbols, day, context)
        if not self.active:
            return
        archive = self.provider._read_cached_session(day)
        for company in self.active:
            (symbol,) = symbols[company]
            isin = context[8].get(symbol)
            if not isin or isin[3:7] != company:
                raise ValueError("inconsistent issuer")
            label, exchange = classify(
                archive, symbol, isin, context[1][0].get(symbol), day
            )
            stage = "retry" if company in previous else "first"
            self.detail["/".join((stage, *rows[company], label))] += 1
            if exchange and exchange != symbol:
                self.pairs.add((symbol, exchange))
                self.dates.add(str(day))


def main(original):
    expected = json.loads(
        Path(__file__).with_name("delivery_exit_quotes_v1.json").read_bytes()
    )
    result = {}

    def compare(v, history, account, context, observer, counts, extra):
        evidence = Identity(
            v.research.NseBhavcopyProvider(
                storage_root=Path.home() / "SwingTradingAIAssistantData"
            )
        )
        with patch.object(quotes, "Evidence", return_value=evidence):
            check = prior(v, history, account, context, observer, counts, extra)
        if check != expected["results"][str(extra)] or sum(
            evidence.detail.values()
        ) != sum(check["counts"].values()):
            raise ValueError("quote baseline drift")
        result[str(extra)] = {
            "counts": dict(sorted(evidence.detail.items())),
            "alias_pairs": sorted(evidence.pairs),
            "alias_dates": len(evidence.dates),
        }
        return check

    prior = runner.compare
    with TemporaryDirectory(
        dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
    ) as tmp:
        base = Path(tmp)
        for name in (
            "delivery_exit_runs_v1.json",
            "delivery_portfolio_view_v1.json",
            "delivery_fill_bridge_v1.json",
        ):
            (base / name).write_bytes(Path(__file__).with_name(name).read_bytes())
        source = Path(runner.__file__)
        frozen = base / source.name
        frozen.write_bytes(source.read_bytes())
        with (
            patch.object(runner, "compare", compare),
            patch.object(runner, "__file__", str(frozen)),
        ):
            runner.main(original)
        if json.loads((base / "delivery_exit_quotes_v1.json").read_bytes()) != expected:
            raise ValueError("runner changed")
    with Path(__file__).with_name("delivery_exit_identity_v1.json").open("x") as f:
        json.dump(
            {
                "results": result,
                "runner": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            },
            f,
            indent=2,
        )
        f.write("\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
