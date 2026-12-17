import pytest
from industry_archive_audit import page_rows, verify
from industry_month_end import bind


def page():
    return [
        (28, 144, 50, "SAMPLE"),
        (230, 144, 255, "FINANCIAL"),
        (280, 144, 305, "SERVICES"),
        (410, 143, 447, "1,000.00"),
        (475, 143, 511, "1,000"),
        (554, 137, 568, "0.20"),
    ]


def test_wrapped_weight_with_industry():
    assert list(page_rows(page())) == [("SAMPLE", "FINANCIAL SERVICES", 1000, 0.2)]


@pytest.mark.parametrize("idx", [0, 1, 3, 4, 5])
def test_missing_field(idx):
    words = page()
    words.pop(idx)
    with pytest.raises(ValueError):
        list(page_rows(words))


def test_shifted_weight_or_roster_drift():
    words = page()
    words[-1] = (554, 122, 568, "0.20")
    with pytest.raises(ValueError, match="alignment"):
        list(page_rows(words))
    rows = [(str(i), "industry", 1000, 0.20) for i in range(500)]
    assert verify(rows) == 500000
    with pytest.raises(ValueError, match="roster"):
        verify([*rows, rows[-1]])
    with pytest.raises(ValueError, match="roster"):
        verify(rows, [])
    rows[0], rows[1] = ("0", "industry", 1000, 0.21), ("1", "industry", 1000, 0.19)
    with pytest.raises(ValueError, match="weights"):
        verify(rows)


def test_bind_excludes_multiple_tickers_for_same_id_and_missing_quotes():

    rows = [(name, "Banks", 100, 0.2) for name in "ABCD"]
    assert bind(rows, {"A": ("one", "EQ"), "B": ("one", "EQ"), "C": ("two", "EQ")}) == (
        {"two": ("Banks", 100)},
        300,
    )
