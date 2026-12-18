from types import SimpleNamespace as Row

from delivery_exit_quotes import Evidence, classify


def test_distinguish_traded_series_and_ambiguous_rows():
    price = Row(symbol="A", isin="I", volume=20, open=8, close=9, series="BE")
    archive = Row(rows=[price], invalid_keys=set())
    assert classify(archive, "A", 9) == "BE_verified_mark"
    assert classify(archive, "A", 10) == "BE_other"
    assert classify(archive, "B", 9) == "no_symbol"
    assert classify(None, "B", 9) == "archive_missing"
    price.volume = 0
    assert classify(archive, "A", 9) == "no_positive_volume_or_open"
    archive.rows.append(price)
    assert classify(archive, "A", 9) == "multiple_rows"
    archive.invalid_keys.add("I")
    assert classify(archive, "A", 9) == "invalid_key"


def test_interruption_and_completion_reset_failed_state():
    dates = []
    ev = Evidence(Row(_read_cached_session=dates.append))
    context = {5: {9: {}}}
    for day, result in enumerate(
        ["unfilled", "different", "exact", "unfilled", None, "unfilled"]
    ):
        rows = {"I": (result, "reason")} if result else {}
        ev.observe(rows, {"I": {"A"}}, day, context)
    assert dates == [0, 1, 3, 5]
    assert ev.counts == {
        "first/unfilled/reason/archive_missing": 3,
        "retry/different/reason/archive_missing": 1,
    }
