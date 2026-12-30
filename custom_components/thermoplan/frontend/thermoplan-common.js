// Shared helpers for the Thermoplan card and panel (no build step, no dependencies).
import { visibleProfiles } from "./thermoplan-card-config.js";
import { parseMd } from "./thermoplan-season-logic.js";

const STRINGS = {
  en: {
    profile: "Profile",
    away: "Away",
    away_days: "Days away",
    away_until: "Away until",
    set: "Set",
    back: "I'm back",
    season_on: "Heating season",
    season_off: "Outside heating season",
    rooms: "Rooms",
    hold: "Hold", boost_btn: "Boost", boost_title: "Raise this room for a while (set in Settings)", hold_cancel_btn: "Cancel", until: "until",
    next_title: "Next schedule switch", preheat: "preheat", preheat_title: "Learned preheating starts (or started) at this time",
    legend_overview: "Current temperature: blue = below the plan, green = on plan (within 0.5 °C), orange = above the plan.  ▲ heating wanted, ▼ room is warmer than the target (no heating).",
    real_short: "device", real_title: "What the real thermostat behind Better Thermostat is set to",
    fan_short: "fan", fan_s_on: "on", fan_s_off: "off", fan_s_manual: "manual", fan_s_unavailable: "unavailable",
    fan_r_season: "heating season", fan_r_heating: "the room heats", fan_r_run_on: "run-on after heating", fan_r_interval_on: "interval", fan_r_interval_off: "interval pause",
    fan_r_preheat: "preheating", fan_r_window: "window open", fan_r_away: "away", fan_r_room_off: "room off", fan_r_empty: "room empty", fan_r_quiet: "quiet hours",
    fan_r_low_target: "lowered temperature", fan_r_idle: "not heating", fan_r_out_of_season: "outside the heating season", fan_r_manual: "changed by hand", fan_r_unavailable: "unavailable",
    away_calendar: "Away (calendar) until", away_manual: "Away until",
    arrow_up: "Heating wanted: the target is above the current temperature",
    arrow_down: "No heating: the room is warmer than the target",
    col_current: "Current",
    col_set: "Thermostat",
    col_plan: "Plan",
    col_status: "Status",
    reset_override: "Reset",
    left_off: "Thermostat is off", left_off_title: "Not switched off by Thermoplan, so it stays off. Reset switches it on again.",
    reset_all: "Reset manual changes and holds",
    manual: "Manual change",
    no_rooms: "No rooms yet. Add rooms in the Thermoplan sidebar panel (Rooms tab).",
    not_found: "Thermoplan entities not found.",
    off: "off",
    window: "Window open",
    override: "Manual change",
    outside_season: "Outside season",
    away_reason: "Away",
    outdoor_cutoff: "Outdoor cutoff",
    schedule_off: "Schedule: off",
    frost: "Frost protection",
    schedule: "Schedule",
    default: "Default",
  },
  de: {
    profile: "Profil",
    away: "Abwesend",
    away_days: "Tage abwesend",
    away_until: "Abwesend bis",
    set: "Setzen",
    back: "Ich bin zurück",
    season_on: "Heizperiode",
    season_off: "Außerhalb der Heizperiode",
    rooms: "Räume",
    hold: "Halten", boost_btn: "Boost", boost_title: "Diesen Raum für eine Weile anheben (in den Einstellungen festgelegt)", hold_cancel_btn: "Abbrechen", until: "bis",
    next_title: "Nächster Wechsel im Zeitplan", preheat: "Vorheizen", preheat_title: "Gelerntes Vorheizen beginnt (oder begann) um diese Zeit",
    legend_overview: "Ist-Temperatur: blau = unter dem Plan, grün = im Plan (innerhalb 0,5 °C), orange = über dem Plan.  ▲ es soll geheizt werden, ▼ Raum ist wärmer als das Ziel (keine Heizung).",
    real_short: "Gerät", real_title: "Worauf das echte Thermostat hinter Better Thermostat eingestellt ist",
    fan_short: "Ventilator", fan_s_on: "an", fan_s_off: "aus", fan_s_manual: "manuell", fan_s_unavailable: "nicht erreichbar",
    fan_r_season: "Heizperiode", fan_r_heating: "der Raum heizt", fan_r_run_on: "Nachlauf nach dem Heizen", fan_r_interval_on: "Intervall", fan_r_interval_off: "Intervallpause",
    fan_r_preheat: "Vorheizen", fan_r_window: "Fenster offen", fan_r_away: "abwesend", fan_r_room_off: "Raum aus", fan_r_empty: "Raum leer", fan_r_quiet: "Ruhezeit",
    fan_r_low_target: "abgesenkte Temperatur", fan_r_idle: "heizt nicht", fan_r_out_of_season: "außerhalb der Heizperiode", fan_r_manual: "von Hand geändert", fan_r_unavailable: "nicht erreichbar",
    away_calendar: "Abwesend (Kalender) bis", away_manual: "Abwesend bis",
    arrow_up: "Es soll geheizt werden: das Ziel liegt über der Ist-Temperatur",
    arrow_down: "Keine Heizung: der Raum ist wärmer als das Ziel",
    col_current: "Ist",
    col_set: "Thermostat",
    col_plan: "Plan",
    col_status: "Status",
    reset_override: "Zurücksetzen",
    left_off: "Thermostat ist aus", left_off_title: "Nicht von Thermoplan ausgeschaltet, bleibt deshalb aus. Zurücksetzen schaltet es wieder ein.",
    reset_all: "Manuelle Änderungen und Halten zurücksetzen",
    manual: "Manuelle Änderung",
    no_rooms: "Noch keine Räume. Räume im Thermoplan-Seitenleistenpanel (Reiter Räume) hinzufügen.",
    not_found: "Thermoplan-Entitäten nicht gefunden.",
    off: "aus",
    window: "Fenster offen",
    override: "Manuelle Änderung",
    outside_season: "Außerhalb der Heizperiode",
    away_reason: "Abwesend",
    outdoor_cutoff: "Außentemperatur",
    schedule_off: "Zeitplan: aus",
    frost: "Frostschutz",
    schedule: "Zeitplan",
    default: "Standard",
  },
};

export function addStrings(en, de) {
  Object.assign(STRINGS.en, en);
  Object.assign(STRINGS.de, de);
}

export function tr(hass, key) {
  const lang = (hass?.language || "en").startsWith("de") ? "de" : "en";
  return STRINGS[lang][key] ?? STRINGS.en[key] ?? key;
}

// Find the Thermoplan entities through the entity registry the frontend already has.
export function discover(hass) {
  const found = { problem: null, awayActive: null, profile: null, away: null, awayUntil: null, season: null, clearAll: null, rooms: [] };
  const roomButtons = {};
  for (const [entityId, entry] of Object.entries(hass?.entities || {})) {
    if (entry.platform !== "thermoplan") continue;
    const key = entry.translation_key;
    if (key === "profile") found.profile = entityId;
    else if (key === "away_days") found.away = entityId;
    else if (key === "away_until") found.awayUntil = entityId;
    else if (key === "heating_season") found.season = entityId;
    else if (key === "away") found.awayActive = entityId;
    else if (key === "problem") found.problem = entityId;
    else if (key === "clear_all_overrides") found.clearAll = entityId;
    else if (key === "clear_override") roomButtons[entry.device_id] = entityId;
    else if (key === "room_target") {
      const device = hass.devices?.[entry.device_id];
      const state = hass.states[entityId];
      found.rooms.push({
        entityId,
        deviceId: entry.device_id,
        name: device?.name_by_user || device?.name || state?.attributes?.friendly_name || entityId,
      });
    }
  }
  for (const room of found.rooms) room.button = roomButtons[room.deviceId] || null;
  found.rooms.sort((a, b) => a.name.localeCompare(b.name));
  return found;
}

export const STYLE = `
  :host { display: block; }
  [hidden] { display: none !important; }
  ha-card, .wrap { padding: 16px; }
  .wrap { background: var(--card-background-color, #fff); color: var(--primary-text-color); }
  h2 { margin: 0 0 12px; font-size: 1.1em; font-weight: 500; }
  .row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 12px; }
  .chip {
    border: 1px solid var(--divider-color); border-radius: 16px; padding: 6px 14px;
    background: transparent; color: var(--primary-text-color); cursor: pointer; font: inherit;
  }
  .chip.active { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
  .badge { font-size: 0.85em; color: var(--secondary-text-color); }
  .badge.on { color: var(--success-color, #2e7d32); }
  .row.away { align-items: flex-end; }
  .row.away .btn, .row.away .away-input { height: 34px; box-sizing: border-box; }
  .row.away .badge { line-height: 34px; }
  .field { display: flex; flex-direction: column; gap: 2px; font-size: 0.8em; color: var(--secondary-text-color); }
  .away-input.wide { width: 150px; }
  .away-input { width: 70px; padding: 6px; font: inherit; color: var(--primary-text-color);
    background: var(--secondary-background-color); border: 1px solid var(--divider-color); border-radius: 6px; }
  .btn { padding: 6px 12px; border-radius: 6px; border: none; cursor: pointer; font: inherit;
    background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .btn.secondary { background: var(--secondary-background-color); color: var(--primary-text-color); }
  table { width: 100%; border-collapse: collapse; }
  th { text-align: right; font-weight: 400; font-size: 0.8em; color: var(--secondary-text-color); padding: 4px; }
  th:first-child, td:first-child { text-align: left; }
  td { padding: 10px 4px; border-top: 1px solid var(--divider-color); text-align: right; white-space: nowrap; }
  td.temp { font-weight: 500; }
  td.status { text-align: left; padding-left: 16px; }
  .pill { display: inline-block; padding: 2px 10px; border-radius: 12px; font-size: 0.8em;
    background: var(--secondary-background-color); color: var(--secondary-text-color); }
  .pill.warn { background: var(--warning-color, #ef6c00); color: #fff; }
  .pill.ok { background: var(--success-color, #2e7d32); color: #fff; }
  .pill.hold { background: #7e57c2; color: #fff; }
  .warnbox { border: 1px solid var(--warning-color, #ef6c00); color: var(--warning-color, #ef6c00); border-radius: 8px; padding: 8px 12px; margin-bottom: 12px; font-size: 0.9em; }
  @media (max-width: 640px) {
    table, thead, tbody { display: block; }
    thead { display: none; }
    tr { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 4px 8px; padding: 10px 0; border-top: 1px solid var(--divider-color); }
    td { display: block; border: 0; padding: 0; text-align: left !important; white-space: normal; }
    td[data-label]::before { content: attr(data-label); display: block; font-size: 0.75em; font-weight: 400; color: var(--secondary-text-color); }
    td:first-child { grid-column: 1 / -1; font-weight: 500; }
    td.status { grid-column: 1 / -1; padding-left: 0; }
    .row.away { align-items: flex-end; }
  }
  .t-cold { color: #42a5f5; }
  .t-ok { color: #66bb6a; }
  .t-warm { color: #ff7043; }
  .muted { color: var(--secondary-text-color); font-size: 0.8em; }
  .arrow { font-size: 0.8em; margin-right: 4px; }
  .arrow.up { color: #ff7043; }
  .arrow.down { color: #42a5f5; }
  .legend { color: var(--secondary-text-color); font-size: 0.8em; margin-top: 10px; }
  .mini { padding: 2px 8px; font-size: 0.8em; margin-left: 6px; }
  .empty { color: var(--secondary-text-color); padding: 8px 0; }
  .head { display: flex; align-items: baseline; gap: 8px; margin-bottom: 12px; }
  .head h2 { margin: 0; flex: 1; min-width: 0; }
  .head .badge:first-child { margin-left: auto; }
  .profiles { margin-bottom: 12px; }
  .profile-field { font-size: 0.8em; }
  .select-wrap { position: relative; }
  .select-wrap::after { content: "▾"; position: absolute; right: 12px; top: 50%; transform: translateY(-50%);
    pointer-events: none; color: var(--secondary-text-color); font-size: 1.2em; }
  .profile-select { width: 100%; appearance: none; -webkit-appearance: none; box-sizing: border-box; min-height: 44px;
    padding: 10px 36px 10px 12px; font: inherit; font-size: 1.25em; cursor: pointer; color: var(--primary-text-color);
    background: var(--secondary-background-color); border: 1px solid var(--divider-color); border-radius: 8px; }
  .profile-select:focus { outline: 2px solid var(--primary-color); outline-offset: -1px; }
  .profile-select option { background: var(--card-background-color); color: var(--primary-text-color); }
  .roomlist .room { display: flex; align-items: center; gap: 8px; padding: 8px 0; border-top: 1px solid var(--divider-color); }
  .roomlist .name { flex: 1; min-width: 0; }
  .roomlist .name > div:first-child { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .roomlist .sub { font-size: 0.85em; color: var(--secondary-text-color); }
  .roomlist .status { display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 4px; }
  .roomlist .status .mini { margin-left: 0; }
  .roomlist .cur { font-size: 1.15em; font-weight: 500; min-width: 64px; text-align: right; white-space: nowrap; }
`;

// Build the overview DOM once and return an update(hass) function.
// ``show`` hides sections (profiles, away, season, warnings, rooms, legend, reset: false = hidden); ``rooms`` limits
// the rooms to these room target sensors, in this order (empty = all rooms); ``profiles`` limits the profile
// buttons (empty = all). ``season`` (card) is a factory for the heating season strip (thermoplan-season.js;
// passed in to avoid an import cycle); without it the season is a badge. ``compact`` (the card) shows profiles as a dropdown and rooms as two-line rows instead of
// chips and a table, so it fits a dashboard column.
export function mountOverview(root, getHass, {
  showTitle = true, title = "Thermoplan", show = {}, rooms: onlyRooms = [], profiles: onlyProfiles = [], compact = false,
  season: seasonFactory = null,
} = {}) {
  const visible = (key) => show[key] !== false;
  root.innerHTML = `
    <div class="head" data-ref="head">${showTitle ? `<h2></h2>` : ""}<span class="badge" data-ref="seasonHead"></span></div>
    <div class="empty" data-ref="missing" hidden></div>
    <div class="warnbox" data-ref="warn" hidden></div>
    <div class="${compact ? "profiles" : "row"}" data-ref="profiles"></div>
    <div data-ref="seasonSlot"></div>
    <div class="row away" data-ref="awayRow">
      <label class="field"><span data-ref="untilLabel"></span>
        <input class="away-input wide" type="date" data-ref="untilInput" /></label>
      <label class="field"><span data-ref="awayLabel"></span>
        <input class="away-input" type="number" min="0" max="365" step="1" data-ref="awayInput" /></label>
      <button class="btn secondary" data-ref="awayBack"></button>
      <span class="badge" data-ref="season"></span>
      <span class="badge" data-ref="awayInfo" style="color:var(--warning-color,#ef6c00)"></span>
    </div>
    <h2 data-ref="roomsTitle"></h2>
    <table data-ref="table"><thead data-ref="tableHead"></thead><tbody data-ref="rooms"></tbody></table>
    <div class="roomlist" data-ref="list"></div>
    <div class="legend" data-ref="legend"></div>
    <div class="row" style="margin-top:12px" data-ref="resetRow"><button class="btn secondary" data-ref="resetAll"></button></div>
  `;
  const ref = (name) => root.querySelector(`[data-ref="${name}"]`);
  const el = Object.fromEntries([
    "missing", "profiles", "awayRow", "awayLabel", "awayInput", "untilLabel", "untilInput", "awayBack", "awayInfo",
    "season", "seasonHead", "seasonSlot", "head", "roomsTitle", "rooms", "tableHead", "list", "resetAll", "resetRow", "legend", "warn", "table",
  ].map((name) => [name, ref(name)]));
  if (showTitle) el.head.querySelector("h2").textContent = title;

  let entities = discover(getHass());
  const picker = seasonFactory ? seasonFactory({
    onChange: (start, end) => getHass().callWS({ type: "thermoplan/set_season", start, end }),
  }) : null;
  if (picker) el.seasonSlot.append(picker.el);
  // Inputs are applied on change, and are not overwritten from state while being edited.
  const editing = new Set();
  for (const input of [el.awayInput, el.untilInput]) {
    input.addEventListener("input", () => editing.add(input));
    input.addEventListener("blur", () => setTimeout(() => editing.delete(input), 300));
  }
  el.awayInput.addEventListener("change", () => {
    if (!entities.away) return;
    const days = Math.max(0, Number(el.awayInput.value || 0));
    getHass().callService("number", "set_value", { entity_id: entities.away, value: days })
      .finally(() => editing.delete(el.awayInput));
  });
  el.untilInput.addEventListener("change", () => {
    if (!entities.awayUntil || !el.untilInput.value) return;
    getHass().callService("date", "set_value", { entity_id: entities.awayUntil, date: el.untilInput.value })
      .finally(() => editing.delete(el.untilInput));
  });
  el.resetAll.addEventListener("click", () => {
    if (entities.clearAll) getHass().callService("button", "press", { entity_id: entities.clearAll });
  });
  el.awayBack.addEventListener("click", () => {
    if (entities.away) getHass().callService("number", "set_value", { entity_id: entities.away, value: 0 });
  });

  const pickProfile = (hass, option) => hass.callService("select", "select_option", { entity_id: entities.profile, option });
  // panel: one chip per profile; card: a dropdown (the active profile is listed even when the card filters it out)
  const profileControls = (hass, options, active) => {
    if (!compact) {
      return options.map((option) => h("button", { class: "chip" + (option === active ? " active" : ""), onclick: () => pickProfile(hass, option) }, option));
    }
    const list = options.includes(active) || !active ? options : [active, ...options];
    const select = h("select", { class: "profile-select", onchange: (ev) => pickProfile(hass, ev.target.value) },
      ...list.map((option) => h("option", { value: option, selected: option === active, disabled: !options.includes(option) }, option)));
    return [h("label", { class: "field profile-field" }, h("span", {}, tr(hass, "profile")), h("div", { class: "select-wrap" }, select))];
  };

  return function update(hass) {
    entities = discover(hass);
    if (onlyRooms?.length) {
      const byId = new Map(entities.rooms.map((room) => [room.entityId, room]));
      entities.rooms = onlyRooms.map((id) => byId.get(id)).filter(Boolean);
    }
    const missing = !entities.profile && !entities.away && !entities.rooms.length;
    el.missing.hidden = !missing;
    el.missing.textContent = tr(hass, "not_found");

    // Profiles
    const profileState = entities.profile && hass.states[entities.profile];
    const options = visibleProfiles(profileState?.attributes?.options || [], onlyProfiles);
    el.profiles.hidden = !options.length || !visible("profiles");
    const sig = options.join("|") + "#" + (profileState?.state ?? "");
    if (el.profiles.dataset.sig !== sig) {
      el.profiles.dataset.sig = sig;
      el.profiles.replaceChildren(...profileControls(hass, options, profileState?.state));
    }

    // Away + season
    el.awayLabel.textContent = tr(hass, "away_days");
    el.untilLabel.textContent = tr(hass, "away_until");
    el.awayBack.textContent = tr(hass, "back");
    el.awayRow.hidden = (!entities.away && !entities.awayUntil) || !visible("away");
    const away = entities.away && hass.states[entities.away];
    if (away && !editing.has(el.awayInput)) el.awayInput.value = away.state;
    const until = entities.awayUntil && hass.states[entities.awayUntil];
    if (until && !editing.has(el.untilInput)) {
      const today = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
      el.untilInput.value = /^\d{4}-\d{2}-\d{2}$/.test(until.state) ? until.state : today;
    }
    const season = entities.season && hass.states[entities.season];
    // the card shows the month strip (or, with an older backend without start/end, a badge next to the title);
    // the panel shows a badge in the away row
    const start = parseMd(season?.attributes?.start);
    const end = parseMd(season?.attributes?.end);
    const strip = !!(picker && start && end);
    el.seasonSlot.hidden = !strip || !visible("season");
    if (strip && visible("season")) picker.update(hass, { start, end, readOnly: !hass.user?.is_admin });
    const seasonEl = compact ? el.seasonHead : el.season;
    (compact ? el.season : el.seasonHead).hidden = true;
    seasonEl.textContent = season ? tr(hass, season.state === "on" ? "season_on" : "season_off") : "";
    seasonEl.classList.toggle("on", season?.state === "on");
    seasonEl.hidden = !season || !visible("season") || strip;
    el.head.hidden = !showTitle && el.seasonHead.hidden;
    const awayState = entities.awayActive && hass.states[entities.awayActive];
    const info = awayState?.state === "on" ? awayState.attributes : null;
    el.awayInfo.textContent = info
      ? `${tr(hass, info.source === "calendar" ? "away_calendar" : "away_manual")}${info.until ? " " + new Date(info.until).toLocaleDateString(hass.language) : ""}`
      : "";

    // Rooms
    el.roomsTitle.textContent = tr(hass, "rooms");
    el.roomsTitle.hidden = compact || (!entities.rooms.length && !!missing) || !visible("rooms");
    const problem = entities.problem && hass.states[entities.problem];
    const warnings = problem?.state === "on" ? (problem.attributes.warnings || []) : [];
    el.warn.hidden = !warnings.length || !visible("warnings");
    el.warn.replaceChildren(...warnings.map((text) => Object.assign(document.createElement("div"), { textContent: "⚠ " + text })));
    el.resetAll.textContent = tr(hass, "reset_all");
    el.legend.textContent = entities.rooms.length ? tr(hass, "legend_overview") : "";
    el.legend.hidden = !visible("legend") || !visible("rooms") || !entities.rooms.length;
    el.resetRow.hidden = !entities.clearAll || !entities.rooms.length || !visible("reset");
    el.table.hidden = compact || !visible("rooms");
    el.list.hidden = !compact || !visible("rooms");
    const rooms = entities.rooms.map((room) => roomView(hass, room));
    if (compact) {
      el.list.replaceChildren(...rooms.map((v) => h("div", { class: "room" },
        h("div", { class: "name" }, h("div", {}, v.room.name), h("div", { class: "sub" }, ...v.target)),
        h("div", { class: "status" }, ...v.status),
        h("div", { class: "cur " + v.curClass }, v.curText))));
      if (!entities.rooms.length && !missing) el.list.replaceChildren(h("div", { class: "empty" }, tr(hass, "no_rooms")));
      return;
    }
    el.tableHead.replaceChildren(...(entities.rooms.length ? [h("tr", {},
      ...["rooms", "col_current", "col_set", "col_plan", "col_status"].map((key) => {
        const th = h("th", {}, key === "rooms" ? "" : tr(hass, key));
        if (key === "col_status") th.style.textAlign = "left";
        return th;
      }))] : []));
    el.rooms.replaceChildren(...rooms.map((v) => {
      const cell = (label, cls, ...children) => {
        const td = h("td", { class: cls || "" }, ...children);
        if (label) td.dataset.label = tr(hass, label);
        return td;
      };
      return h("tr", {},
        cell(null, "", v.room.name),
        cell("col_current", "temp " + v.curClass, v.curText),
        cell("col_set", "", ...v.thermostat),
        cell("col_plan", "", ...v.plan),
        cell(null, "status", ...v.status));
    }));
    if (!entities.rooms.length && !missing) el.rooms.replaceChildren(h("tr", {}, h("td", { class: "empty" }, tr(hass, "no_rooms"))));
  };
}

// Everything shown for one room, as DOM pieces for the table row (panel) or the compact row (card).
function roomView(hass, room) {
  const state = hass.states[room.entityId];
  const attrs = state?.attributes || {};
  const climate = attrs.climate_entity && hass.states[attrs.climate_entity];
  const reason = attrs.reason;
  const TH = 0.5;
  const fmt = (value) => (value === null || value === undefined || Number.isNaN(Number(value)) ? "–" : `${Number(value).toFixed(1)} °C`);
  const n = (v) => (v === null || v === undefined || v === "" || Number.isNaN(Number(v)) ? null : Number(v));
  const cur = n(attrs.room_temperature ?? climate?.attributes?.current_temperature);
  const setp = climate && climate.state !== "off" ? n(climate.attributes.temperature) : null;
  const plan = n(attrs.schedule_target);
  // current temperature against the plan: colour; thermostat and plan against the current temperature: should it heat?
  const curClass = cur !== null && plan !== null ? (cur < plan - TH ? "t-cold" : cur > plan + TH ? "t-warm" : "t-ok") : "";
  const arrow = (value) => {
    if (value === null || cur === null) return [];
    if (value > cur + TH) return [h("span", { class: "arrow up", title: tr(hass, "arrow_up") }, "▲")];
    if (value < cur - TH) return [h("span", { class: "arrow down", title: tr(hass, "arrow_down") }, "▼")];
    return [];
  };
  const setText = !climate ? "–" : climate.state === "off" ? tr(hass, "off") : fmt(setp);
  const real = attrs.real_target !== null && attrs.real_target !== undefined
    ? [h("span", { class: "muted", title: tr(hass, "real_title") }, ` (${tr(hass, "real_short")} ${fmt(attrs.real_target)})`)]
    : [];
  const planText = plan === null ? tr(hass, "off") : fmt(plan);
  // compact: thermostat target, the plan only when it differs, and the real thermostat
  const target = [...arrow(setp), setText];
  if (climate && planText !== setText) target.push(h("span", { class: "muted" }, ` · ${tr(hass, "col_plan")} ${planText}`));
  target.push(...real);

  let pill;
  if (reason === "hold" && attrs.hold_until) {
    pill = h("span", { class: "pill hold" },
      `${tr(hass, "hold")} ${attrs.hold_text || ""} ${tr(hass, "until")} ${new Date(attrs.hold_until).toLocaleTimeString(hass.language, { hour: "2-digit", minute: "2-digit" })}`);
  } else {
    pill = h("span", { class: "pill" + (reason === "override" || reason === "frost" ? " warn" : reason === "schedule" || reason === "default" ? " ok" : "") },
      reason ? tr(hass, reason === "away" ? "away_reason" : reason) : "");
  }
  const status = [pill];
  const leftOff = attrs.thermostats_off?.length > 0;
  if (leftOff) {
    status.push(h("span", { class: "pill warn", title: `${attrs.thermostats_off.join(", ")}: ${tr(hass, "left_off_title")}` }, tr(hass, "left_off")));
  }
  const mini = (text, onclick, title) => h("button", { class: "btn secondary mini", title, onclick }, text);
  if (reason === "hold") {
    status.push(mini(tr(hass, "hold_cancel_btn"), () => hass.callService("thermoplan", "cancel_hold", { rooms: [room.name] })));
  } else if (attrs.boost_enabled) {
    status.push(mini(tr(hass, "boost_btn"), () => hass.callService("thermoplan", "boost", { rooms: [room.name] }), tr(hass, "boost_title")));
  }
  if (attrs.next_change) {
    const hm = (iso) => new Date(iso).toLocaleTimeString(hass.language, { hour: "2-digit", minute: "2-digit" });
    const next = attrs.next_target === null || attrs.next_target === undefined ? tr(hass, "off") : fmt(attrs.next_target);
    status.push(h("span", { class: "muted next", title: tr(hass, "next_title") }, `${hm(attrs.next_change)} → ${next}`));
    if (attrs.preheat_start) {
      status.push(h("span", { class: "muted next", title: tr(hass, "preheat_title") }, `· ${tr(hass, "preheat")} ${hm(attrs.preheat_start)}`));
    }
  }
  if (attrs.fan_entity && attrs.fan) {
    status.push(h("span", { class: "muted next", title: `${attrs.fan_entity}: ${tr(hass, "fan_r_" + attrs.fan_reason)}` },
      `· ${tr(hass, "fan_short")} ${tr(hass, "fan_s_" + attrs.fan)}`));
  }
  if ((reason === "override" || leftOff) && room.button) {
    status.push(mini(tr(hass, "reset_override"), () => hass.callService("button", "press", { entity_id: room.button })));
  }
  return {
    room, curClass, curText: fmt(cur), target, status,
    thermostat: [...arrow(setp), setText, ...real],
    plan: [...arrow(plan), planText],
  };
}

export const errText = (err) => (typeof err === "string" ? err : err?.message || (err?.code ? String(err.code) : (() => { try { return JSON.stringify(err); } catch { return String(err); } })()));

export function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value !== undefined && value !== null && value !== false) node[key] = value;
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child.nodeType ? child : document.createTextNode(String(child)));
  }
  return node;
}

