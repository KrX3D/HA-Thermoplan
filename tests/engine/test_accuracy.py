from datetime import datetime, timedelta

import pytest

from custom_components.thermoplan.engine.accuracy import EARLY, LATE, MISSED, ON_TIME, HeatUp, judge

DUE = datetime(2026, 12, 24, 7, 0)


def _run(lead=45, planned=40.0):
    return HeatUp(DUE - timedelta(minutes=lead), DUE, 21.0, planned, 18.0, 5.0)


@pytest.mark.parametrize(
    ("offset", "result"),
    [(-16, EARLY), (-15, ON_TIME), (0, ON_TIME), (10, ON_TIME), (11, LATE)],
)
def test_result_depends_on_when_the_room_is_warm(offset, result):
    run = _run()
    at = DUE + timedelta(minutes=offset)
    assert run.update(at - timedelta(minutes=1), 20.7) is None
    rated = judge(run.update(at, 20.8))  # 0.2 below the target counts as warm
    assert (rated["result"], rated["offset"], rated["actual"], rated["planned"]) == (result, offset, 45 + offset, 40)
    assert rated["left"] is None


def test_still_cold_after_two_hours_is_a_miss():
    run = _run()
    assert run.update(DUE + timedelta(minutes=119), 20.1) is None
    rated = judge(run.update(DUE + timedelta(minutes=120), None))
    assert rated["result"] == MISSED and rated["t_end"] == 20.1 and rated["actual"] is None


def test_short_interruption_is_ignored():
    run = _run()
    start = run.start
    assert run.update(start + timedelta(minutes=5), 18.2, "window open") is None
    assert run.update(start + timedelta(minutes=9), 18.2) is None
    assert run.update(start + timedelta(minutes=12), 18.2, "window open") is None
    assert run.dropped is None


def test_interrupted_heat_up_is_dropped_unless_it_was_late_already():
    run = _run()
    for minute in (5, 10):
        assert run.update(run.start + timedelta(minutes=minute), 18.2, "window open") is None
    assert run.dropped == "window open"

    run = _run()
    assert run.update(DUE + timedelta(minutes=30), 20.0, "override") is None
    assert judge(run.update(DUE + timedelta(minutes=35), 20.0, "override"))["result"] == MISSED


def test_too_little_time_is_reported():
    run = _run(lead=20, planned=40.0)
    rated = judge(run.update(DUE + timedelta(minutes=20), 21.0))
    assert rated["result"] == LATE and rated["left"] == 20 and rated["actual"] == rated["planned"] == 40
