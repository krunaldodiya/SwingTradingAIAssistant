"""Historical filing evidence and time-of-availability boundaries."""

import hashlib
import io
import json
import zipfile
from types import SimpleNamespace

import pytest

from swing_trading_ai_assistant.fundamentals import fetch


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def reviewed(tmp_path, monkeypatch):
    pdf = b"%PDF-1.4 fixture"
    pdf_dir = tmp_path / "historical_pdf_bridge"
    pdf_dir.mkdir()
    (pdf_dir / "INFY-2014.pdf").write_bytes(pdf)
    folder = tmp_path / "annual_pdf"
    folder.mkdir()
    url = "https://nsearchives.nseindia.in/annual_reports/INFY-2014.pdf"
    row = {"fileName": url, "toYr": 2014, "disseminationDateTime": "15-Jun-2014"}
    isin = "INE009A01021"
    claim = {
        "symbol": "INFY",
        "report_year": 2014,
        "url": url,
        "isin": isin,
        "identity_session": "2014-06-20",
        "identity_sha256": "a" * 64,
        "pages": {"audit": 1, "profit": 2, "equity": 3},
        "pdf_sha256": digest(pdf),
        "facts": [
            {
                "period_end": "2014-03-31",
                "parent_profit_inr": 12,
                "parent_equity_inr": 100,
                "borrowings_inr": 20,
            }
        ],
    }
    quote = SimpleNamespace(symbol="INFY", isin=isin, series="EQ")
    cached = SimpleNamespace(rows=[quote], invalid_keys=set(), sha256="a" * 64)
    monkeypatch.setattr(
        fetch.NseBhavcopyProvider, "_read_cached_session", lambda self, day: cached
    )

    def read(*, copies=1, status=200):
        raw = json.dumps({"data": [row] * copies})
        claim["list_response_sha256"] = digest(raw.encode())
        (folder / "INFY.json").write_text(
            json.dumps({"raw_response": raw, "status": status})
        )
        ledger = tmp_path / "claims.json"
        ledger.write_text(json.dumps({"documents": [claim]}))
        return fetch.retained_pdf_quality(ledger, tmp_path, tmp_path)

    return read, claim, row, quote


def test_later_of_filing_or_identity_controls_first_use(reviewed):
    read, claim, row, _ = reviewed
    (fact,) = read()["INFY"]
    assert fact.published.isoformat() == "2014-06-21T00:00:00+05:30"
    assert fact.debt_equity == 0.2
    claim["facts"][0]["borrowings_inr"] = None
    row["broadcast_dttm"] = "25-Jun-2014 09:30:00"
    (fact,) = read()["INFY"]
    assert fact.published.isoformat() == "2014-06-25T09:30:00+05:30"
    assert fact.debt_equity is None


@pytest.mark.parametrize(
    ("key", "value", "reason"),
    [
        ("symbol", "../INFY", "identity"),
        ("pdf_sha256", "x", "PDF digest"),
        ("identity_sha256", "x", "Bhavcopy"),
        ("url", "https://example.com/file.pdf", "unsupported"),
        ("verified_dissemination_ist", "2014-05-01", "publication time"),
        ("pages", {"audit": 0, "equity": 1, "profit": 1}, "pages"),
    ],
)
def test_claim_must_match_source(reviewed, key, value, reason):
    read, claim, _, _ = reviewed
    claim[key] = value
    with pytest.raises(ValueError, match=reason):
        read()


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("period_end", "2014-12-31"),
        ("period_end", "2012-03-31"),
        ("borrowings_inr", -1),
        ("parent_equity_inr", 0),
    ],
)
def test_impossible_claims_rejected(reviewed, key, value):
    read, claim, _, _ = reviewed
    claim["facts"][0][key] = value
    with pytest.raises(ValueError, match="values"):
        read()


def test_reject_missing_ambiguous_or_non_equity_sources(reviewed):
    read, _, row, quote = reviewed
    with pytest.raises(ValueError, match="ambiguous"):
        read(copies=2)
    with pytest.raises(ValueError, match="filing list"):
        read(status=404)
    quote.series = "BE"
    with pytest.raises(ValueError, match="Bhavcopy"):
        read()
    row.pop("disseminationDateTime")
    with pytest.raises(ValueError, match="source time"):
        read()


def bundle(files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for name, body in files.items():
            z.writestr(name, body)
    return data.getvalue()


def test_report_bundle_requires_a_single_dominant_pdf():
    pdf = b"%PDF" + b"a" * 80
    assert fetch._report_pdf(bundle({"letter.pdf": b"%PDF", "annual.PDF": pdf})) == (
        pdf,
        "annual.PDF",
    )
    for body in (
        b"PKbroken",
        b"html",
        bundle({"a.pdf": pdf, "b.pdf": pdf}),
        bundle({"empty.pdf": b""}),
        bundle({"a.pdf": b"html"}),
        bundle({"a.txt": pdf}),
        bundle({str(n): b"a" for n in range(21)}),
    ):
        with pytest.raises(fetch.FundamentalsFetchError):
            fetch._report_pdf(body)
