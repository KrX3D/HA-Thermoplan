import json
from datetime import date, timedelta

import pytest

from custom_components.thermoplan.backup import BackupInvalid, build_export, forget_rooms, merge_history, plan_restore
from custom_components.thermoplan.engine.schedule import Block, Schedule
from custom_components.thermoplan.model import MAX_STATS_DAYS, PresenceRule, Settings, State, StoreData

ROOMS = [
    {"id": "r1", "name": "Bad", "data": {"climate_entity": "climate.bad"}},
    {"id": "r2", "name": "Kueche", "data": {"climate_entity": "climate.kueche", "off_mode": "fixed"}},
]


def _data() -> StoreData:
    return StoreData(
        profiles=["Home", "Off"],
        schedules={"day": Schedule("day", {0: (Block(420, 1320, 21.0),)}, 17.0)},
        room_plans={"r1": {"Home": "day"}, "r2": {"Home": "day"}},
        settings=Settings(away_profile="Off", presence_rules=[PresenceRule("not_home", "Off")]),
        state=State(active_profile="Home"),
        learning={"r1": {"samples": [1]}},
        stats={"r1": {"2026-11-01": 30.0}},
    )


def _export() -> dict:
    # through JSON like a downloaded file
    return json.loads(json.dumps(build_export(_data(), ROOMS, "2026-11-13T10:00:00+01:00")))


def test_export_contains_config_but_not_learning():
    out = _export()
    assert out["format"] == "thermoplan" and out["version"] == 1
    assert out["profiles"] == ["Home", "Off"]
    assert out["active_profile"] == "Home"
    assert out["schedules"]["day"]["days"]["0"] == [[420, 1320, 21.0]]
    assert out["settings"]["presence_rules"][0]["profile"] == "Off"
    assert out["rooms"][1] == {"id": "r2", "name": "Kueche", "data": ROOMS[1]["data"], "plan": {"Home": "day"}}
    assert not {"learning", "samples", "stats", "state"} & (set(out) | set(out["rooms"][0]))


def test_restore_same_instance_matches_by_id():
    plan = plan_restore(_export(), ROOMS, {})
    assert [r.target_id for r in plan.rooms] == ["r1", "r2"]
    assert plan.schedules["day"].days[0][0] == Block(420, 1320, 21.0)
    assert plan.settings.away_profile == "Off"
    assert plan.active_profile == "Home"
    assert not plan.remove and not plan.keep and not plan.warnings


def test_restore_other_instance_matches_by_thermostat_or_creates():
    existing = [{"id": "x9", "name": "Badezimmer", "data": {"climate_entity": "climate.bad"}}]
    plan = plan_restore(_export(), existing, {})
    assert [r.target_id for r in plan.rooms] == ["x9", None]
    report = plan.report({"x9": "Badezimmer"}, dry_run=True)
    assert report["rooms_updated"] == ["Bad"] and report["rooms_created"] == ["Kueche"]


def test_rooms_not_in_file_are_kept_or_removed():
    existing = [*ROOMS, {"id": "r3", "name": "WC", "data": {"climate_entity": "climate.wc"}}]
    plans = {"r3": {"Home": "day", "Gone": "day", "Off": "missing"}}
    kept = plan_restore(_export(), existing, plans)
    assert kept.keep == {"r3": {"Home": "day"}} and kept.remove == []
    removed = plan_restore(_export(), existing, plans, remove_missing=True)
    assert removed.remove == ["r3"] and removed.keep == {}


def test_unknown_references_become_warnings():
    out = _export()
    out["profiles"] = ["Home"]
    plan = plan_restore(out, ROOMS, {})
    assert plan.settings.away_profile is None
    assert plan.settings.presence_rules == []
    assert len(plan.warnings) == 2


def test_plan_entry_with_unknown_schedule_is_skipped():
    out = _export()
    out["rooms"][0]["plan"]["Off"] = "nope"
    plan = plan_restore(out, ROOMS, {})
    assert plan.rooms[0].plan == {"Home": "day"}
    assert "nope" in plan.warnings[0]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda o: o.update(format="other"), "not a Thermoplan export"),
        (lambda o: o.update(version=99), "Unsupported export version"),
        (lambda o: o.update(profiles=["A", "A"]), "unique"),
        (lambda o: o["schedules"]["day"]["days"].update({"0": [[0, 600, 20], [500, 700, 18]]}), "Schedule 'day'"),
        (lambda o: o["rooms"].append({"name": "x"}), "malformed"),
    ],
)
def test_invalid_files_are_rejected(change, message):
    out = _export()
    change(out)
    with pytest.raises(BackupInvalid, match=message):
        plan_restore(out, ROOMS, {})


def test_room_validation_error_names_the_room():
    def strict(data):
        raise ValueError("bad entity")

    with pytest.raises(BackupInvalid, match="Room 'Bad': bad entity"):
        plan_restore(_export(), ROOMS, {}, validate_room=strict)


def _sample(at: str, **changes) -> dict:
    return {"kind": "heat", "minutes": 60.0, "delta": 1.2, "t_avg": 20.0, "t_out": None, "rate": 0.02, "at": at, **changes}


def _history_export(samples, stats) -> dict:
    data = _data()
    data.learning = {"r1": {"samples": samples}}
    data.stats = {"r1": stats}
    return json.loads(json.dumps(build_export(data, ROOMS, "2026-11-13T10:00:00+01:00", include_history=True)))


def test_history_moves_to_another_instance():
    samples, stats = [_sample("2026-11-01T08:00:00")], {"2026-11-01": 30.0, "2026-11-02": 45.5}
    plan = plan_restore(_history_export(samples, stats), [], {})
    assert not plan.warnings
    assert plan.report({}, True)["history"] == [{"room": "Bad", "samples": 1, "days": 2}]
    new = StoreData()
    for room_id, room in zip(("n1", "n2"), plan.rooms, strict=True):
        merge_history(new, room_id, room)
    assert new.learning == {"n1": {"samples": samples}}
    assert new.stats == {"n1": stats}


def test_history_is_merged_with_what_is_there():
    old = [_sample(f"2026-10-{d:02}T08:00:00") for d in range(1, 31)]
    plan = plan_restore(_history_export(old, {"2026-10-30": 10.0, "2026-10-29": 50.0}), ROOMS, {})
    data = StoreData(
        learning={"r1": {"samples": [*old[-5:], *(_sample(f"2026-11-{d:02}T08:00:00") for d in range(1, 21))]}},
        stats={"r1": {"2026-10-30": 90.0, "2026-10-31": 5.0}},
    )
    merge_history(data, "r1", plan.rooms[0])
    ends = [s["at"] for s in data.learning["r1"]["samples"]]
    assert len(ends) == len(set(ends)) == 40 and ends == sorted(ends)
    assert ends[0] == "2026-10-11T08:00:00" and ends[-1] == "2026-11-20T08:00:00"
    assert data.stats["r1"] == {"2026-10-29": 50.0, "2026-10-30": 90.0, "2026-10-31": 5.0}


def test_restored_cool_downs_do_not_push_out_the_heat_ups():
    heat = [_sample(f"2026-03-{d:02}T08:00:00") for d in range(1, 4)]
    summer = [_sample(f"2026-07-{d:02}T{h:02}:00:00", kind="idle", delta=-1.2, rate=-0.02) for d in range(1, 26) for h in (2, 5)]
    data = StoreData(learning={"r1": {"samples": heat}})
    merge_history(data, "r1", plan_restore(_history_export(summer, {}), ROOMS, {}).rooms[0])
    assert data.learning["r1"]["samples"] == [*heat, *summer[-40:]]


def test_merged_stats_are_capped():
    days = {(date(2020, 1, 1) + timedelta(days=i)).isoformat(): 1.0 for i in range(MAX_STATS_DAYS + 5)}
    data = StoreData()
    merge_history(data, "r1", plan_restore(_history_export([], days), ROOMS, {}).rooms[0])
    assert list(data.stats["r1"]) == list(days)[5:]


def test_file_without_history_changes_none():
    data = _data()
    merge_history(data, "r1", plan_restore(_export(), ROOMS, {}).rooms[0])
    assert data == _data()


def test_invalid_history_entries_are_skipped():
    out = _history_export([], {})
    good = _sample("2026-11-01T08:00:00", t_out=5.0)
    out["rooms"][0]["samples"] = [
        good, 1, {"kind": "heat"}, _sample("yesterday"), _sample(good["at"], kind="x"), _sample(good["at"], rate="nan"),
        _sample(5),
    ]
    out["rooms"][0]["stats"] = {"2026-11-01": 30, "2026-13-01": 1, "20261101": 1, "2026-11-02": -1, "2026-11-03": "x",
                                "2026-11-04": 9999, "2026-11-05": None}
    out["rooms"][1]["samples"] = "x"
    out["rooms"][1]["stats"] = []
    plan = plan_restore(out, ROOMS, {})
    assert plan.rooms[0].samples == [good] and plan.rooms[0].stats == {"2026-11-01": 30.0}
    assert plan.rooms[1].samples == [] and plan.rooms[1].stats == {}
    assert len(plan.warnings) == 4 and "6 invalid learned" in plan.warnings[0]


def test_forget_rooms_drops_only_unknown_rooms():
    data = StoreData(learning={"r1": {"samples": []}, "gone": {"samples": []}}, stats={"r1": {}, "gone": {}})
    forget_rooms(data, ["r1", "r2"])
    assert list(data.learning) == ["r1"] and list(data.stats) == ["r1"]


def test_restore_persons_from_new_and_old_files():
    config = _export()
    config["settings"]["person_entities"] = ["person.a", "person.b"]
    assert plan_restore(config, ROOMS, {}).settings.person_entities == ["person.a", "person.b"]
    del config["settings"]["person_entities"]
    config["settings"]["person_entity"] = "person.a"
    assert plan_restore(config, ROOMS, {}).settings.person_entities == ["person.a"]


def test_restored_history_keeps_the_preheating_results():
    plan = plan_restore(_history_export([_sample("2026-10-01T08:00:00")], {}), ROOMS, {})
    data = StoreData(learning={"r1": {"samples": [], "heatups": [{"due": "x"}]}})
    merge_history(data, "r1", plan.rooms[0])
    assert data.learning["r1"]["heatups"] == [{"due": "x"}] and len(data.learning["r1"]["samples"]) == 1
