from datetime import date, timedelta

from selective_study import confirmation


def test_confirmation_uses_only_review_date_and_fails_closed():
    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(25)]
    med = {d: 1.0 for d in days}
    cross = (days, med, {}, {}, {d: 55 for d in days})
    assert not confirmation(cross, days[18])
    assert confirmation(cross, days[19])
    med[days[24]] = -100
    assert confirmation(cross, days[19])
    for day in days[5:11]:
        med[day] = -3
    assert not confirmation(cross, days[19])
    med[days[5]] = None
    assert not confirmation(cross, days[19])
