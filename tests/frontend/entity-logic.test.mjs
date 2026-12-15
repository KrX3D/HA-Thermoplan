// node --test tests/frontend
import { test, describe } from "node:test";
import assert from "node:assert/strict";
import { entityOptions, isOpening } from "../../custom_components/thermoplan/frontend/thermoplan-entity-logic.js";

const st = (name, device_class) => ({ attributes: { friendly_name: name, ...(device_class ? { device_class } : {}) } });
const states = {
  "binary_sensor.wohnzimmer_fensterkontakt_contact": st("Wohnzimmer Fensterkontakt", "window"),
  "binary_sensor.kuche_fensterkontakt_contact": st("Küche", "window"),
  "binary_sensor.haustur_contact": st("Haustür", "door"),
  "binary_sensor.schlafzimmer_fenster_balkon": st("Schlafzimmer Fenster Balkon"),
  "binary_sensor.kuche_battery_low": st("Küche Batterie fast leer", "battery"),
  "binary_sensor.no_name": { attributes: { device_class: "window" } },
  "sensor.kuche_temp": st("Küche Temperatur", "temperature"),
};
const opts = (o) => entityOptions(states, { prefix: "binary_sensor.", filter: isOpening, ...o });
const ids = (list) => list.map((o) => o.id);

describe("entityOptions", () => {
  test("lists only openings, sorted A-Z by friendly name, falling back to the entity id", () => {
    assert.deepEqual(opts({}).map((o) => o.name),
      ["binary_sensor.no_name", "Haustür", "Küche", "Wohnzimmer Fensterkontakt"]);
  });
  test("selected entities stay listed even without a device class or state", () => {
    assert.deepEqual(ids(opts({ selected: ["binary_sensor.schlafzimmer_fenster_balkon", "binary_sensor.gone"] })), [
      "binary_sensor.gone", "binary_sensor.no_name", "binary_sensor.haustur_contact", "binary_sensor.kuche_fensterkontakt_contact",
      "binary_sensor.schlafzimmer_fenster_balkon", "binary_sensor.wohnzimmer_fensterkontakt_contact"]);
  });
  test("a query searches every entity of the domain by name and id, ignoring case and accents", () => {
    assert.deepEqual(ids(opts({ query: "balkon" })), ["binary_sensor.schlafzimmer_fenster_balkon"]);
    assert.deepEqual(ids(opts({ query: "kuche" })), ["binary_sensor.kuche_fensterkontakt_contact", "binary_sensor.kuche_battery_low"]);
    assert.deepEqual(ids(opts({ query: "KÜCHE contact" })), ["binary_sensor.kuche_fensterkontakt_contact"]);
    assert.deepEqual(ids(opts({ query: "nothing" })), []);
  });
  test("exclude drops entities", () => {
    assert.deepEqual(ids(opts({ exclude: ["binary_sensor.haustur_contact", "binary_sensor.no_name"] })),
      ["binary_sensor.kuche_fensterkontakt_contact", "binary_sensor.wohnzimmer_fensterkontakt_contact"]);
  });
});
