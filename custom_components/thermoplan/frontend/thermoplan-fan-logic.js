// Room fan settings: defaults, what a fan entity can do, the saved data and hints. DOM-free (node tests).

export const FAN_DEFAULTS = {
  fan_enabled: false, fan_entity: null, fan_trigger: "season", fan_run_on: 10,
  fan_on_minutes: 0, fan_every_minutes: 30, fan_speed: 30, fan_preset: null, fan_direction: null,
  fan_boost_enabled: false, fan_boost_speed: 60, fan_occupancy: false,
  fan_quiet_enabled: false, fan_quiet_start: 1320, fan_quiet_end: 420,
  fan_low_target_run: false, fan_min_target: 19, fan_manual_minutes: 60,
};

// Home Assistant FanEntityFeature bits
const SET_SPEED = 1, DIRECTION = 4, PRESET_MODE = 8;

export function fanCapabilities(stateObj) {
  const features = Number(stateObj?.attributes?.supported_features) || 0;
  return {
    known: !!stateObj,
    speed: !!(features & SET_SPEED),
    direction: !!(features & DIRECTION),
    presets: features & PRESET_MODE ? [...(stateObj.attributes.preset_modes || [])] : [],
    current_direction: stateObj?.attributes?.direction ?? null,
  };
}

export const minutesToTime = (m) => {
  const v = ((Math.round(Number(m) || 0) % 1440) + 1440) % 1440;
  return `${String(Math.floor(v / 60)).padStart(2, "0")}:${String(v % 60).padStart(2, "0")}`;
};

export const timeToMinutes = (text) => {
  const match = /^(\d{1,2}):(\d{2})$/.exec(String(text || "").trim());
  if (!match) return null;
  const hh = Number(match[1]), mm = Number(match[2]);
  return hh < 24 && mm < 60 ? hh * 60 + mm : null;
};

const int = (v, fallback) => (v === null || v === undefined || v === "" || Number.isNaN(Number(v)) ? fallback : Math.round(Number(v)));

// The fan fields sent with save_room (numbers rounded, empty values back to their defaults).
export function fanPayload(d) {
  const D = FAN_DEFAULTS;
  return {
    fan_enabled: !!d.fan_enabled,
    fan_entity: d.fan_entity || null,
    fan_trigger: d.fan_trigger === "heating" ? "heating" : "season",
    fan_run_on: int(d.fan_run_on, D.fan_run_on),
    fan_on_minutes: int(d.fan_on_minutes, 0),
    fan_every_minutes: int(d.fan_every_minutes, D.fan_every_minutes),
    fan_speed: int(d.fan_speed, D.fan_speed),
    fan_preset: d.fan_preset || null,
    fan_direction: d.fan_direction === "forward" || d.fan_direction === "reverse" ? d.fan_direction : null,
    fan_boost_enabled: !!d.fan_boost_enabled,
    fan_boost_speed: int(d.fan_boost_speed, D.fan_boost_speed),
    fan_occupancy: !!d.fan_occupancy,
    fan_quiet_enabled: !!d.fan_quiet_enabled,
    fan_quiet_start: int(d.fan_quiet_start, D.fan_quiet_start),
    fan_quiet_end: int(d.fan_quiet_end, D.fan_quiet_end),
    fan_low_target_run: !!d.fan_low_target_run,
    fan_min_target: d.fan_min_target === null || d.fan_min_target === undefined || d.fan_min_target === "" ? D.fan_min_target : Number(d.fan_min_target),
    fan_manual_minutes: int(d.fan_manual_minutes, D.fan_manual_minutes),
  };
}

// Hint keys (strings in thermoplan-rooms.js) for settings that will not work as set.
export function fanHints(d, caps, { learningOn = true } = {}) {
  if (!d.fan_enabled) return [];
  const hints = [];
  if (!d.fan_entity) hints.push("fan_hint_entity");
  if (caps.known && d.fan_direction && !caps.direction) hints.push("fan_hint_no_direction");
  if (caps.known && !caps.speed && !caps.presets.length) hints.push("fan_hint_no_speed");
  if (caps.known && d.fan_preset && !caps.presets.includes(d.fan_preset)) hints.push("fan_hint_preset");
  if (int(d.fan_on_minutes, 0) > 0 && int(d.fan_on_minutes, 0) >= int(d.fan_every_minutes, 30)) hints.push("fan_hint_interval");
  if (d.fan_quiet_enabled && int(d.fan_quiet_start, 1320) === int(d.fan_quiet_end, 420)) hints.push("fan_hint_quiet");
  if (d.fan_occupancy && !d.occupancy_enabled) hints.push("fan_hint_occupancy");
  if (d.fan_boost_enabled && (!learningOn || d.learn_enabled === false)) hints.push("fan_hint_boost");
  return hints;
}
