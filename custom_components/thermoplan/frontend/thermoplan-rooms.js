// Rooms tab: add, edit and remove rooms (thermostats).
import { addStrings, h, errText } from "./thermoplan-common.js";
import { card, fieldRow, entitySelect, featureCard, saveBar, markSaved } from "./thermoplan-settings.js";
import { entityOptions, isOpening } from "./thermoplan-entity-logic.js";
import { FAN_DEFAULTS, fanCapabilities, fanHints, fanPayload, minutesToTime, timeToMinutes } from "./thermoplan-fan-logic.js";

addStrings(
  {
    tab_rooms: "Rooms", new_room: "New room", no_rooms_yet: "No rooms yet.",
    room_general: "Room", room_name: "Name", room_climate: "Thermostat",
    room_climate_help: "The thermostat to control, e.g. the Better Thermostat entity.",
    room_override: "Manual override duration (min)",
    room_override_help: "How long a manual change on the thermostat is respected before the schedule takes over again. 0 = never.",
    room_off: "Off behavior", room_off_mode: "When the room should be off",
    off_hvac: "Turn the thermostat off", off_fixed: "Set a fixed temperature",
    room_off_target: "Off temperature (°C)",
    room_off_target_help: "Some thermostats only accept 4.5 as off.",
    room_windows: "Window sensors", room_windows_help: "Optional. Only needed if the thermostat does not handle windows itself (e.g. without Better Thermostat). The room is off while any selected sensor is open. Window and door sensors are listed; search to find any other binary sensor.",
    entity_search: "Search by name or entity ID", entity_none_found: "Nothing found.",
    room_cutoff: "Outdoor cutoff", room_cutoff_scope: "Use",
    scope_global: "Global settings", scope_room: "Settings for this room only", scope_off: "Disabled",
    save_room: "Save room", delete_room: "Delete room", confirm_delete_room: "Delete this room? Its learned data and heating statistics are deleted too.",
    room_saved: "Saved. The integration reloads in a moment.",
    r_outdoor_sensor: "Outdoor temperature sensor", r_weather: "Weather entity (fallback)",
    r_threshold: "Fixed outdoor temperature (°C)", r_threshold_help: "Optional. Empty = this room's current target temperature.",
    r_off_after: "Turn off after (min)", r_on_after: "Turn on again after (min)", r_offset: "Offset (°C)",
    choose: "— choose —",
    rf_adjust: "Room adjustment", rf_adjust_help: "Make this room warmer or cooler than its schedule, for example -1 °C for a bedroom. Applied to every heating target; off stays off.",
    rf_adjust_value: "Adjustment (°C)",
    rf_limits: "Temperature limits", rf_limits_help: "Keep the target of this room inside a range, whatever the schedule says. Leave a field empty for no limit.",
    rf_min: "Minimum (°C)", rf_max: "Maximum (°C)",
    rf_occ: "Room occupancy", rf_occ_help: "A presence or motion sensor for this room. Choose what happens when someone is in the room and when nobody is.",
    rf_occ_entity: "Sensor", rf_occ_present: "When someone is in the room", rf_occ_absent: "When the room is empty",
    occ_none: "Do nothing", occ_offset: "Raise / lower by", occ_profile: "Use the plan of profile", occ_schedule: "Use schedule",
    rf_window: "Window handling", rf_window_help: "What to do while a window is open. Better Thermostat can keep doing this itself: choose Only observe to just record what happens.",
    rf_window_mode: "While a window is open", win_off: "Switch the thermostat off", win_lower: "Lower to a temperature", win_observe: "Only observe (log)",
    rf_window_target: "Lowered temperature (°C)", rf_window_delay: "Act after (min)", rf_window_delay_help: "The window must be open this long before Thermoplan reacts. 0 = at once.",
    rf_window_long: "Report after (min)", rf_window_long_help: "Write a warning to the log when a window stays open this long (works in every mode). 0 = never.",
    rf_window_notify: "Also send a notification", rf_window_notify_help: "Sent with the notification settings on the Settings tab (pick your phone there under \"Send via\").", rf_window_notify_off: "Notifications are switched off on the Settings tab, so nothing is sent yet.",
    rf_real: "Real thermostat", rf_real_help: "The device behind Better Thermostat. Its actual setting is shown next to the room on the Overview, so you can see what Better Thermostat really sent.",
    rf_real_entity: "Thermostat",
    rf_more_climates: "More thermostats in this room", rf_more_climates_help: "Every thermostat of the room gets the same target. Leave empty if the room has only one.",
    rf_sensor: "Room temperature sensor", rf_sensor_help: "An external sensor for the real room temperature. Used for the Overview, warnings and learning instead of the thermostat's own reading.",
    rf_sensor_entity: "Sensor", rf_occ_present_after: "after (min)", rf_occ_absent_after: "after (min)",
    rf_fan: "Fan", rf_fan_help: "A ceiling fan that moves the warm air from under the ceiling back down. Thermoplan only runs it in the heating season and stops it while a window is open, while away and while the room is off. Outside the heating season it is left alone.",
    fan_entity: "Fan", fan_trigger: "Runs", fan_trigger_season: "Whenever the room heats by its plan", fan_trigger_heating: "Only while the room really heats",
    fan_run_on: "Keep running after heating (min)", fan_run_on_help: "The warm air is still under the ceiling for a while after the heating stops.",
    fan_pattern: "Pattern", fan_continuous: "Continuously", fan_interval: "Interval", fan_on: "On for (min)", fan_every: "every (min)",
    fan_interval_help: "Follows the clock, e.g. 10 every 30 = on at :00 and :30 for 10 minutes.",
    fan_speed: "Speed (%)", fan_preset: "Preset", fan_preset_none: "— use the speed —",
    fan_direction: "Direction", fan_dir_keep: "Do not change", fan_dir_forward: "Forward", fan_dir_reverse: "Reverse",
    fan_direction_help: "Winter mode blows the air up to the ceiling, so the warm air comes down along the walls without a draft. Which of forward and reverse that is depends on the fan: watch it run once.", fan_dir_now: "now",
    fan_low: "Also at a lowered temperature", fan_low_help: "Off: the fan stops while the room's target is below the temperature on the right (e.g. at night).", fan_min_target: "Lowered below (°C)",
    fan_boost: "Faster while preheating", fan_boost_help: "Runs continuously at this speed while learned preheating warms the room before a warmer block. Needs learning.", fan_boost_speed: "Preheat speed (%)",
    fan_occupancy: "Stop while the room is empty", fan_occupancy_help: "Uses the room occupancy sensor (after its delays).",
    fan_quiet: "Quiet hours", fan_quiet_help: "No fan in this time, e.g. in the bedroom at night. May go past midnight.", fan_quiet_to: "to",
    fan_manual: "Leave alone after a manual change (min)", fan_manual_help: "When you switch or change the fan yourself, Thermoplan does not touch it for this long. 0 = apply again at once.",
    fan_hint_entity: "Choose a fan.", fan_hint_no_direction: "This fan cannot change its direction in Home Assistant; the direction is not set.",
    fan_hint_no_speed: "This fan has no speed setting; it is only switched on and off.", fan_hint_preset: "This fan does not list the chosen preset; the speed is used.",
    fan_hint_interval: "The on time must be shorter than the interval.", fan_hint_quiet: "Quiet hours need different start and end times.",
    fan_hint_occupancy: "Room occupancy is switched off for this room, so this has no effect.",
    fan_hint_boost: "Learning is switched off (Learning tab or this room), so preheating never happens.",
  },
  {
    tab_rooms: "Räume", new_room: "Neuer Raum", no_rooms_yet: "Noch keine Räume.",
    room_general: "Raum", room_name: "Name", room_climate: "Thermostat",
    room_climate_help: "Das zu steuernde Thermostat, z. B. die Better-Thermostat-Entität.",
    room_override: "Dauer manueller Änderung (Min.)",
    room_override_help: "Wie lange eine manuelle Änderung am Thermostat respektiert wird, bevor wieder der Zeitplan gilt. 0 = nie.",
    room_off: "Verhalten bei Aus", room_off_mode: "Wenn der Raum aus sein soll",
    off_hvac: "Thermostat ausschalten", off_fixed: "Feste Temperatur setzen",
    room_off_target: "Aus-Temperatur (°C)",
    room_off_target_help: "Manche Thermostate akzeptieren nur 4,5 als Aus.",
    room_windows: "Fenstersensoren", room_windows_help: "Optional. Nur nötig, wenn das Thermostat Fenster nicht selbst behandelt (z. B. ohne Better Thermostat). Der Raum ist aus, solange ein gewählter Sensor offen ist. Fenster- und Türsensoren werden angezeigt; über die Suche findest du jeden anderen Binärsensor.",
    entity_search: "Nach Name oder Entitäts-ID suchen", entity_none_found: "Nichts gefunden.",
    rf_more_climates: "Weitere Thermostate in diesem Raum", rf_more_climates_help: "Jedes Thermostat des Raums bekommt dieselbe Zieltemperatur. Leer lassen, wenn der Raum nur eines hat.",
    rf_sensor: "Raumtemperatur-Sensor", rf_sensor_help: "Ein externer Sensor für die echte Raumtemperatur. Wird für Übersicht, Warnungen und Lernen statt der Messung des Thermostats genutzt.",
    rf_sensor_entity: "Sensor", rf_occ_present_after: "nach (Min.)", rf_occ_absent_after: "nach (Min.)",
    room_cutoff: "Außentemperatur-Abschaltung", room_cutoff_scope: "Verwenden",
    scope_global: "Globale Einstellungen", scope_room: "Nur Einstellungen für diesen Raum", scope_off: "Deaktiviert",
    save_room: "Raum speichern", delete_room: "Raum löschen", confirm_delete_room: "Diesen Raum löschen? Gelerntes und die Heizstatistik des Raums werden mitgelöscht.",
    room_saved: "Gespeichert. Die Integration lädt gleich neu.",
    r_outdoor_sensor: "Außentemperatursensor", r_weather: "Wetter-Entität (Fallback)",
    r_threshold: "Feste Außentemperatur (°C)", r_threshold_help: "Optional. Leer = aktuelle Solltemperatur dieses Raums.",
    r_off_after: "Ausschalten nach (Min.)", r_on_after: "Wieder einschalten nach (Min.)", r_offset: "Versatz (°C)",
    choose: "— wählen —",
    rf_adjust: "Raumanpassung", rf_adjust_help: "Diesen Raum wärmer oder kühler als im Zeitplan machen, z. B. -1 °C im Schlafzimmer. Gilt für jede Heiz-Solltemperatur; Aus bleibt Aus.",
    rf_adjust_value: "Anpassung (°C)",
    rf_limits: "Temperaturgrenzen", rf_limits_help: "Die Solltemperatur dieses Raums bleibt in einem Bereich, egal was der Zeitplan sagt. Feld leer lassen = keine Grenze.",
    rf_min: "Minimum (°C)", rf_max: "Maximum (°C)",
    rf_occ: "Raumbelegung", rf_occ_help: "Ein Anwesenheits- oder Bewegungssensor für diesen Raum. Lege fest, was passiert, wenn jemand im Raum ist und wenn niemand da ist.",
    rf_occ_entity: "Sensor", rf_occ_present: "Wenn jemand im Raum ist", rf_occ_absent: "Wenn der Raum leer ist",
    occ_none: "Nichts tun", occ_offset: "Erhöhen / senken um", occ_profile: "Plan des Profils verwenden", occ_schedule: "Zeitplan verwenden",
    rf_window: "Fensterverhalten", rf_window_help: "Was passieren soll, solange ein Fenster offen ist. Better Thermostat kann das weiter selbst tun: wähle Nur beobachten, um nur zu protokollieren.",
    rf_window_mode: "Solange ein Fenster offen ist", win_off: "Thermostat ausschalten", win_lower: "Auf eine Temperatur absenken", win_observe: "Nur beobachten (Protokoll)",
    rf_window_target: "Abgesenkte Temperatur (°C)", rf_window_delay: "Reagieren nach (Min.)", rf_window_delay_help: "Das Fenster muss so lange offen sein, bevor Thermoplan reagiert. 0 = sofort.",
    rf_window_long: "Melden nach (Min.)", rf_window_long_help: "Eine Warnung ins Protokoll schreiben, wenn ein Fenster so lange offen bleibt (in jedem Modus). 0 = nie.",
    rf_window_notify: "Zusätzlich benachrichtigen", rf_window_notify_help: "Wird mit den Benachrichtigungs-Einstellungen im Tab Einstellungen gesendet (dort unter \"Senden über\" dein Handy wählen).", rf_window_notify_off: "Benachrichtigungen sind im Tab Einstellungen ausgeschaltet, deshalb wird noch nichts gesendet.",
    rf_real: "Echtes Thermostat", rf_real_help: "Das Gerät hinter Better Thermostat. Seine tatsächliche Einstellung steht in der Übersicht neben dem Raum, so siehst du, was Better Thermostat wirklich gesendet hat.",
    rf_real_entity: "Thermostat",
    rf_fan: "Ventilator", rf_fan_help: "Ein Deckenventilator, der die warme Luft unter der Decke wieder nach unten bringt. Thermoplan lässt ihn nur in der Heizperiode laufen und stoppt ihn, solange ein Fenster offen ist, bei Abwesenheit und wenn der Raum aus ist. Außerhalb der Heizperiode bleibt er unberührt.",
    fan_entity: "Ventilator", fan_trigger: "Läuft", fan_trigger_season: "Immer wenn der Raum nach Plan heizt", fan_trigger_heating: "Nur während der Raum wirklich heizt",
    fan_run_on: "Nachlauf nach dem Heizen (Min.)", fan_run_on_help: "Die warme Luft ist nach dem Heizen noch eine Weile unter der Decke.",
    fan_pattern: "Muster", fan_continuous: "Durchgehend", fan_interval: "Intervall", fan_on: "An für (Min.)", fan_every: "alle (Min.)",
    fan_interval_help: "Richtet sich nach der Uhr, z. B. 10 alle 30 = um :00 und :30 für 10 Minuten an.",
    fan_speed: "Geschwindigkeit (%)", fan_preset: "Voreinstellung", fan_preset_none: "— Geschwindigkeit verwenden —",
    fan_direction: "Richtung", fan_dir_keep: "Nicht ändern", fan_dir_forward: "Vorwärts", fan_dir_reverse: "Rückwärts",
    fan_direction_help: "Im Wintermodus bläst er die Luft nach oben zur Decke, so kommt die warme Luft an den Wänden entlang ohne Zugluft herunter. Ob das vorwärts oder rückwärts ist, hängt vom Ventilator ab: einmal zuschauen.", fan_dir_now: "jetzt",
    fan_low: "Auch bei abgesenkter Temperatur", fan_low_help: "Aus: Der Ventilator stoppt, solange die Solltemperatur des Raums unter der Temperatur rechts liegt (z. B. nachts).", fan_min_target: "Abgesenkt unter (°C)",
    fan_boost: "Schneller beim Vorheizen", fan_boost_help: "Läuft durchgehend mit dieser Geschwindigkeit, während gelerntes Vorheizen den Raum vor einem wärmeren Block aufheizt. Braucht das Lernen.", fan_boost_speed: "Geschwindigkeit beim Vorheizen (%)",
    fan_occupancy: "Stoppen, wenn der Raum leer ist", fan_occupancy_help: "Nutzt den Belegungssensor des Raums (nach seinen Verzögerungen).",
    fan_quiet: "Ruhezeit", fan_quiet_help: "In dieser Zeit kein Ventilator, z. B. nachts im Schlafzimmer. Darf über Mitternacht gehen.", fan_quiet_to: "bis",
    fan_manual: "Nach manueller Änderung in Ruhe lassen (Min.)", fan_manual_help: "Wenn du den Ventilator selbst schaltest oder änderst, rührt Thermoplan ihn so lange nicht an. 0 = sofort wieder anwenden.",
    fan_hint_entity: "Wähle einen Ventilator.", fan_hint_no_direction: "Dieser Ventilator kann seine Richtung in Home Assistant nicht ändern; die Richtung wird nicht gesetzt.",
    fan_hint_no_speed: "Dieser Ventilator hat keine Geschwindigkeit; er wird nur ein- und ausgeschaltet.", fan_hint_preset: "Dieser Ventilator kennt die gewählte Voreinstellung nicht; die Geschwindigkeit wird verwendet.",
    fan_hint_interval: "Die An-Zeit muss kürzer als das Intervall sein.", fan_hint_quiet: "Beginn und Ende der Ruhezeit müssen verschieden sein.",
    fan_hint_occupancy: "Die Raumbelegung ist für diesen Raum ausgeschaltet, das hat also keine Wirkung.",
    fan_hint_boost: "Das Lernen ist ausgeschaltet (Tab Lernen oder dieser Raum), deshalb wird nie vorgeheizt.",
  },
);

const DEFAULTS = {
  name: "", climate_entity: "", override_minutes: 60, off_mode: "hvac_off", off_target: 4.5,
  window_sensors: [], cutoff_scope: "global", outdoor_sensor: null, weather_entity: null, threshold: null,
  off_after_minutes: 30, on_after_minutes: 10, offset: 0,
  adjust_enabled: false, adjust: 0, limits_enabled: false, min_temp: null, max_temp: null,
  occupancy_enabled: false, occupancy_entity: null, occ_present_type: "none", occ_present_value: null,
  occ_absent_type: "none", occ_absent_value: null,
  window_enabled: true, window_mode: "off", window_target: 15, window_open_delay: 0, window_too_long: 0, window_notify: false,
  real_enabled: false, real_entity: null, learn_enabled: true,
  extra_climates: [], temp_sensor_enabled: false, temp_sensor: null, occ_present_delay: 0, occ_absent_delay: 0,
  ...FAN_DEFAULTS,
};

const toNum = (v) => (v === null || v === undefined || v === "" ? null : Number(v));

// Checkbox list with a search box: friendly name + entity id, A-Z. Typing filters in place (no
// re-render, so the input keeps focus); a query also finds entities the filter leaves out.
function entityChecklist(hass, T, { prefix, filter, exclude = [], get, set, height = 200 }) {
  const list = h("div", { class: "entity-list", style: `display:flex;flex-direction:column;gap:2px;max-height:${height}px;overflow:auto` });
  const fill = (query) => {
    const options = entityOptions(hass.states, { prefix, filter, selected: get(), query, exclude });
    list.replaceChildren(...(options.length ? options.map((o) => h("label", { style: "display:flex;gap:6px;align-items:baseline" },
      h("input", { type: "checkbox", checked: get().includes(o.id), onchange: (ev) => {
        set(ev.target.checked ? [...get(), o.id] : get().filter((x) => x !== o.id));
      } }),
      h("span", {}, o.name, o.name !== o.id ? h("span", { class: "muted" }, " " + o.id) : null)))
      : [h("div", { class: "muted" }, T("entity_none_found"))]));
  };
  fill("");
  return h("div", { style: "display:flex;flex-direction:column;gap:6px" },
    h("input", { type: "text", placeholder: T("entity_search"), oninput: (ev) => fill(ev.target.value) }), list);
}

export function renderRooms({ state, T, call, getHass, load, render }) {
  const hass = getHass();
  const rooms = state.data.rooms;
  if (!state.roomDraft && state.roomId !== "new" && rooms.length) {
    state.roomId = rooms[0].id; // open the first room right away
    state.roomDraft = { ...DEFAULTS, ...rooms[0] };
  }

  const list = h("div", { class: "list" },
    ...rooms.map((room) => h("button", { class: "chip" + (room.id === state.roomId ? " active" : ""),
      onclick: () => { state.roomId = room.id; state.roomDraft = { ...DEFAULTS, ...room }; state.message = null; render(); } }, room.name)),
    h("button", { class: "chip" + (state.roomId === "new" ? " active" : ""), onclick: () => {
      state.roomId = "new"; state.roomDraft = { ...DEFAULTS }; state.message = null; render();
    } }, "+ " + T("new_room")));
  if (!rooms.length && state.roomId !== "new") list.prepend(h("div", { class: "empty" }, T("no_rooms_yet")));

  let detail = h("div", {});
  const d = state.roomDraft;
  if (d) {
    const num = (key, attrs = {}) => h("input", { type: "number", value: d[key] ?? "",
      onchange: (ev) => { d[key] = ev.target.value === "" ? null : Number(ev.target.value); }, ...attrs });
    const select = (key, options, rerender = true) => h("select", { onchange: (ev) => { d[key] = ev.target.value; if (rerender) render(); } },
      ...options.map(([value, label]) => h("option", { value, selected: d[key] === value }, label)));

    const profiles = state.data.profiles, scheduleNames = Object.keys(state.data.schedules).sort();
    const actionControl = (typeKey, valueKey) => h("div", { class: "inline" },
      h("select", { class: "short", onchange: (ev) => { d[typeKey] = ev.target.value; d[valueKey] = null; render(); } },
        ...[["none", T("occ_none")], ["offset", T("occ_offset")], ["profile", T("occ_profile")], ["schedule", T("occ_schedule")]]
          .map(([v, l]) => h("option", { value: v, selected: d[typeKey] === v }, l))),
      d[typeKey] === "offset" ? [num(valueKey, { step: 0.5, style: "width:80px" }), "°C"] : null,
      d[typeKey] === "profile" ? h("select", { class: "short", onchange: (ev) => { d[valueKey] = ev.target.value; } },
        h("option", { value: "" }, T("choose")), ...profiles.map((p) => h("option", { value: p, selected: d[valueKey] === p }, p))) : null,
      d[typeKey] === "schedule" ? h("select", { class: "short", onchange: (ev) => { d[valueKey] = ev.target.value; } },
        h("option", { value: "" }, T("choose")), ...scheduleNames.map((n) => h("option", { value: n, selected: d[valueKey] === n }, n))) : null);

    const check = (key, rerender = false) => h("input", { type: "checkbox", checked: !!d[key], onchange: (ev) => { d[key] = ev.target.checked; if (rerender) render(); } });
    const time = (key) => h("input", { type: "time", value: minutesToTime(d[key]), style: "width:110px",
      onchange: (ev) => { const m = timeToMinutes(ev.target.value); if (m !== null) d[key] = m; render(); } });
    const caps = fanCapabilities(d.fan_entity ? hass.states[d.fan_entity] : undefined);
    const learningOn = !!state.data.settings.features?.learning?.enabled;
    const hints = fanHints(d, caps, { learningOn });
    const fanCard = featureCard(T("rf_fan"), T("rf_fan_help"), !!d.fan_enabled, (v) => { d.fan_enabled = v; render(); },
      hints.length ? h("div", { class: "warnbox" }, ...hints.map((k) => h("div", {}, T(k)))) : null,
      fieldRow(T("fan_entity"), null, entitySelect(hass, "fan.", d.fan_entity, (v) => { d.fan_entity = v; render(); })),
      fieldRow(T("fan_trigger"), null, select("fan_trigger", [["season", T("fan_trigger_season")], ["heating", T("fan_trigger_heating")]])),
      d.fan_trigger === "heating" ? fieldRow(T("fan_run_on"), T("fan_run_on_help"), num("fan_run_on", { min: 0, max: 120, step: 1 })) : null,
      fieldRow(T("fan_pattern"), d.fan_on_minutes > 0 ? T("fan_interval_help") : null, [
        h("select", { class: "short", onchange: (ev) => { d.fan_on_minutes = ev.target.value === "interval" ? 10 : 0; render(); } },
          h("option", { value: "continuous", selected: !(d.fan_on_minutes > 0) }, T("fan_continuous")),
          h("option", { value: "interval", selected: d.fan_on_minutes > 0 }, T("fan_interval"))),
        ...(d.fan_on_minutes > 0 ? [
          h("span", { class: "inline" }, T("fan_on"), num("fan_on_minutes", { min: 1, max: 239, step: 1, style: "width:70px", onchange: (ev) => { d.fan_on_minutes = ev.target.value === "" ? 0 : Number(ev.target.value); render(); } })),
          h("span", { class: "inline" }, T("fan_every"), num("fan_every_minutes", { min: 2, max: 240, step: 1, style: "width:70px", onchange: (ev) => { d.fan_every_minutes = Number(ev.target.value); render(); } })),
        ] : []),
      ]),
      caps.presets.length ? fieldRow(T("fan_preset"), null, h("select", { onchange: (ev) => { d.fan_preset = ev.target.value || null; render(); } },
        h("option", { value: "" }, T("fan_preset_none")), ...caps.presets.map((p) => h("option", { value: p, selected: d.fan_preset === p }, p)))) : null,
      caps.speed || !caps.known ? fieldRow(T("fan_speed"), null, num("fan_speed", { min: 1, max: 100, step: 1 })) : null,
      fieldRow(T("fan_direction"), T("fan_direction_help"), [
        h("select", { onchange: (ev) => { d.fan_direction = ev.target.value || null; render(); } },
          ...[["", T("fan_dir_keep")], ["forward", T("fan_dir_forward")], ["reverse", T("fan_dir_reverse")]]
            .map(([v, l]) => h("option", { value: v, selected: (d.fan_direction || "") === v }, l))),
        caps.current_direction ? h("span", { class: "muted" }, ` ${T("fan_dir_now")}: ${T("fan_dir_" + caps.current_direction)}`) : null,
      ]),
      fieldRow(T("fan_low"), T("fan_low_help"), [check("fan_low_target_run"),
        h("span", { class: "inline" }, T("fan_min_target"), num("fan_min_target", { min: 5, max: 30, step: 0.5, style: "width:80px" }))]),
      fieldRow(T("fan_boost"), T("fan_boost_help"), [check("fan_boost_enabled", true),
        d.fan_boost_enabled ? h("span", { class: "inline" }, T("fan_boost_speed"), num("fan_boost_speed", { min: 1, max: 100, step: 1, style: "width:70px" })) : null]),
      fieldRow(T("fan_occupancy"), T("fan_occupancy_help"), check("fan_occupancy", true)),
      fieldRow(T("fan_quiet"), T("fan_quiet_help"), [check("fan_quiet_enabled", true),
        ...(d.fan_quiet_enabled ? [time("fan_quiet_start"), T("fan_quiet_to"), time("fan_quiet_end")] : [])]),
      fieldRow(T("fan_manual"), T("fan_manual_help"), num("fan_manual_minutes", { min: 0, max: 1440, step: 5 })));

    const checkboxes = entityChecklist(hass, T, { prefix: "binary_sensor.", filter: isOpening,
      get: () => d.window_sensors, set: (v) => { d.window_sensors = v; } });

    const cards = [
      card(T("room_general"), null,
        fieldRow(T("room_name"), null, h("input", { type: "text", value: d.name, oninput: (ev) => { d.name = ev.target.value; } })),
        fieldRow(T("room_climate"), T("room_climate_help"), entitySelect(hass, "climate.", d.climate_entity, (v) => { d.climate_entity = v || ""; render(); })),
        fieldRow(T("rf_more_climates"), T("rf_more_climates_help"), entityChecklist(hass, T, { prefix: "climate.", exclude: [d.climate_entity], height: 160,
          get: () => d.extra_climates, set: (v) => { d.extra_climates = v; } })),
        fieldRow(T("room_override"), T("room_override_help"), num("override_minutes", { min: 0, step: 5 }))),
      featureCard(T("rf_sensor"), T("rf_sensor_help"), !!d.temp_sensor_enabled, (v) => { d.temp_sensor_enabled = v; render(); },
        fieldRow(T("rf_sensor_entity"), null, entitySelect(hass, "sensor.", d.temp_sensor, (v) => { d.temp_sensor = v; }, (st) => st.attributes.device_class === "temperature"))),
      card(T("room_off"), null,
        fieldRow(T("room_off_mode"), null, select("off_mode", [["hvac_off", T("off_hvac")], ["fixed", T("off_fixed")]])),
        d.off_mode === "fixed" ? fieldRow(T("room_off_target"), T("room_off_target_help"), num("off_target", { step: 0.5, min: 0 })) : null),
      featureCard(T("rf_window"), T("rf_window_help"), d.window_enabled !== false, (v) => { d.window_enabled = v; render(); },
        h("div", { class: "muted", style: "margin-bottom:6px" }, T("room_windows_help")), checkboxes,
        fieldRow(T("rf_window_mode"), null, select("window_mode", [["off", T("win_off")], ["lower", T("win_lower")], ["observe", T("win_observe")]])),
        d.window_mode === "lower" ? fieldRow(T("rf_window_target"), null, num("window_target", { step: 0.5, min: 4 })) : null,
        d.window_mode !== "observe" ? fieldRow(T("rf_window_delay"), T("rf_window_delay_help"), num("window_open_delay", { min: 0, step: 1 })) : null,
        fieldRow(T("rf_window_long"), T("rf_window_long_help"), num("window_too_long", { min: 0, step: 1 })),
        fieldRow(T("rf_window_notify"), state.data.settings.notify_enabled ? T("rf_window_notify_help") : T("rf_window_notify_off"), h("input", { type: "checkbox", checked: !!d.window_notify, onchange: (ev) => { d.window_notify = ev.target.checked; } }))),
      featureCard(T("rf_adjust"), T("rf_adjust_help"), !!d.adjust_enabled, (v) => { d.adjust_enabled = v; render(); },
        fieldRow(T("rf_adjust_value"), null, num("adjust", { step: 0.5 }))),
      featureCard(T("rf_limits"), T("rf_limits_help"), !!d.limits_enabled, (v) => { d.limits_enabled = v; render(); },
        fieldRow(T("rf_min"), null, num("min_temp", { step: 0.5 })), fieldRow(T("rf_max"), null, num("max_temp", { step: 0.5 }))),
      featureCard(T("rf_occ"), T("rf_occ_help"), !!d.occupancy_enabled, (v) => { d.occupancy_enabled = v; render(); },
        fieldRow(T("rf_occ_entity"), null, entitySelect(hass, ["binary_sensor.", "input_boolean.", "person.", "group."], d.occupancy_entity, (v) => { d.occupancy_entity = v; }, undefined, { prefer: { classes: ["occupancy", "presence", "motion"], domains: ["person"] } })),
        fieldRow(T("rf_occ_present"), null, [actionControl("occ_present_type", "occ_present_value"), h("span", { class: "inline" }, T("rf_occ_present_after"), num("occ_present_delay", { min: 0, step: 1, style: "width:70px" }))]),
        fieldRow(T("rf_occ_absent"), null, [actionControl("occ_absent_type", "occ_absent_value"), h("span", { class: "inline" }, T("rf_occ_absent_after"), num("occ_absent_delay", { min: 0, step: 1, style: "width:70px" }))])),
      featureCard(T("ln_room_title"), T("ln_room_help"), d.learn_enabled !== false, (v) => { d.learn_enabled = v; render(); }),
      featureCard(T("rf_real"), T("rf_real_help"), !!d.real_enabled, (v) => { d.real_enabled = v; render(); },
        fieldRow(T("rf_real_entity"), null, entitySelect(hass, "climate.", d.real_entity, (v) => { d.real_entity = v; }))),
      fanCard,
      card(T("room_cutoff"), null,
        fieldRow(T("room_cutoff_scope"), null, select("cutoff_scope", [["global", T("scope_global")], ["room", T("scope_room")], ["off", T("scope_off")]])),
        ...(d.cutoff_scope === "room" ? [
          fieldRow(T("r_outdoor_sensor"), null, entitySelect(hass, "sensor.", d.outdoor_sensor, (v) => { d.outdoor_sensor = v; }, (st) => st.attributes.device_class === "temperature")),
          fieldRow(T("r_weather"), null, entitySelect(hass, "weather.", d.weather_entity, (v) => { d.weather_entity = v; })),
          fieldRow(T("r_threshold"), T("r_threshold_help"), num("threshold", { step: 0.5 })),
          fieldRow(T("r_off_after"), null, num("off_after_minutes", { min: 0, step: 5 })),
          fieldRow(T("r_on_after"), null, num("on_after_minutes", { min: 0, step: 5 })),
          fieldRow(T("r_offset"), null, num("offset", { step: 0.5 })),
        ] : [])),
      saveBar(state, "room", d, T("save_room"), async () => {
          const data = {
            climate_entity: d.climate_entity, off_mode: d.off_mode, off_target: Number(d.off_target ?? 4.5),
            override_minutes: Math.round(Number(d.override_minutes ?? 60)), window_sensors: d.window_sensors,
            cutoff_scope: d.cutoff_scope, outdoor_sensor: d.outdoor_sensor || null, weather_entity: d.weather_entity || null,
            threshold: d.threshold === null || d.threshold === undefined ? null : Number(d.threshold),
            off_after_minutes: Math.round(Number(d.off_after_minutes ?? 30)), on_after_minutes: Math.round(Number(d.on_after_minutes ?? 10)),
            offset: Number(d.offset ?? 0),
            adjust_enabled: !!d.adjust_enabled, adjust: Number(d.adjust ?? 0),
            limits_enabled: !!d.limits_enabled, min_temp: toNum(d.min_temp), max_temp: toNum(d.max_temp),
            occupancy_enabled: !!d.occupancy_enabled, occupancy_entity: d.occupancy_entity || null,
            occ_present_type: d.occ_present_type, occ_present_value: d.occ_present_value ?? null,
            occ_absent_type: d.occ_absent_type, occ_absent_value: d.occ_absent_value ?? null,
            window_enabled: d.window_enabled !== false, window_mode: d.window_mode, window_target: Number(d.window_target ?? 15),
            window_open_delay: Math.round(Number(d.window_open_delay ?? 0)), window_too_long: Math.round(Number(d.window_too_long ?? 0)),
            window_notify: !!d.window_notify, real_enabled: !!d.real_enabled, real_entity: d.real_entity || null,
            learn_enabled: d.learn_enabled !== false,
            extra_climates: d.extra_climates.filter((id) => id !== d.climate_entity),
            temp_sensor_enabled: !!d.temp_sensor_enabled, temp_sensor: d.temp_sensor || null,
            occ_present_delay: Math.round(Number(d.occ_present_delay ?? 0)), occ_absent_delay: Math.round(Number(d.occ_absent_delay ?? 0)),
            ...fanPayload(d),
          };
          try {
            const result = await hass.callWS({ type: "thermoplan/save_room", ...(state.roomId !== "new" ? { room_id: state.roomId } : {}),
              name: (d.name || "").trim(), data });
            state.roomId = result.room_id;
            markSaved(state, "room", d);
            state.message = T("room_saved");
            state.error = false;
          } catch (err) {
            state.message = errText(err);
            state.error = true;
          }
          render();
          setTimeout(load, 1500); // the entry reloads after a room change
        },
        ...(state.roomId !== "new" ? [h("button", { class: "btn secondary", onclick: async () => {
          if (!confirm(T("confirm_delete_room"))) return;
          await call({ type: "thermoplan/delete_room", room_id: state.roomId });
          state.roomId = null; state.roomDraft = null;
          setTimeout(load, 1500);
        } }, T("delete_room"))] : [])),
    ];
    detail = h("div", {}, ...cards);
  }
  return h("div", { class: "split" }, list, detail);
}
