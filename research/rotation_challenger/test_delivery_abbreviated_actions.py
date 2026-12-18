from types import SimpleNamespace

import delivery_abbreviated_actions as audit
import pytest


def notice(text):
    return {
        "symbol": "ABC",
        "isin": "INE123A01010",
        "subject": text,
        "exDate": "04-Jan-2017",
        "recDate": "05-Jan-2017",
    }


def test_short_form_requires_complete_integer_terms_and_consensus():
    row = notice(" Fv Splt Frm Rs 10 To Re 1")
    assert audit.agreed({"a": [row, row], "b": [row]})[0] == [
        ("ABC", "INE123A01010", "04-Jan-2017", "05-Jan-2017", 10)
    ]
    for bad in [
        [],
        [notice("Fv Splt Frm Rs 10 To Rs 2")],
        [notice("Fv Splt Frm Rs 10 To Re 1 & merger")],
    ]:
        with pytest.raises(ValueError, match="conflict"):
            audit.agreed({"a": [row], "b": bad})
    for text in (
        "Spl Div",
        "Buyback of Bonds",
        "Fv Splt Frm Rs 5 To Rs 2",
        "Fv Splt Frm Rs 10 To Re 1 and bonus",
        "Fv Splt Frm Rs 1 To Rs 10",
    ):
        assert audit.factor(text) is None


def test_mismatched_notice_stays_unresolved_and_non_eq_excluded():
    sessions = [audit.date(2017, 1, d) for d in (3, 4, 5)]

    def archive(day):
        eq = SimpleNamespace(
            symbol="ABC",
            series="EQ",
            isin="INE123A01010" if day.day < 5 else "INE123A01028",
            close=50,
        )
        return SimpleNamespace(
            rows=[eq, SimpleNamespace(series="P2")],
            invalid_keys=set(),
            sha256="receipt",
        )

    provider = SimpleNamespace(_read_cached_session=archive)
    event = ("ABC", "INE123A01028", "04-Jan-2017", "05-Jan-2017", 10)
    assert audit.diagnose(event, provider, sessions)["status"] == "identity_review"
    assert (
        audit.diagnose(("ABC", "INE123A01010", *event[2:]), provider, sessions)[
            "status"
        ]
        == "candidate"
    )
    with pytest.raises(ValueError, match="session gap"):
        audit.diagnose(event, provider, sessions[1:])
