// node --test tests/frontend
import { test, describe } from "node:test";
import assert from "node:assert/strict";
import {
  SECTIONS, cardSize, configFromData, editorData, overviewOptions, profileOptions, roomOptions, visibleProfiles,
} from "../../custom_components/thermoplan/frontend/thermoplan-card-config.js";

const allShown = Object.fromEntries(SECTIONS.map((k) => [k, true]));

describe("overviewOptions", () => {
  test("defaults", () => {
    assert.deepEqual(overviewOptions({}), { title: "Thermoplan", showTitle: true, show: allShown, rooms: [], profiles: [], compact: true });
    assert.deepEqual(overviewOptions(undefined), overviewOptions({}));
  });
  test("an empty title or show_title false hides the title", () => {
    assert.equal(overviewOptions({ title: "" }).showTitle, false);
    assert.equal(overviewOptions({ title: "Heat", show_title: false }).showTitle, false);
    assert.equal(overviewOptions({ title: "Heat" }).title, "Heat");
  });
  test("only false hides a section; rooms must be a list", () => {
    const o = overviewOptions({ show_away: false, show_legend: null, show_reset: 0, rooms: "sensor.x" });
    assert.equal(o.show.away, false);
    assert.equal(o.show.legend, true);
    assert.equal(o.show.reset, true);
    assert.deepEqual(o.rooms, []);
    assert.deepEqual(overviewOptions({ rooms: ["sensor.a"] }).rooms, ["sensor.a"]);
  });
});

describe("card modes", () => {
  const shown = (config) => Object.entries(overviewOptions(config).show).filter(([, v]) => v).map(([k]) => k).join();
  test("profiles mode shows only the profiles, whatever the flags say", () => {
    assert.equal(shown({ mode: "profiles", show_away: true, show_season: true }), "profiles");
  });
  test("rooms mode never shows profiles, away or season", () => {
    assert.equal(shown({ mode: "rooms" }), "warnings,rooms,legend,reset");
    assert.equal(shown({ mode: "rooms", show_legend: false }), "warnings,rooms,reset");
  });
  test("full (default, also for unknown modes) shows every section not switched off", () => {
    assert.equal(shown({ mode: "bogus" }), SECTIONS.join());
    assert.equal(shown({ show_season: false, show_away: false }), "profiles,warnings,rooms,legend,reset");
  });
  test("profile filter keeps the select's order and drops unknown names", () => {
    assert.deepEqual(visibleProfiles(["Home", "Work", "Off"], []), ["Home", "Work", "Off"]);
    assert.deepEqual(visibleProfiles(["Home", "Work", "Off"], ["Off", "Gone", "Home"]), ["Home", "Off"]);
    assert.deepEqual(visibleProfiles(["Home"], undefined), ["Home"]);
  });
  test("card size follows the mode", () => {
    assert.equal(cardSize({ mode: "profiles" }, 5, 6), 2); // title + dropdown
    assert.equal(cardSize({ mode: "profiles", title: "" }, 5, 6), 1);
    assert.equal(cardSize({ mode: "rooms" }, 5, 6), 6);
    assert.equal(cardSize({}, 5, 6), 9); // title, dropdown, season strip, away row, 5 rooms
  });
});

describe("card editor config", () => {
  test("editorData fills every field", () => {
    assert.deepEqual(editorData({}), {
      mode: "full", title: "Thermoplan", show_title: true, rooms: [], profiles: [],
      show_profiles: true, show_away: true, show_season: true, show_warnings: true, show_rooms: true, show_legend: true, show_reset: true,
    });
    const d = editorData({ title: "", show_rooms: false, rooms: ["sensor.a"] });
    assert.equal(d.title, "");
    assert.equal(d.show_rooms, false);
    assert.deepEqual(d.rooms, ["sensor.a"]);
  });
  test("unchanged defaults write only the title", () => {
    const cfg = { type: "custom:thermoplan-card" };
    assert.deepEqual(configFromData(cfg, editorData(cfg)), { type: "custom:thermoplan-card", title: "Thermoplan" });
  });
  test("only false flags are written, true removes them again", () => {
    const cfg = { type: "custom:thermoplan-card", title: "T", show_away: false, show_title: false };
    const data = { ...editorData(cfg), show_away: true, show_title: true, show_legend: false };
    assert.deepEqual(configFromData(cfg, data), { type: "custom:thermoplan-card", title: "T", show_legend: false });
  });
  test("rooms only when some are picked; the list is copied", () => {
    const rooms = ["sensor.a", "sensor.b"];
    const out = configFromData({ rooms: ["sensor.old"] }, { ...editorData({}), rooms });
    assert.deepEqual(out.rooms, rooms);
    assert.notEqual(out.rooms, rooms);
    assert.equal("rooms" in configFromData({ rooms: ["sensor.old"] }, { ...editorData({}), rooms: [] }), false);
    assert.equal("rooms" in configFromData({ rooms: ["sensor.old"] }, { title: "x" }), false);
  });
  test("unknown keys survive, a missing title becomes empty, the input is not mutated", () => {
    const cfg = { type: "custom:thermoplan-card", grid_options: { columns: 6 }, show_reset: false };
    const out = configFromData(cfg, { show_reset: true });
    assert.deepEqual(out, { type: "custom:thermoplan-card", grid_options: { columns: 6 }, title: "" });
    assert.equal(cfg.show_reset, false);
  });
  test("mode is written unless it is full; profiles like rooms", () => {
    const out = configFromData({ mode: "rooms" }, { ...editorData({}), mode: "profiles", profiles: ["Off"] });
    assert.equal(out.mode, "profiles");
    assert.deepEqual(out.profiles, ["Off"]);
    const back = configFromData(out, { ...editorData(out), mode: "full", profiles: [] });
    assert.equal("mode" in back, false);
    assert.equal("profiles" in back, false);
  });
  test("round trip keeps the config", () => {
    const p = { type: "custom:thermoplan-card", mode: "profiles", title: "Heizprofil", profiles: ["Aus", "Spar"] };
    assert.deepEqual(configFromData(p, editorData(p)), p);
    const cfg = { type: "custom:thermoplan-card", title: "Heizung", show_warnings: false, rooms: ["sensor.b", "sensor.a"] };
    assert.deepEqual(configFromData(cfg, editorData(cfg)), cfg);
  });
});

describe("roomOptions", () => {
  test("discovered rooms first, then configured rooms that no longer exist", () => {
    const rooms = [{ entityId: "sensor.a", name: "Bad" }, { entityId: "sensor.b", name: "Küche" }];
    assert.deepEqual(roomOptions(rooms, ["sensor.b", "sensor.gone"]), [
      { value: "sensor.a", label: "Bad" }, { value: "sensor.b", label: "Küche" }, { value: "sensor.gone", label: "sensor.gone" },
    ]);
    assert.deepEqual(roomOptions([], undefined), []);
  });
  test("profile options include configured profiles that were removed", () => {
    assert.deepEqual(profileOptions(["Home"], ["Old"]), [{ value: "Home", label: "Home" }, { value: "Old", label: "Old" }]);
  });
});
