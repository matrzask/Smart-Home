from clock import Clock, hhmm_to_minutes
from rng import make_rngs


def test_day_type():
    assert Clock("2027-01-11T17:00:00", 1).day_type() == "weekday"   # poniedziałek
    assert Clock("2027-01-16T09:00:00", 1).day_type() == "weekend"   # sobota


def test_advance_crosses_midnight():
    c = Clock("2027-01-15T23:59:00", 1)   # piątek
    c.advance()
    assert c.tick == 1
    assert c.iso() == "2027-01-16T00:00:00"
    assert c.day_type() == "weekend"
    assert c.minute_of_day() == 0


def test_hhmm():
    assert hhmm_to_minutes("20:30") == 1230
    assert hhmm_to_minutes("24:00") == 1440


def test_speed_out_of_range_is_rejected():
    c = Clock("2027-01-11T17:00:00", 1)
    assert c.set_speed(4) is True
    assert c.real_seconds_per_tick(2.0) == 0.5
    for bad in (100, 0, -1, "4", None, True):
        assert c.set_speed(bad) is False
    assert c.speed_factor == 4.0   # poprzednie tempo bez zmian
    assert c.set_speed(0.1) is True and c.set_speed(20) is True


def test_rng_streams_repeatable_and_independent():
    a, b = make_rngs(1), make_rngs(1)
    assert [a["residents"].random() for _ in range(5)] == [b["residents"].random() for _ in range(5)]
    # losowania w jednym strumieniu nie przesuwają innego
    a["sensors"].random()
    assert a["weather"].random() == b["weather"].random()
    assert make_rngs(1)["weather"].random() != make_rngs(2)["weather"].random()
