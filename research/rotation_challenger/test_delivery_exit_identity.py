from types import SimpleNamespace as Row

from delivery_exit_identity import classify


def test_require_full_identity_and_prior_presence():
    row = Row(symbol="OLD", isin="INE012301010", volume=1, open=91, series="EQ")
    archive = Row(rows=[row], invalid_keys=set())
    series = Row(bars=[Row(session=2, open=91)], date_to_idx={2: 0})

    def check(day=2):
        return classify(archive, "NEW", row.isin, series, day)

    assert check() == ("alias/EQ/open_matches", "OLD")
    assert check(1) == ("unknown", None)
    assert check(3) == ("alias/EQ/no_replay_row", "OLD")
    assert classify(archive, "NEW", "INE012301028", series, 2) == ("missing_isin", None)
    row.open = 101
    assert check()[0] == "alias/EQ/open_differs"
    row.series = "BE"
    assert check()[0] == "alias/BE/open_differs"
    row.volume = 0
    assert check() == ("no_liquidity", None)
    archive.rows.append(row)
    assert check() == ("ambiguous", None)
    archive.invalid_keys.add(row.isin)
    assert check() == ("invalid", None)
