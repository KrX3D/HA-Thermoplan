// node --test tests/frontend/*.test.mjs
import { test, describe } from "node:test";
import assert from "node:assert/strict";
import {
  dateAt, dayIndex, daysUntil, formatMd, fromDayIndex, handlePositions, inSeason, moveEnd, parseMd, position,
  segments, status, validDate,
} from "../../custom_components/thermoplan/frontend/thermoplan-season-logic.js";

describe("day index", () => {
  test("round trip over the whole leap year", () => {
    for (let i = 0; i < 366; i += 1) assert.equal(dayIndex(fromDayIndex(i)), i);
    assert.deepEqual(fromDayIndex(0), [1, 1]);
    assert.deepEqual(fromDayIndex(59), [2, 29]);
    assert.deepEqual(fromDayIndex(365), [12, 31]);
    assert.deepEqual(fromDayIndex(366), [1, 1]);
    assert.deepEqual(fromDayIndex(-1), [12, 31]);
  });
  test("validDate", () => {
    assert.ok(validDate([2, 29]));
    assert.ok(!validDate([2, 30]) && !validDate([4, 31]) && !validDate([13, 1]) && !validDate([0, 1]) && !validDate([1, 1.5]) && !validDate(null));
  });
});

describe("strip positions", () => {
  test("dateAt is the inverse of position and stays inside the year", () => {
    for (const md of [[1, 1], [2, 29], [10, 1], [12, 31]]) assert.deepEqual(dateAt(position(md) + 0.0001), md);
    assert.deepEqual(dateAt(-0.5), [1, 1]);
    assert.deepEqual(dateAt(1), [12, 31]);
    assert.deepEqual(dateAt(2), [12, 31]);
  });
  test("end handle is after the end day", () => {
    const p = handlePositions([1, 1], [12, 31]);
    assert.equal(p.start, 0);
    assert.equal(p.end, 1);
  });
  test("a season over the new year is two parts", () => {
    const [first, second] = segments([10, 1], [4, 30]);
    assert.equal(first[0], 0);
    assert.equal(first[1], handlePositions([10, 1], [4, 30]).end);
    assert.equal(second[0], position([10, 1]));
    assert.equal(second[1], 1);
    assert.equal(segments([3, 1], [5, 1]).length, 1);
  });
});

describe("season state", () => {
  test("inSeason matches engine/season.py, both ends inclusive", () => {
    assert.ok(inSeason([10, 1], [10, 1], [4, 30]));
    assert.ok(inSeason([4, 30], [10, 1], [4, 30]));
    assert.ok(inSeason([1, 15], [10, 1], [4, 30]));
    assert.ok(!inSeason([5, 1], [10, 1], [4, 30]));
    assert.ok(inSeason([3, 1], [3, 1], [5, 1]) && !inSeason([5, 2], [3, 1], [5, 1]));
  });
  test("daysUntil counts local days and skips 29 Feb in common years", () => {
    assert.equal(daysUntil(new Date(2026, 11, 3, 18, 30), [12, 3]), 0);
    assert.equal(daysUntil(new Date(2026, 11, 3), [12, 4]), 1);
    assert.equal(daysUntil(new Date(2026, 11, 31), [1, 1]), 1);
    assert.equal(daysUntil(new Date(2026, 0, 1), [2, 29]), 789); // 29 Feb 2028
  });
  test("status: days left including the last day, or days until the start", () => {
    assert.deepEqual(status(new Date(2026, 3, 30), [10, 1], [4, 30]), { active: true, days: 1 });
    assert.deepEqual(status(new Date(2026, 11, 3), [10, 1], [4, 30]), { active: true, days: 149 });
    assert.deepEqual(status(new Date(2026, 4, 1), [10, 1], [4, 30]), { active: false, days: 153 });
  });
});

describe("moveEnd", () => {
  test("moves one end and copies the arrays", () => {
    const season = { start: [10, 1], end: [4, 30] };
    const next = moveEnd(season, "start", [9, 15]);
    assert.deepEqual(next, { start: [9, 15], end: [4, 30] });
    assert.notEqual(next.end, season.end);
  });
  test("start and end never become the same day", () => {
    assert.deepEqual(moveEnd({ start: [10, 1], end: [4, 30] }, "start", [4, 30]), { start: [4, 30], end: [5, 1] });
    assert.deepEqual(moveEnd({ start: [10, 1], end: [4, 30] }, "end", [10, 1]), { start: [9, 30], end: [10, 1] });
    assert.deepEqual(moveEnd({ start: [1, 1], end: [4, 30] }, "end", [1, 1]), { start: [12, 31], end: [1, 1] });
  });
});

test("MM-DD text", () => {
  assert.deepEqual(parseMd("10-01"), [10, 1]);
  assert.deepEqual(parseMd("2-29"), [2, 29]);
  assert.equal(parseMd("02-30"), null);
  assert.equal(parseMd(undefined), null);
  assert.equal(formatMd([4, 3]), "04-03");
});
