// Pure card config logic (no DOM), used by thermoplan-card.js and tested with `node --test` (tests/frontend).

// Card modes: only the profile dropdown, only the rooms, or everything.
export const MODES = ["profiles", "rooms", "full"];

// Sections of the overview that the card can hide (config key show_<name>, default shown).
export const SECTIONS = ["profiles", "away", "season", "warnings", "rooms", "legend", "reset"];

// Sections each mode can show at all, and those the editor offers as switches.
const ALLOWED = {
  profiles: ["profiles"],
  rooms: ["warnings", "rooms", "legend", "reset"],
  full: SECTIONS,
};
export const SWITCHES = {
  profiles: [],
  rooms: ["warnings", "legend", "reset"],
  full: SECTIONS,
};

export const cardMode = (config) => (MODES.includes(config?.mode) ? config.mode : "full");

const list = (value) => (Array.isArray(value) ? value : []);

// card config -> options for mountOverview
export function overviewOptions(config) {
  const c = config || {};
  const mode = cardMode(c);
  return {
    title: c.title ?? "Thermoplan",
    showTitle: c.show_title !== false && c.title !== "", // an empty title also hides it (older configs)
    show: Object.fromEntries(SECTIONS.map((key) => [key, ALLOWED[mode].includes(key) && c[`show_${key}`] !== false])),
    rooms: list(c.rooms),
    profiles: list(c.profiles),
    compact: true,
  };
}

// card config -> form data of the card editor (every field filled)
export function editorData(config) {
  const c = config || {};
  const data = {
    mode: cardMode(c), title: c.title ?? "Thermoplan", show_title: c.show_title !== false,
    rooms: list(c.rooms), profiles: list(c.profiles),
  };
  for (const key of SECTIONS) data[`show_${key}`] = c[`show_${key}`] !== false;
  return data;
}

// Form data -> new card config. Only what differs from the defaults is written (flags only as `false`,
// lists only when something is picked, mode only when not "full") so the YAML stays short; unknown keys of
// the old config are kept.
export function configFromData(config, data) {
  const out = { ...config, title: data.title ?? "" };
  if (MODES.includes(data.mode) && data.mode !== "full") out.mode = data.mode; else delete out.mode;
  const flags = { show_title: data.show_title, ...Object.fromEntries(SECTIONS.map((key) => [`show_${key}`, data[`show_${key}`]])) };
  for (const [key, value] of Object.entries(flags)) {
    if (value === false) out[key] = false; else delete out[key];
  }
  for (const key of ["rooms", "profiles"]) {
    if (data[key]?.length) out[key] = [...data[key]]; else delete out[key];
  }
  return out;
}

// Profiles to show, in the select's order (configured ones that no longer exist are dropped; none = all).
export function visibleProfiles(options, configured) {
  const wanted = list(configured);
  return wanted.length ? options.filter((option) => wanted.includes(option)) : [...options];
}

// Options of a multi select: known values, plus configured ones that no longer exist so they can be unticked.
function withMissing(known, configured) {
  const ids = new Set(known.map((o) => o.value));
  return known.concat(list(configured).filter((id) => !ids.has(id)).map((id) => ({ value: id, label: id })));
}

export function roomOptions(rooms, configured) {
  return withMissing(rooms.map((r) => ({ value: r.entityId, label: r.name })), configured);
}

export function profileOptions(profiles, configured) {
  return withMissing(profiles.map((p) => ({ value: p, label: p })), configured);
}

// Rough card height in rows of 50 px (Lovelace getCardSize).
export function cardSize(config, roomCount, profileCount) {
  const o = overviewOptions(config);
  const rooms = o.rooms.length || roomCount;
  let size = o.showTitle ? 1 : 0;
  if (o.show.profiles && profileCount) size += 1; // the dropdown
  if (o.show.season) size += 1; // month strip
  if (o.show.away) size += 1;
  if (o.show.rooms) size += rooms;
  return Math.max(1, size);
}
