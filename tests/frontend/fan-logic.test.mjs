// node --test tests/frontend
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  FAN_DEFAULTS, fanCapabilities, fanHints, fanPayload, minutesToTime, timeToMinutes,
} from "../../custom_components/thermoplan/frontend/thermoplan-fan-logic.js";

const fan = (supported_features, extra = {}) => ({ state: "off", attributes: { supported_features, ...extra } });

test("capabilities from supported_features", () => {
  assert.deepEqual(fanCapabilities(fan(1 | 4 | 8, { preset_modes: ["auto"], direction: "forward" })),
    { known: true, speed: true, direction: true, presets: ["auto"], current_direction: "forward" });
  assert.deepEqual(fanCapabilities(fan(49)), { known: true, speed: true, direction: false, presets: [], current_direction: null });
  assert.equal(fanCapabilities(undefined).known, false);
});

test("quiet hours as times", () => {
  assert.equal(minutesToTime(1320), "22:00");
  assert.equal(minutesToTime(425), "07:05");
  assert.equal(timeToMinutes("07:05"), 425);
  assert.equal(timeToMinutes("24:00"), null);
  assert.equal(timeToMinutes(""), null);
});

test("payload rounds numbers and falls back to defaults", () => {
  const p = fanPayload({ ...FAN_DEFAULTS, fan_enabled: true, fan_entity: "fan.x", fan_speed: "42.4", fan_on_minutes: "",
    fan_direction: "up", fan_min_target: "18.5", fan_preset: "" });
  assert.equal(p.fan_speed, 42);
  assert.equal(p.fan_on_minutes, 0);
  assert.equal(p.fan_direction, null);
  assert.equal(p.fan_min_target, 18.5);
  assert.equal(p.fan_preset, null);
  assert.equal(Object.keys(p).length, Object.keys(FAN_DEFAULTS).length);
});

test("hints for settings that will not work", () => {
  const caps = fanCapabilities(fan(1));
  const d = { ...FAN_DEFAULTS, fan_enabled: true, fan_entity: "fan.x" };
  assert.deepEqual(fanHints(d, caps), []);
  assert.deepEqual(fanHints({ ...d, fan_enabled: false, fan_entity: null }, caps), []);
  assert.deepEqual(fanHints({ ...d, fan_direction: "reverse" }, caps), ["fan_hint_no_direction"]);
  assert.deepEqual(fanHints({ ...d, fan_on_minutes: 30, fan_every_minutes: 30 }, caps), ["fan_hint_interval"]);
  assert.deepEqual(fanHints({ ...d, fan_quiet_enabled: true, fan_quiet_start: 60, fan_quiet_end: 60 }, caps), ["fan_hint_quiet"]);
  assert.deepEqual(fanHints({ ...d, fan_occupancy: true, occupancy_enabled: false }, caps), ["fan_hint_occupancy"]);
  assert.deepEqual(fanHints({ ...d, fan_boost_enabled: true }, caps, { learningOn: false }), ["fan_hint_boost"]);
  assert.deepEqual(fanHints({ ...d, fan_preset: "turbo" }, caps), ["fan_hint_preset"]);
  assert.deepEqual(fanHints(d, fanCapabilities(fan(48))), ["fan_hint_no_speed"]);
  assert.deepEqual(fanHints({ ...d, fan_entity: null }, fanCapabilities(undefined)), ["fan_hint_entity"]);
});
