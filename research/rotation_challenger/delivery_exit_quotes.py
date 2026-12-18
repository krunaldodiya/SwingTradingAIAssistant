"""Inspect exchange rows on failed full-exit dates. Never substitute a price."""

import hashlib
from collections import Counter


def classify(archive, symbol, verified):
    if archive is None:
        return "archive_missing"
    rows = [r for r in archive.rows if r.symbol == symbol]
    if symbol in archive.invalid_keys or any(
        r.isin in archive.invalid_keys for r in rows
    ):
        return "invalid_key"
    if not rows:
        return "no_symbol"
    if len(rows) != 1:
        return "multiple_rows"
    row = rows[0]
    if row.volume <= 0 or row.open <= 0:
        return "no_positive_volume_or_open"
    aligned = verified is not None and float(row.close) == float(verified)
    return row.series + ("_verified_mark" if aligned else "_other")


class Evidence:
    def __init__(self, provider):
        self.provider = provider
        self.counts = Counter()
        self.active = set()
        self.receipts = hashlib.sha256()

    def observe(self, rows, symbols, day, context):
        failed = {k for k, (result, _) in rows.items() if result != "exact"}
        if failed:
            archive = self.provider._read_cached_session(day)
            for company in sorted(failed, key=str):
                (symbol,) = symbols[company]
                stage = "retry" if company in self.active else "first"
                result, cause = rows[company]
                tag = classify(archive, symbol, context[5][9].get(day, {}).get(symbol))
                self.counts["/".join((stage, result, cause, tag))] += 1
                digest = archive.sha256 if archive is not None else "-"
                self.receipts.update(f"{day}|{symbol}|{digest}|{tag}\n".encode())
        self.active = failed
