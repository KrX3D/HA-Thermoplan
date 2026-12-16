// node --test tests/frontend
import { test } from "node:test";
import assert from "node:assert/strict";
import { points, windowOpen } from "../../custom_components/thermoplan/frontend/thermoplan-history-logic.js";

const open = (a) => points([{ s: "22", a, lu: 1 }]).map(windowOpen)[0];

test("window handled by Better Thermostat counts as open although the reason stays schedule", () => {
  const rows = [
    { s: "22", a: { reason: "schedule", window_open: false }, lu: 1 },
    { s: "22", a: { reason: "schedule", window_open: true }, lu: 2 },
    { s: "22", a: { reason: "schedule", window_open: false }, lu: 3 },
  ];
  assert.deepEqual(points(rows).map(windowOpen), [false, true, false]);
});

test("window handled by Thermoplan, also in history without window_open", () => {
  assert.equal(open({ reason: "window" }), true);
  assert.equal(open({ reason: "window", window_open: true }), true);
});

test("no window information is not open", () => {
  assert.equal(open({ reason: "schedule" }), false);
  assert.equal(open({}), false);
});
