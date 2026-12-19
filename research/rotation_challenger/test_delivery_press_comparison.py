import io
from types import SimpleNamespace
from zipfile import ZipFile

import delivery_press_comparison as p
import pytest

DAY = p.DAYS[-1]
NAME = "bc18122026.csv"


def archive(name=NAME, body=None, other=False):
    raw = io.BytesIO()
    with ZipFile(raw, "w") as z:
        z.writestr(
            name,
            body
            if body is not None
            else p.HEADER + "\nEQ,A,Issuer,,,,2026-12-18,,,Dividend\n",
        )
        if other:
            z.writestr(name.upper(), "")
    return raw.getvalue()


def test_term_multiset_does_not_conflate_other_series_or_dates():
    x = ("EQ", "A", DAY, "X")
    y = ("EQ", "A", DAY, "Y")
    missing = ("EQ", "B", DAY, "X")
    old = [
        x,
        x,
        ("BE", "B", DAY, "X"),
        ("EQ", "B", None, "X"),
        ("EQ", "B", p.DAYS[0], "X"),
    ]
    counts = p.comparison(old, [x, y, missing], DAY)
    assert counts == {
        "prior_symbols": 1,
        "same_day_symbols": 2,
        "shared_symbols": 1,
        "prior_only_symbols": 0,
        "same_day_only_symbols": 1,
        "shared_terms": 1,
        "prior_only_terms": 1,
        "same_day_only_terms": 2,
    }


@pytest.mark.parametrize(
    "kw",
    [
        {"name": "bc17122026.csv"},
        {"other": True},
        {"body": p.HEADER},
        {"body": "bad"},
        {"body": p.HEADER + "\nEQ,a"},
    ],
)
def test_bad_source(kw):
    with pytest.raises(ValueError):
        p.parse(archive(**kw), DAY)


def test_response_and_cached_snapshot(tmp_path):
    response = SimpleNamespace(
        status_code=200, request_url=p.url(DAY), response_url="other", body=archive()
    )
    client = SimpleNamespace(get=lambda *_: response)
    with pytest.raises(ValueError):
        p.fetch(tmp_path, DAY, client)
    assert not list(tmp_path.iterdir())
    response.response_url = response.request_url
    rows, proof = p.fetch(tmp_path, DAY, client)
    assert rows == [("EQ", "A", DAY, "Dividend")]
    assert proof["archive_sha256"] == p.digest(response.body)
    assert p.fetch(tmp_path, DAY, None) == (rows, proof)


def test_no_absence_or_unrelated_row_can_clear(monkeypatch):
    monkeypatch.setattr(
        p.audit,
        "audit",
        lambda *_: {
            "reconstructed_evening_checks": {"rows": [{"symbol": "A"}]},
            "verified_closes": 1,
            "shortlisted": 1,
            "watchlist_receipt_digest": "test",
        },
    )
    for rows in (
        [],
        [("BE", "A", None, "Y")],
        [("EQ", "A", p.date(2026, 12, 21), "X")],
    ):
        summary = p.shortlist(None, DAY, rows)
        assert summary["coverage_proven"] is False
        assert summary["candidate_undated_rows"] + summary[
            "candidate_rows_any_series"
        ] == len(rows)
