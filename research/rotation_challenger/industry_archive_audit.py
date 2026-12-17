"""Offline month-end composition checks. Never assign a publication date."""

import hashlib
import json
import re
import subprocess
from collections import Counter
from datetime import datetime
from html import unescape
from pathlib import Path
from shutil import which

import portfolio_research as research

ROOT = (
    Path.home()
    / "SwingTradingAIAssistantData"
    / "universe_snapshots"
    / "official-nifty500-monthly"
)


def page_rows(words):
    """Use numeric column right edges as independent row anchors."""
    closes = sorted(
        (y, s)
        for x, y, end, s in words
        if abs(end - 447) < 1 and re.fullmatch(r"[\d,]+\.\d+", s)
    )
    caps = sorted(
        (y, s)
        for x, y, end, s in words
        if abs(end - 511) < 1 and re.fullmatch(r"[\d,]+", s)
    )
    weights = sorted(
        (y, s)
        for x, y, end, s in words
        if abs(end - 568) < 1 and re.fullmatch(r"\d+\.\d\d", s)
    )
    symbols = sorted(
        (y, s)
        for x, y, end, s in words
        if abs(x - 28) < 1 and re.fullmatch(r"[A-Z0-9][A-Z0-9.&_-]{0,39}", s)
    )
    if not closes or len({len(z) for z in (closes, caps, weights, symbols)}) != 1:
        raise ValueError("column counts")
    for (y, _), (cy, cap), (wy, weight), (sy, symbol) in zip(
        closes, caps, weights, symbols, strict=True
    ):
        if max(abs(cy - y), abs(wy - y), abs(sy - y)) > 8:
            raise ValueError("row alignment")
        industry = sorted(
            (yy, x, s) for x, yy, end, s in words if 229 <= x < 385 and abs(yy - y) <= 8
        )
        if not industry or abs(industry[0][1] - 230) > 1:
            raise ValueError("industry alignment")
        yield (
            symbol,
            " ".join(w[2] for w in industry),
            int(cap.replace(",", "")),
            float(weight),
        )


def verify(rows, symbols=None):
    keys = {s for s, *_ in rows}
    if (
        not 495 <= len(rows) <= 510
        or len(keys) != len(rows)
        or (symbols is not None and sorted(keys) != symbols)
    ):
        raise ValueError("roster")
    cap = sum(r[2] for r in rows)
    if cap <= 0 or any(abs(c * 100 / cap - w) > 0.0051 for _, _, c, w in rows):
        raise ValueError("weights")
    return cap


def extract(path):
    record = json.loads(path.read_bytes())
    digest = record["pdf_sha256"]
    if (
        not re.fullmatch("[a-f0-9]{64}", digest)
        or record["month"] != path.stem
        or not record["source"].startswith("https://www.niftyindices.com/")
    ):
        raise ValueError("source")
    pdf = path.parent / (digest + ".pdf")
    if (
        pdf.is_symlink()
        or not pdf.is_file()
        or not 0 < pdf.stat().st_size <= research.MEMBER_REPORT_MAX
    ):
        raise ValueError("missing file")
    content = pdf.read_bytes()
    if hashlib.sha256(content).hexdigest() != digest:
        raise ValueError("digest")
    parser = which("pdftotext")
    if not parser:
        raise OSError("pdftotext required")
    data = subprocess.run(  # noqa: S603 - verified PDF bytes, fixed system parser arguments
        [parser, "-bbox", "-", "-"],
        input=content,
        capture_output=True,
        check=True,
        timeout=20,
    ).stdout.decode()
    rows = []
    dates = set()
    for page in re.findall(r"<page [^>]+>(.*?)</page>", data, re.S):
        words = [
            (float(x), float(y), float(end), unescape(s))
            for x, y, end, s in re.findall(
                r'<word xMin="([.0-9]+)" yMin="([.0-9]+)" xMax="([.0-9]+)"[^>]*>(.*?)</word>',
                page,
            )
        ]
        title = " ".join(s for _, y, _, s in words if y < 100)
        match = re.search(
            r"Constituents of (?:CNX|Nifty) 500 (\w+ \d+, \d{4})", title, re.I
        )
        if not match:
            raise ValueError("header")
        dates.add(datetime.strptime(match[1], "%B %d, %Y").date().isoformat())
        rows.extend(page_rows(words))
    if (
        len(dates) != 1
        or not next(iter(dates)).startswith(path.stem + "-")
        or record.get("report_as_of", next(iter(dates))) not in dates
    ):
        raise ValueError("date")
    cap = verify(rows, record.get("symbols"))
    sectors = Counter()
    for _, label, value, _ in rows:
        sectors[label] += value
    return {
        "as_of": dates.pop(),
        "count": len(rows),
        "industries": len(sectors),
        "top_ten_pct": 100 * sum(sorted(r[2] for r in rows)[-10:]) / cap,
        "largest_industry": sectors.most_common(1)[0][0],
        "largest_industry_pct": 100 * max(sectors.values()) / cap,
        "pdf_sha256": digest,
        "row_digest": research.paper_digest(rows),
    }, rows


def audit():
    out = {}
    for path in sorted(ROOT.glob("????-??.json")):
        if not "2014-12" <= path.stem <= "2026-11":
            continue
        if path.is_symlink():
            raise ValueError("source link")
        if "pdf_sha256" not in json.loads(path.read_bytes()):
            out[path.stem] = {"gap": "no report"}
            continue
        try:
            out[path.stem] = extract(path)[0]
        except ValueError as exc:
            out[path.stem] = {"gap": str(exc)}
    if set(out) != {
        f"{m // 12}-{m % 12 + 1:02d}" for m in range(2014 * 12 + 11, 2026 * 12 + 11)
    }:
        raise ValueError("monthly inventory incomplete")
    return out


if __name__ == "__main__":
    from delivery_small_add_study import stable_json

    reports = audit()
    print(Counter(row.get("gap", "verified") for row in reports.values()))
    stable_json(
        Path(__file__).with_name("industry_archive_audit_v1.json"),
        {
            "use": "retrospective_only",
            "publication_dates_verified": False,
            "extractor_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "months": reports,
        },
    )
