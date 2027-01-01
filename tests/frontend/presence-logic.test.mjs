// node --test tests/frontend
import { test } from "node:test";
import assert from "node:assert/strict";
import { householdStates, removeProfileQuestion } from "../../custom_components/thermoplan/frontend/thermoplan-presence-logic.js";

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

const texts = {
  rule_from: "from", rule_to: "to", rule_any: "any state", state_home: "home", state_not_home: "away",
  rule_after_minutes: "after {n} min", confirm_remove: "Remove {profile}?", confirm_remove_rules: "Rules:",
};
const T2 = (key) => texts[key] ?? T(key);
const settings = (persons) => ({ person_entities: persons, presence_rules: [
  { state: "home", profile: "Home", from_state: null, delay: null },
  { state: "not_home", profile: "Away", from_state: null, delay: null },
  { state: "not_home", profile: "Away", from_state: "Work", delay: 90 },
] });

test("removing a profile names only its own presence rules", () => {
  assert.equal(removeProfileQuestion(settings(["person.a"]), "Away", T2),
    'Remove Away?\n\nRules:\n• from "any state" to "away"\n• from "Work" to "away" after 90 min');
  assert.match(removeProfileQuestion(settings(["person.a", "person.b"]), "Home", T2), /to "Someone home"$/);
});

test("a profile without presence rules gets the plain question", () => {
  assert.equal(removeProfileQuestion(settings(["person.a"]), "$& Party", T2), "Remove $& Party?");
});
