import pytest

from custom_components.thermoplan.engine.household import household_state


@pytest.mark.parametrize(
    ("states", "expected", "unknown"),
    [
        ([], "unknown", []),
        # one person: the state as it is
        (["home"], "home", []),
        (["Work"], "Work", []),
        (["unavailable"], "unavailable", ["p0"]),
        ([None], "unknown", ["p0"]),
        # several
        (["home", "not_home"], "home", []),
        (["home", None], "home", ["p1"]),
        (["not_home", "not_home"], "not_home", []),
        (["Work", "work"], "Work", []),
        (["Work", "not_home"], "not_home", []),
        (["Work", "Gym"], "not_home", []),
        (["not_home", "unknown"], "unknown", ["p1"]),
        (["unavailable", "Work", None], "unknown", ["p0", "p2"]),
        (["unavailable", "unavailable"], "unknown", ["p0", "p1"]),
    ],
)
def test_household_state(states, expected, unknown):
    assert household_state({f"p{i}": s for i, s in enumerate(states)}) == (expected, unknown)
