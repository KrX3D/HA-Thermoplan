// node --test tests/frontend
import { test } from "node:test";
import assert from "node:assert/strict";
import { heatupSummary, heatupText } from "../../custom_components/thermoplan/frontend/thermoplan-learning-logic.js";

const TEXTS = {
  ln_acc_summary: "{n} of {total} on time", ln_acc_before: "{n} min before", ln_acc_after: "{n} min after",
  ln_acc_missing: "{n} °C missing", ln_acc_left: "started only {n} min before",
};
const T = (key) => TEXTS[key];

test("summary counts the heat-ups that were on time", () => {
  assert.equal(heatupSummary([{ result: "on_time" }, { result: "late" }, { result: "on_time" }], T), "2 of 3 on time");
});

test("deviation in minutes, missing degrees and a late start", () => {
  assert.equal(heatupText({ result: "early", offset: -22, left: null }, T), "22 min before");
  assert.equal(heatupText({ result: "late", offset: 25, left: 20 }, T), "25 min after, started only 20 min before");
  assert.equal(heatupText({ result: "on_time", offset: 0, left: null }, T), "");
  assert.equal(heatupText({ result: "missed", offset: null, target: 21, t_end: 20.4, left: null }, T), "0.6 °C missing");
});
