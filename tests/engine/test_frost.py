"""Frost protection: when a room counts as too cold."""

from datetime import datetime, timedelta

from custom_components.thermoplan.engine.frost import FrostGuard

T0 = datetime(2026, 1, 10, 3, 0)


def _run(guard, *steps, can_heat=True):
    """Feed (minute, reading) pairs; returns the last result."""
    for minute, reading in steps:
        result = guard.update(T0 + timedelta(minutes=minute), reading, 10.0, can_heat=can_heat)
    return result


def test_starts_only_after_ten_minutes_below():
    guard = FrostGuard()
    assert not _run(guard, (0, 9.0), (9, 9.0))
    assert _run(guard, (10, 9.0))


def test_a_short_dip_or_a_gap_restarts_the_clock():
    assert not _run(FrostGuard(), (0, 9.0), (5, 10.0), (6, 9.0), (15, 9.0))
    assert not _run(FrostGuard(), (0, 9.0), (5, None), (6, 9.0), (15, 9.0))


def test_runs_at_least_thirty_minutes_and_half_a_degree_above():
    guard = FrostGuard()
    assert _run(guard, (0, 9.0), (10, 9.0), (20, 12.0), (39, 12.0))  # heating since minute 10
    assert _run(guard, (40, 10.4))
    assert not _run(guard, (41, 10.5))


def test_no_minimum_run_when_it_could_not_heat():
    assert not _run(FrostGuard(), (0, 9.0), (10, 9.0), (12, 10.5), can_heat=False)


def test_keeps_its_state_without_a_reading():
    guard = FrostGuard()
    assert _run(guard, (0, 9.0), (10, 9.0), (60, None))
    assert guard.reading == 9.0


def test_reported_for_twelve_hours_after_the_last_cold_reading():
    guard = FrostGuard()
    assert not guard.report(T0)
    _run(guard, (0, 9.0), (10, 9.0), (60, 11.0))
    assert not guard.active
    assert guard.report(T0 + timedelta(hours=12))
    assert not guard.report(T0 + timedelta(hours=12, minutes=10))
