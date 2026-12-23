// node --test tests/frontend
import { test } from "node:test";
import assert from "node:assert/strict";
import { householdStates } from "../../custom_components/thermoplan/frontend/thermoplan-presence-logic.js";

const T = (key) => ({ household_home: "Someone home", household_not_home: "Everyone away", household_everyone: "Everyone" })[key];
const states = [["home", "home"], ["not_home", "away"], ["Work", "Work"]];

test("nobody or one person keeps the plain labels", () => {
  assert.deepEqual(householdStates(states, 0, T), states);
  assert.deepEqual(householdStates(states, 1, T), states);
});

test("several persons get household labels, the values stay", () => {
  assert.deepEqual(householdStates(states, 2, T),
    [["home", "Someone home"], ["not_home", "Everyone away"], ["Work", "Everyone: Work"]]);
});
