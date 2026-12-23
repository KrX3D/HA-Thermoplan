// Settings and Schedy import tabs.
import { addStrings, h, errText } from "./thermoplan-common.js";
import { seasonPicker } from "./thermoplan-season.js";
import { entityOptions } from "./thermoplan-entity-logic.js";
import { householdStates } from "./thermoplan-presence-logic.js";

addStrings(
  {
    tab_settings: "Settings", tab_import: "Import / Export",
    season: "Heating season", season_help: "Outside this period all rooms stay off.",
    away: "Away", away_help: "Set \"Away until\" or \"Days away\" on the Overview. While away, rooms follow the profile below, or stay off.",
    away_reset: "Heating resumes at", away_reset_help: "Time of day on the return date.",
    away_profile: "Profile while away", away_profile_help: "e.g. a basic-warmth profile. \"All off\" switches every room off.",
    away_profile_none: "All off",
    presence: "Presence", presence_help: "Switch profile when the state of the chosen people changes. Choose nobody to disable. Several people count together: the first one home, the last one gone. Optionally limit a rule to a change from a certain state and wait some minutes first: \"from work, to away, after 90 min\" starts pre-warming shortly before you arrive. If you arrive earlier, the home rule applies at once. With several people this only starts when everyone was at work.",
    rule_from: "from", rule_to: "to", rule_any: "any state", rule_after: "after (min)",
    persons: "People", persons_help: "While nobody is home and somebody's location is unknown, the profile stays as it is. Do not choose people without a working tracker.",
    household_home: "Someone home", household_not_home: "Everyone away", household_everyone: "Everyone",
    entity_search: "Search by name or entity ID", entity_none_found: "Nothing found.",
    when_state: "State", switch_to: "Profile", add_rule: "Add rule",
    cutoff: "Outdoor cutoff", cutoff_help: "Switch heating off when it is warm outside. Rooms can use these settings or their own.",
    cutoff_enabled: "Enabled", outdoor_sensor: "Outdoor temperature sensor",
    outdoor_sensor_help: "Used first. Only temperature sensors are listed.",
    weather_entity: "Weather entity (fallback)", weather_entity_help: "Used only if the outdoor sensor is unavailable.",
    threshold: "Fixed outdoor temperature", threshold_help: "Optional. Empty = use each room's current target temperature.",
    off_after: "Turn off after (min)", off_after_help: "Outdoor temperature stays at or above the limit this long.",
    on_after: "Turn on again after (min)", on_after_help: "Outdoor temperature stays below the limit this long.",
    offset: "Offset (°C)", offset_help: "Added to the limit before comparing.",
    save_settings: "Save settings",
    wa: "Warnings", wa_help: "Report problems in the log, the Problem sensor and on the Overview.",
    wa_unreach: "Target not reached after (h)", wa_unreach_help: "A room that stays more than 1 °C below its target for this long.",
    wa_unavail: "Thermostat unavailable for (min)", wa_unavail_help: "Applies to the room thermostat and to the real thermostat, if set in the room.", wa_mismatch: "Real thermostat differs by (°C)", wa_mismatch_help: "The device behind Better Thermostat is set differently for 30 minutes. Needs the real thermostat in the room settings. Skipped while Better Thermostat moves the setpoint itself to control the valve. Also reported: Better Thermostat asks for at least 80 % valve for 60 minutes, but the device neither opens its valve nor raises its setpoint.",
    wa_notify: "Also send a notification", wa_notify_help: "Uses the notification settings below.",
    wa_battery: "Low battery", wa_battery_help: "Checks the room thermostats, the real thermostat and the radiator thermostats Better Thermostat controls: battery attributes and the battery or voltage entities of their devices. Reported after 30 minutes.",
    wa_battery_percent: "Low below (%)", wa_battery_voltage: "Low below (V)", wa_battery_voltage_help: "For devices that only report a voltage, e.g. Homematic IP with 2 x AA (3 V new).",
    fr: "Frost protection", fr_help: "Heats a room that is switched off or set very low when it gets too cold, e.g. outside the heating season or while you are away, and warns you. It cannot switch on the boiler and does not work while Home Assistant is down.",
    fr_min: "Minimum room temperature (°C)", fr_min_help: "5 to 15 °C. After 10 minutes below it the room is heated to 1 °C more, for at least 30 minutes. The lowest reading of the room counts. Not while a window is open, and a thermostat you switched off yourself during an active schedule stays off; you only get the warning.",
    fr_notify: "Also send a notification", fr_notify_help: "One per cold spell. Uses the notification settings below.", fr_notify_off: "Notifications are switched off below, so you will only see the warning in Home Assistant.",
    bo: "Boost button", bo_help: "The Boost button next to each room on the Overview raises that room by this much for this long. Switch off to hide the buttons.",
    bo_offset: "Raise by (°C)", bo_minutes: "For (min)", bo_fallback: "If the schedule says off, base on (°C)", bo_fallback_help: "Used when a room is switched off by its schedule at the moment you boost it.",
    pd: "Delay when leaving", pd_help: "Wait before switching profile when the person, or the last of several, leaves (not when arriving home). If the state changes back within the delay, nothing happens. Avoids switching on short GPS drop-outs.",
    pd_minutes: "Wait (min)",
    fd: "Free days", fd_help: "Holidays and days off use the blocks of another weekday (default Sunday) instead of their own. Each source has its own switch; switching it off keeps the entity.",
    fd_workday: "Workday sensor", fd_workday_help: "The Workday integration. Off on a normal working weekday means a holiday; weekends are not affected.",
    fd_holiday: "Holiday sensor", fd_holiday_help: "A binary sensor that is on on public holidays.",
    fd_calendar: "Calendar", fd_calendar_help: "A free day when an event with one of these titles is active (comma separated, empty = any event).",
    fd_match: "Event title", fd_weekday: "Free days follow the schedule of", fd_weekday_help: "On a free day the room uses the blocks of this weekday, e.g. Sunday.",
    wd_0: "Monday", wd_1: "Tuesday", wd_2: "Wednesday", wd_3: "Thursday", wd_4: "Friday", wd_5: "Saturday", wd_6: "Sunday",
    ca: "Away from calendar", ca_help: "Away while a calendar event with this title is active, until the event ends. Use a different title than for free days (e.g. Vacation versus Day off) so being at home on a day off does not count as away.",
    ca_entity: "Calendar",
    fc: "Forecast cutoff", fc_help: "Pause heating when today's forecast maximum is warm. Rooms whose outdoor cutoff is switched off are not affected.",
    fc_entity: "Weather entity", fc_max: "Pause from a maximum of (°C)",
    lg: "Log", lg_help: "Events on the Log tab are kept across restarts for this many days.", lg_days: "Keep (days)",
    notify: "Notifications", notify_help: "Used for warnings such as a window that stays open too long. When switched off, warnings only appear in the log.",
    notify_service: "Send via", notify_service_help: "A notify service, e.g. your phone. Without one, a notification appears in Home Assistant.", notify_persistent: "Home Assistant notification",
    import_title: "Import from Schedy",
    import_hint: "Paste your Schedy YAML. Rooms are matched by thermostat entity. Anything that cannot be converted is listed afterwards.",
    create_rooms: "Create missing rooms", import: "Import", report_profiles: "Profiles",
    report_schedules: "Schedules", report_created: "Rooms created", report_matched: "Rooms matched",
    report_skipped: "Rooms skipped", report_warnings: "Not imported / warnings",
    importing: "Importing…", import_done: "Import finished", import_timeout: "No answer from Home Assistant after 30 seconds. Check the Log tab and the Home Assistant log.",
    import_empty: "Paste your Schedy YAML first.",
    preview_title: "Preview - nothing has been imported yet",
    preview_hint: "Press Import to apply this.", preview_failed: "This text cannot be imported",
    checking: "Checking…",
    state_home: "home", state_not_home: "not_home",
  },
  {
    tab_settings: "Einstellungen", tab_import: "Import / Export",
    season: "Heizperiode", season_help: "Außerhalb dieses Zeitraums bleiben alle Räume aus.",
    away: "Abwesenheit", away_help: "\"Abwesend bis\" oder \"Tage abwesend\" in der Übersicht setzen. Während der Abwesenheit gilt das Profil unten oder alles bleibt aus.",
    away_reset: "Heizen startet wieder um", away_reset_help: "Uhrzeit am Rückkehrtag.",
    away_profile: "Profil bei Abwesenheit", away_profile_help: "z. B. ein Grundwärme-Profil. \"Alles aus\" schaltet jeden Raum aus.",
    away_profile_none: "Alles aus",
    presence: "Anwesenheit", presence_help: "Profil wechseln, wenn sich der Zustand der ausgewählten Personen ändert. Niemanden auswählen zum Deaktivieren. Mehrere Personen zählen gemeinsam: der Erste zu Hause, der Letzte weg. Eine Regel kann auf einen Wechsel von einem bestimmten Zustand beschränkt werden und erst nach einigen Minuten greifen: \"von Arbeit, nach unterwegs, nach 90 Min.\" startet das Vorheizen kurz vor deiner Ankunft. Kommst du früher an, gilt die Zuhause-Regel sofort. Bei mehreren Personen startet das nur, wenn alle bei der Arbeit waren.",
    rule_from: "von", rule_to: "nach", rule_any: "beliebiger Zustand", rule_after: "nach (Min.)",
    persons: "Personen", persons_help: "Solange niemand zu Hause ist und der Standort einer Person unbekannt ist, bleibt das Profil unverändert. Personen ohne funktionierenden Tracker nicht auswählen.",
    household_home: "Jemand zu Hause", household_not_home: "Alle weg", household_everyone: "Alle",
    entity_search: "Nach Name oder Entitäts-ID suchen", entity_none_found: "Nichts gefunden.",
    when_state: "Zustand", switch_to: "Profil", add_rule: "Regel hinzufügen",
    cutoff: "Außentemperatur-Abschaltung", cutoff_help: "Heizung ausschalten, wenn es draußen warm ist. Räume können diese oder eigene Einstellungen nutzen.",
    cutoff_enabled: "Aktiv", outdoor_sensor: "Außentemperatursensor",
    outdoor_sensor_help: "Wird zuerst verwendet. Es werden nur Temperatursensoren angezeigt.",
    weather_entity: "Wetter-Entität (Fallback)", weather_entity_help: "Wird nur verwendet, wenn der Außensensor nicht verfügbar ist.",
    threshold: "Feste Außentemperatur", threshold_help: "Optional. Leer = aktuelle Solltemperatur des jeweiligen Raums.",
    off_after: "Ausschalten nach (Min.)", off_after_help: "Außentemperatur bleibt so lange auf oder über der Grenze.",
    on_after: "Wieder einschalten nach (Min.)", on_after_help: "Außentemperatur bleibt so lange unter der Grenze.",
    offset: "Versatz (°C)", offset_help: "Wird vor dem Vergleich zur Grenze addiert.",
    save_settings: "Einstellungen speichern",
    wa: "Warnungen", wa_help: "Probleme im Protokoll, im Problem-Sensor und in der Übersicht melden.",
    wa_unreach: "Ziel nicht erreicht nach (Std.)", wa_unreach_help: "Ein Raum, der so lange mehr als 1 °C unter seinem Ziel bleibt.",
    wa_unavail: "Thermostat nicht verfügbar seit (Min.)", wa_unavail_help: "Gilt für das Raumthermostat und für das echte Thermostat, falls im Raum eingestellt.", wa_mismatch: "Echtes Thermostat weicht ab um (°C)", wa_mismatch_help: "Das Gerät hinter Better Thermostat ist 30 Minuten lang anders eingestellt. Braucht das echte Thermostat in den Raumeinstellungen. Entfällt, solange Better Thermostat den Sollwert selbst zur Ventilsteuerung verstellt. Außerdem gemeldet: Better Thermostat fordert 60 Minuten lang mindestens 80 % Ventil an, aber das Gerät öffnet weder sein Ventil noch hebt es seinen Sollwert an.",
    wa_notify: "Zusätzlich benachrichtigen", wa_notify_help: "Verwendet die Benachrichtigungseinstellungen weiter unten.",
    wa_battery: "Batterie schwach", wa_battery_help: "Prüft die Raumthermostate, das echte Thermostat und die Heizkörperthermostate, die Better Thermostat steuert: Batterie-Attribute und die Batterie- oder Spannungs-Entitäten ihrer Geräte. Gemeldet nach 30 Minuten.",
    wa_battery_percent: "Schwach unter (%)", wa_battery_voltage: "Schwach unter (V)", wa_battery_voltage_help: "Für Geräte, die nur eine Spannung melden, z. B. Homematic IP mit 2 x AA (neu 3 V).",
    fr: "Frostschutz", fr_help: "Heizt einen Raum, der ausgeschaltet oder sehr niedrig eingestellt ist, wenn er zu kalt wird, z. B. außerhalb der Heizperiode oder bei Abwesenheit, und warnt dich. Der Heizkessel kann damit nicht eingeschaltet werden, und ohne laufendes Home Assistant funktioniert es nicht.",
    fr_min: "Mindesttemperatur im Raum (°C)", fr_min_help: "5 bis 15 °C. Nach 10 Minuten darunter wird der Raum auf 1 °C mehr geheizt, mindestens 30 Minuten lang. Es zählt der niedrigste Messwert des Raums. Nicht bei offenem Fenster, und ein Thermostat, das du während eines aktiven Zeitplans selbst ausgeschaltet hast, bleibt aus; dann kommt nur die Warnung.",
    fr_notify: "Auch benachrichtigen", fr_notify_help: "Einmal pro Kälteperiode. Nutzt die Benachrichtigungs-Einstellungen unten.", fr_notify_off: "Benachrichtigungen sind unten ausgeschaltet, die Warnung siehst du daher nur in Home Assistant.",
    bo: "Boost-Knopf", bo_help: "Der Boost-Knopf neben jedem Raum in der Übersicht hebt den Raum um diesen Wert für diese Dauer an. Ausschalten blendet die Knöpfe aus.",
    bo_offset: "Anheben um (°C)", bo_minutes: "Für (Min.)", bo_fallback: "Wenn der Zeitplan aus sagt, ausgehen von (°C)", bo_fallback_help: "Wird verwendet, wenn ein Raum durch den Zeitplan gerade aus ist, während du boostest.",
    pd: "Verzögerung beim Verlassen", pd_help: "Vor dem Profilwechsel warten, wenn die Person oder die letzte von mehreren weggeht (nicht beim Heimkommen). Wechselt der Zustand innerhalb der Zeit zurück, passiert nichts. Verhindert Wechsel durch kurze GPS-Aussetzer.",
    pd_minutes: "Wartezeit (Min.)",
    fd: "Freie Tage", fd_help: "Feiertage und freie Tage verwenden die Blöcke eines anderen Wochentags (Standard Sonntag) statt ihrer eigenen. Jede Quelle hat einen eigenen Schalter; ausgeschaltet bleibt die Entität erhalten.",
    fd_workday: "Arbeitstag-Sensor", fd_workday_help: "Die Workday-Integration. Aus an einem normalen Arbeitstag bedeutet Feiertag; Wochenenden sind nicht betroffen.",
    fd_holiday: "Feiertag-Sensor", fd_holiday_help: "Ein Binärsensor, der an Feiertagen an ist.",
    fd_calendar: "Kalender", fd_calendar_help: "Ein freier Tag, wenn ein Termin mit einem dieser Titel aktiv ist (kommagetrennt, leer = jeder Termin).",
    fd_match: "Termintitel", fd_weekday: "Freie Tage folgen dem Zeitplan von", fd_weekday_help: "An einem freien Tag nutzt der Raum die Blöcke dieses Wochentags, z. B. Sonntag.",
    wd_0: "Montag", wd_1: "Dienstag", wd_2: "Mittwoch", wd_3: "Donnerstag", wd_4: "Freitag", wd_5: "Samstag", wd_6: "Sonntag",
    ca: "Abwesend per Kalender", ca_help: "Abwesend, solange ein Kalendertermin mit diesem Titel aktiv ist, bis der Termin endet. Nimm einen anderen Titel als für freie Tage (z. B. Urlaub statt Frei), damit ein freier Tag zuhause nicht als abwesend zählt.",
    ca_entity: "Kalender",
    fc: "Vorhersage-Abschaltung", fc_help: "Heizung pausieren, wenn das Tagesmaximum der Vorhersage warm ist. Räume mit ausgeschalteter Außentemperatur-Abschaltung sind nicht betroffen.",
    fc_entity: "Wetter-Entität", fc_max: "Pausieren ab einem Maximum von (°C)",
    lg: "Protokoll", lg_help: "Ereignisse im Tab Protokoll bleiben so viele Tage erhalten, auch über Neustarts.", lg_days: "Aufbewahren (Tage)",
    notify: "Benachrichtigungen", notify_help: "Für Warnungen, z. B. wenn ein Fenster zu lange offen bleibt. Ausgeschaltet erscheinen Warnungen nur im Protokoll.",
    notify_service: "Senden über", notify_service_help: "Ein notify-Dienst, z. B. dein Handy. Ohne Auswahl erscheint eine Benachrichtigung in Home Assistant.", notify_persistent: "Home-Assistant-Benachrichtigung",
    import_title: "Aus Schedy importieren",
    import_hint: "Schedy-YAML einfügen. Räume werden über die Thermostat-Entität zugeordnet. Alles, was nicht umgewandelt werden kann, wird danach aufgelistet.",
    create_rooms: "Fehlende Räume anlegen", import: "Importieren", report_profiles: "Profile",
    report_schedules: "Zeitpläne", report_created: "Räume angelegt", report_matched: "Räume zugeordnet",
    report_skipped: "Räume übersprungen", report_warnings: "Nicht importiert / Hinweise",
    importing: "Importiere…", import_done: "Import abgeschlossen", import_timeout: "Keine Antwort von Home Assistant nach 30 Sekunden. Bitte Protokoll-Tab und Home-Assistant-Protokoll prüfen.",
    import_empty: "Bitte zuerst das Schedy-YAML einfügen.",
    preview_title: "Vorschau - noch nichts wurde importiert",
    preview_hint: "Mit Importieren wird das übernommen.", preview_failed: "Dieser Text kann nicht importiert werden",
    checking: "Prüfe…",
    state_home: "zuhause", state_not_home: "unterwegs",
  },
);

export const SETTINGS_STYLE = `
  .card { background: var(--card-background-color); border: 1px solid var(--divider-color);
    border-radius: var(--ha-card-border-radius, 12px); padding: 16px 20px; margin-bottom: 16px; }
  .card > h3 { margin: 0 0 2px; font-size: 1.05em; font-weight: 500; }
  .card > .help { margin: 0 0 12px; color: var(--secondary-text-color); font-size: 0.9em; }
  .field-row { display: grid; grid-template-columns: minmax(160px, 1fr) minmax(180px, 1.2fr); gap: 4px 16px;
    align-items: center; padding: 8px 0; border-top: 1px solid var(--divider-color); }
  .field-row:first-of-type { border-top: none; }
  .field-row .label { font-weight: 500; }
  .field-row .sub { color: var(--secondary-text-color); font-size: 0.85em; font-weight: 400; }
  @media (max-width: 640px) { .field-row { grid-template-columns: 1fr; } }
  .inline { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .summary { color: var(--primary-color); font-weight: 500; font-size: 0.9em; }
  .switch { position: relative; display: inline-block; width: 42px; height: 24px; }
  .switch input { opacity: 0; width: 0; height: 0; }
  .switch span { position: absolute; inset: 0; background: var(--disabled-color, #bdbdbd); border-radius: 24px; cursor: pointer; transition: .2s; }
  .switch span::before { content: ""; position: absolute; height: 18px; width: 18px; left: 3px; top: 3px;
    background: #fff; border-radius: 50%; transition: .2s; }
  .switch input:checked + span { background: var(--primary-color); }
  .switch input:checked + span::before { transform: translateX(18px); }
  textarea { width: 100%; min-height: 220px; box-sizing: border-box; font-family: monospace; padding: 8px;
    color: var(--primary-text-color); background: var(--secondary-background-color);
    border: 1px solid var(--divider-color); border-radius: 6px; }
  .report ul { margin: 4px 0 12px 18px; padding: 0; }
  .report .warn { color: var(--warning-color, #ef6c00); }
  .savebar { position: sticky; bottom: 0; padding: 12px 16px; margin-top: 8px; background: var(--card-background-color);
    border: 1px solid var(--divider-color); border-radius: var(--ha-card-border-radius, 12px); }
  .field-row > div { min-width: 0; }
  .field-row .inline.src select, .field-row .inline.src input[type=text] { width: auto; flex: 1 1 160px; }
  .feature-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
  .feature-head h3 { margin: 0; font-size: 1.05em; font-weight: 500; }
  .card.feature.off .field-row { opacity: 0.5; }
  .card.feature.off .help { opacity: 0.7; }
  .muted { color: var(--secondary-text-color); font-size: 0.85em; }
  .field-row .inline { min-width: 0; }
  .field-row select.short { width: auto; min-width: 150px; flex: 0 0 auto; }
  .field-row select, .field-row input[type=text] { width: 100%; min-width: 0; max-width: 100%; box-sizing: border-box; }
  .picker { position: relative; flex: 1 1 160px; min-width: 0; width: 100%; }
  .picker-btn { width: 100%; text-align: left; padding: 6px 8px; font: inherit; color: var(--primary-text-color); cursor: pointer;
    background: var(--secondary-background-color); border: 1px solid var(--divider-color); border-radius: 6px; }
  .pk-name { display: block; white-space: normal; overflow-wrap: anywhere; }
  .pk-id { display: block; font-size: 0.8em; color: var(--secondary-text-color); }
  .pk-none { color: var(--secondary-text-color); }
  .picker-pop { position: absolute; left: 0; right: 0; top: calc(100% + 4px); z-index: 30; padding: 8px; border-radius: 8px;
    background: var(--card-background-color); border: 1px solid var(--divider-color); box-shadow: 0 6px 24px rgba(0,0,0,.4); }
  .picker-pop[hidden] { display: none; }
  .picker-pop > input[type=text] { width: 100%; box-sizing: border-box; margin-bottom: 6px; }
  .picker-chips { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 6px; }
  .picker-chips .chip { padding: 2px 10px; font-size: 0.8em; }
  .picker-list { max-height: 280px; overflow-y: auto; }
  .picker-item { display: block; width: 100%; text-align: left; padding: 6px 8px; border: none; border-radius: 6px; background: none;
    font: inherit; color: var(--primary-text-color); cursor: pointer; }
  .picker-item:hover { background: var(--secondary-background-color); }
  .picker-item.selected { background: var(--primary-color); color: #fff; }
  .picker-item.selected .pk-id { color: #fff; opacity: 0.8; }
`;

const lang = (hass) => ((hass?.language || "en").startsWith("de") ? "de" : "en");

function entityIds(hass, prefix, filter = () => true) {
  const prefixes = Array.isArray(prefix) ? prefix : [prefix];
  return Object.keys(hass.states)
    .filter((id) => prefixes.some((p) => id.startsWith(p)) && filter(hass.states[id]))
    .sort((a, b) => (hass.states[a].attributes.friendly_name || a).localeCompare(hass.states[b].attributes.friendly_name || b));
}

// Entity picker like the one in Home Assistant: a button that opens a searchable list. The list always
// shows every choice (the current one is highlighted); chips narrow it by domain or device class.
export function entitySelect(hass, prefix, value, onchange, filter, opts = {}) {
  const de = lang(hass) === "de";
  const ids = entityIds(hass, prefix, filter);
  if (value && !ids.includes(value)) ids.unshift(value);
  const name = (id) => hass.states[id]?.attributes?.friendly_name || id;
  const klass = (id) => hass.states[id]?.attributes?.device_class || "";
  const domain = (id) => id.split(".")[0];
  const prefixes = Array.isArray(prefix) ? prefix : [prefix];
  const prefer = opts.prefer ? (id) => (opts.prefer.classes || []).includes(klass(id)) || (opts.prefer.domains || []).includes(domain(id)) : null;
  const hasPrefer = prefer && ids.some(prefer);
  let chip = hasPrefer ? "prefer" : "all";
  let query = "";

  const wrap = h("div", { class: "picker" });
  const button = h("button", { type: "button", class: "picker-btn", onclick: () => (pop.hidden ? open() : close()) });
  const search = h("input", { type: "text", placeholder: de ? "Suchen…" : "Search…", autocomplete: "off",
    oninput: (ev) => { query = ev.target.value.trim().toLowerCase(); paint(); },
    onkeydown: (ev) => {
      if (ev.key === "Escape") close();
      if (ev.key === "Enter") { const first = list.querySelector("button[data-id]"); if (first) first.click(); }
    } });
  const chips = h("div", { class: "picker-chips" });
  const list = h("div", { class: "picker-list" });
  const pop = h("div", { class: "picker-pop", hidden: true }, search, chips, list);
  wrap.append(button, pop);

  const shown = () => ids.filter((id) => {
    if (chip === "prefer" && !prefer(id)) return false;
    if (chip.startsWith("d:") && domain(id) !== chip.slice(2)) return false;
    if (chip.startsWith("c:") && klass(id) !== chip.slice(2)) return false;
    return !query || `${name(id)} ${id}`.toLowerCase().includes(query);
  });
  const paintButton = () => button.replaceChildren(value
    ? h("span", { class: "pk-name" }, name(value), name(value) !== value ? h("span", { class: "pk-id" }, value) : null)
    : h("span", { class: "pk-none" }, "—"));
  const chipBtn = (key, label) => h("button", { type: "button", class: "chip" + (chip === key ? " active" : ""), onclick: () => { chip = key; paint(); search.focus(); } }, label);
  function paint() {
    const keys = [];
    if (hasPrefer) keys.push(["prefer", opts.preferLabel || (de ? "Anwesenheit / Bewegung" : "Presence / motion")]);
    keys.push(["all", de ? "Alle" : "All"]);
    if (prefixes.length > 1) for (const d of [...new Set(ids.map(domain))].sort()) keys.push([`d:${d}`, d]);
    const classes = [...new Set(ids.map(klass).filter(Boolean))].sort();
    if (classes.length > 1 && classes.length <= 8) for (const c of classes) keys.push([`c:${c}`, c]);
    chips.replaceChildren(...(keys.length > 2 ? keys.map(([k, l]) => chipBtn(k, l)) : []));
    const items = shown();
    list.replaceChildren(
      h("button", { type: "button", class: "picker-item none", onclick: () => pick(null) }, "—"),
      ...items.map((id) => h("button", { type: "button", "data-id": id, class: "picker-item" + (id === value ? " selected" : ""), onclick: () => pick(id) },
        h("span", { class: "pk-name" }, name(id), name(id) !== id ? h("span", { class: "pk-id" }, id) : null))));
  }
  function pick(id) { value = id; paintButton(); close(); onchange(id); }
  const away = (ev) => { if (!ev.composedPath().includes(wrap)) close(); };
  function open() {
    query = ""; search.value = ""; chip = hasPrefer && !(value && !prefer(value)) ? "prefer" : "all";
    paint(); pop.hidden = false;
    document.addEventListener("pointerdown", away, true);
    search.focus();
    list.querySelector(".selected")?.scrollIntoView({ block: "nearest" });
  }
  function close() { pop.hidden = true; document.removeEventListener("pointerdown", away, true); }
  paintButton();
  return wrap;
}

// Save button that only shows when something changed; after saving it confirms and goes away again.
const liveBars = new Set();
export function refreshSaveBars() { for (const update of [...liveBars]) update(); }
export function markSaved(state, key, draft) { (state.baseline ||= {})[key] = { ref: draft, snap: JSON.stringify(draft) }; }
export function saveBar(state, key, draft, label, onSave, ...extra) {
  state.baseline ||= {};
  if (!state.baseline[key] || state.baseline[key].ref !== draft) markSaved(state, key, draft);
  const msg = h("span", { class: "msg" });
  const button = h("button", { class: "btn", onclick: onSave }, label);
  const bar = h("div", { class: "savebar row" }, button, ...extra, msg);
  let seen = false, timer = null;
  const update = () => {
    if (bar.isConnected) seen = true; else if (seen) { liveBars.delete(update); return; }
    const dirty = JSON.stringify(draft) !== state.baseline[key].snap;
    button.style.display = dirty ? "" : "none";
    msg.textContent = state.message || "";
    msg.className = "msg" + (state.error ? " error" : "");
    bar.style.display = dirty || state.message || extra.length ? "" : "none";
    if (state.message && !state.error && !dirty && !timer) {
      const shown = state.message;
      timer = setTimeout(() => { timer = null; if (state.message === shown) { state.message = null; update(); } }, 2500);
    }
  };
  liveBars.add(update);
  update();
  return bar;
}

function personStates(hass, T) {
  const states = [["home", T("state_home")], ["not_home", T("state_not_home")]];
  for (const id of entityIds(hass, "zone.")) {
    if (id === "zone.home") continue;
    const name = hass.states[id].attributes.friendly_name || id.slice(5);
    states.push([name, name]);
  }
  return states;
}

// Checkbox list with a search box: friendly name + entity id, A-Z. Typing filters in place (no
// re-render, so the input keeps focus); a query also finds entities the filter leaves out.
export function entityChecklist(hass, T, { prefix, filter, exclude = [], get, set, height = 200 }) {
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

// A card for an optional feature: its own on/off switch, the settings stay stored while it is off.
export const featureCard = (title, help, enabled, onToggle, ...rows) => h("div", { class: "card feature" + (enabled ? "" : " off") },
  h("div", { class: "feature-head" }, h("h3", {}, title), toggle(enabled, onToggle)),
  help ? h("p", { class: "help" }, help) : null, ...rows);

export const card = (title, help, ...rows) => h("div", { class: "card" }, h("h3", {}, title),
  help ? h("p", { class: "help" }, help) : null, ...rows);

export const fieldRow = (label, help, control) => h("div", { class: "field-row" },
  h("div", {}, h("div", { class: "label" }, label), help ? h("div", { class: "sub" }, help) : null),
  h("div", { class: "inline" }, control));

export const toggle = (checked, onchange) => h("label", { class: "switch" },
  h("input", { type: "checkbox", checked, onchange: (ev) => onchange(ev.target.checked) }), h("span"));

const FEATURE_DEFAULTS = {
  presence_delay: { enabled: false, minutes: 10 },
  workday: { enabled: false, entity: null }, holiday: { enabled: false, entity: null },
  free_calendar: { enabled: false, entity: null, match: "Frei" }, free_day: { weekday: 6 },
  calendar_away: { enabled: false, entity: null, match: "Urlaub" }, forecast: { enabled: false, entity: null, max_temp: 18 },
  boost: { enabled: true, offset: 2, minutes: 60, fallback: 20 },
  frost: { enabled: false, min_temp: 10, notify: true },
  log: { days: 7 },
  warnings: { enabled: true, notify: false, unreachable_hours: 3, unavailable_minutes: 30, mismatch: 2, battery: false, battery_percent: 20, battery_voltage: 2.4 },
};

export function renderSettings({ state, T, call, getHass, render }) {
  const hass = getHass();
  const data = state.data;
  if (!state.settingsDraft) state.settingsDraft = JSON.parse(JSON.stringify(data.settings));
  const s = state.settingsDraft;
  const c = s.cutoff;
  s.features = s.features || {};
  const F = (name) => (s.features[name] = { ...FEATURE_DEFAULTS[name], ...(s.features[name] || {}) });
  // a row for one source: its own on/off switch next to the entity, so the entity can stay configured while off
  const sourceRow = (label, help, feat, ...controls) => h("div", { class: "field-row" },
    h("div", {}, h("div", { class: "label" }, label), help ? h("div", { class: "sub" }, help) : null),
    h("div", { class: "inline src" }, toggle(!!feat.enabled, (v) => { feat.enabled = v; render(); }), ...controls));
  const textInput = (feat, key) => h("input", { type: "text", value: feat[key] ?? "", style: "min-width:140px", onchange: (ev) => { feat[key] = ev.target.value; } });

  const num = (get, set, attrs = {}) => h("input", { type: "number", value: get() ?? "", ...attrs,
    onchange: (ev) => set(ev.target.value === "" ? null : Number(ev.target.value)) });
  // month strip with handles; changes go into the draft and are saved with the tab
  const season = seasonPicker({
    expanded: true,
    onChange: (start, end) => { s.season_start = start; s.season_end = end; render(); },
  });
  season.update(hass, { start: s.season_start, end: s.season_end });
  season.el.querySelector(".season-head b").textContent = ""; // the card title says it already
  const seasonCard = card(T("season"), T("season_help"), season.el);

  const awayCard = card(T("away"), T("away_help"),
    fieldRow(T("away_reset"), T("away_reset_help"), h("input", { type: "time", value: (s.away_reset_time || "13:00").slice(0, 5),
      onchange: (ev) => { s.away_reset_time = ev.target.value; } })),
    fieldRow(T("away_profile"), T("away_profile_help"), h("select", { onchange: (ev) => { s.away_profile = ev.target.value || null; } },
      h("option", { value: "" }, T("away_profile_none")),
      ...data.profiles.map((p) => h("option", { value: p, selected: p === s.away_profile }, p)))));

  const states = householdStates(personStates(hass, T), s.person_entities.length, T);
  const stateOptions = (rule, key, withAny) => {
    const list = [...states, ...(rule[key] && !states.some(([v]) => v === rule[key]) ? [[rule[key], rule[key]]] : [])];
    return [...(withAny ? [h("option", { value: "" }, T("rule_any"))] : []),
      ...list.map(([value, label]) => h("option", { value, selected: value === rule[key] }, label))];
  };
  const ruleRows = s.presence_rules.map((rule, index) => h("div", { class: "inline", style: "margin:6px 0" },
    T("rule_from"), h("select", { onchange: (ev) => { rule.from_state = ev.target.value || null; } }, ...stateOptions(rule, "from_state", true)),
    T("rule_to"), h("select", { onchange: (ev) => { rule.state = ev.target.value; } },
      ...[...states, ...(states.some(([v]) => v === rule.state) ? [] : [[rule.state, rule.state]])]
        .map(([value, label]) => h("option", { value, selected: value === rule.state }, label))),
    "→",
    h("select", { onchange: (ev) => { rule.profile = ev.target.value; } },
      ...data.profiles.map((p) => h("option", { value: p, selected: p === rule.profile }, p))),
    T("rule_after"), h("input", { type: "number", min: 0, step: 5, style: "width:70px", value: rule.delay ?? "", placeholder: "–",
      onchange: (ev) => { rule.delay = ev.target.value === "" ? null : Math.max(0, Math.round(Number(ev.target.value))); } }),
    h("button", { class: "btn secondary", onclick: () => { s.presence_rules.splice(index, 1); render(); } }, "✕")));
  const presenceCard = card(T("presence"), T("presence_help"),
    fieldRow(T("persons"), T("persons_help"), entityChecklist(hass, T, { prefix: "person.", height: 160, get: () => s.person_entities,
      set: (v) => {
        const kind = (list) => Math.min(list.length, 2); // nobody / one / several: other rows or labels
        const changed = kind(v) !== kind(s.person_entities);
        s.person_entities = v;
        if (changed) render();
      } })),
    s.person_entities.length ? h("div", {}, ...ruleRows,
      h("button", { class: "btn secondary", onclick: () => {
        s.presence_rules.push({ state: "home", profile: data.profiles[0] || "", from_state: null, delay: null }); render();
      } }, "+ " + T("add_rule"))) : null);

  const tempSensor = (st) => st.attributes.device_class === "temperature";
  const cutoffCard = card(T("cutoff"), T("cutoff_help"),
    fieldRow(T("cutoff_enabled"), null, toggle(c.enabled, (v) => { c.enabled = v; })),
    fieldRow(T("outdoor_sensor"), T("outdoor_sensor_help"), entitySelect(hass, "sensor.", c.outdoor_sensor, (v) => { c.outdoor_sensor = v; }, tempSensor)),
    fieldRow(T("weather_entity"), T("weather_entity_help"), entitySelect(hass, "weather.", c.weather_entity, (v) => { c.weather_entity = v; })),
    fieldRow(T("threshold"), T("threshold_help"), [num(() => c.threshold, (v) => { c.threshold = v; }, { step: 0.5 }), "°C"]),
    fieldRow(T("off_after"), T("off_after_help"), num(() => c.off_after_minutes, (v) => { c.off_after_minutes = v ?? 0; }, { min: 0, step: 5 })),
    fieldRow(T("on_after"), T("on_after_help"), num(() => c.on_after_minutes, (v) => { c.on_after_minutes = v ?? 0; }, { min: 0, step: 5 })),
    fieldRow(T("offset"), T("offset_help"), num(() => c.offset, (v) => { c.offset = v ?? 0; }, { step: 0.5 })));

  const delayFeat = F("presence_delay");
  const delayCard = featureCard(T("pd"), T("pd_help"), !!delayFeat.enabled, (v) => { delayFeat.enabled = v; render(); },
    fieldRow(T("pd_minutes"), null, h("input", { type: "number", min: 1, step: 1, value: delayFeat.minutes, onchange: (ev) => { delayFeat.minutes = Math.max(1, Math.round(Number(ev.target.value) || 1)); } })));

  const holidayLike = (st) => "workdays" in st.attributes || /holiday|feiertag|workday|arbeitstag/i.test(`${st.entity_id} ${st.attributes.friendly_name || ""}`);
  const wd = F("workday"), hol = F("holiday"), cal = F("free_calendar"), fday = F("free_day");
  const freeCard = card(T("fd"), T("fd_help"),
    sourceRow(T("fd_workday"), T("fd_workday_help"), wd,
      entitySelect(hass, "binary_sensor.", wd.entity, (v) => { wd.entity = v; }, (st) => "workdays" in st.attributes)),
    sourceRow(T("fd_holiday"), T("fd_holiday_help"), hol, entitySelect(hass, "binary_sensor.", hol.entity, (v) => { hol.entity = v; }, holidayLike)),
    sourceRow(T("fd_calendar"), T("fd_calendar_help"), cal, entitySelect(hass, "calendar.", cal.entity, (v) => { cal.entity = v; }), textInput(cal, "match")),
    fieldRow(T("fd_weekday"), T("fd_weekday_help"), h("select", { class: "short", onchange: (ev) => { fday.weekday = Number(ev.target.value); } },
      ...[0, 1, 2, 3, 4, 5, 6].map((i) => h("option", { value: i, selected: fday.weekday === i }, T("wd_" + i))))));

  const away = F("calendar_away");
  const calAwayCard = featureCard(T("ca"), T("ca_help"), !!away.enabled, (v) => { away.enabled = v; render(); },
    fieldRow(T("ca_entity"), null, entitySelect(hass, "calendar.", away.entity, (v) => { away.entity = v; })),
    fieldRow(T("fd_match"), null, textInput(away, "match")));

  const fore = F("forecast");
  const forecastCard = featureCard(T("fc"), T("fc_help"), !!fore.enabled, (v) => { fore.enabled = v; render(); },
    fieldRow(T("fc_entity"), null, entitySelect(hass, "weather.", fore.entity, (v) => { fore.entity = v; })),
    fieldRow(T("fc_max"), null, h("input", { type: "number", step: 0.5, value: fore.max_temp, onchange: (ev) => { fore.max_temp = Number(ev.target.value); } })));

  const fr = F("frost");
  const frostCard = featureCard(T("fr"), T("fr_help"), !!fr.enabled, (v) => { fr.enabled = v; render(); },
    fieldRow(T("fr_min"), T("fr_min_help"), h("input", { type: "number", min: 5, max: 15, step: 0.5, value: fr.min_temp, onchange: (ev) => {
      fr.min_temp = Math.min(15, Math.max(5, Number(ev.target.value) || 10));
      ev.target.value = fr.min_temp;
    } })),
    fieldRow(T("fr_notify"), fr.notify && !s.notify_enabled ? T("fr_notify_off") : T("fr_notify_help"), toggle(!!fr.notify, (v) => { fr.notify = v; render(); })));

  const bo = F("boost");
  const boostCard = featureCard(T("bo"), T("bo_help"), !!bo.enabled, (v) => { bo.enabled = v; render(); },
    fieldRow(T("bo_offset"), null, h("input", { type: "number", step: 0.5, value: bo.offset, onchange: (ev) => { bo.offset = Number(ev.target.value); } })),
    fieldRow(T("bo_minutes"), null, h("input", { type: "number", min: 1, step: 5, value: bo.minutes, onchange: (ev) => { bo.minutes = Math.max(1, Math.round(Number(ev.target.value) || 60)); } })),
    fieldRow(T("bo_fallback"), T("bo_fallback_help"), h("input", { type: "number", step: 0.5, value: bo.fallback, onchange: (ev) => { bo.fallback = Number(ev.target.value); } })));

  const wa = F("warnings");
  const warnCard = featureCard(T("wa"), T("wa_help"), !!wa.enabled, (v) => { wa.enabled = v; render(); },
    fieldRow(T("wa_unreach"), T("wa_unreach_help"), h("input", { type: "number", min: 1, step: 1, value: wa.unreachable_hours, onchange: (ev) => { wa.unreachable_hours = Number(ev.target.value) || 3; } })),
    fieldRow(T("wa_unavail"), T("wa_unavail_help"), h("input", { type: "number", min: 1, step: 5, value: wa.unavailable_minutes, onchange: (ev) => { wa.unavailable_minutes = Number(ev.target.value) || 30; } })),
    fieldRow(T("wa_mismatch"), T("wa_mismatch_help"), h("input", { type: "number", min: 0.5, step: 0.5, value: wa.mismatch, onchange: (ev) => { wa.mismatch = Number(ev.target.value) || 2; } })),
    fieldRow(T("wa_battery"), T("wa_battery_help"), toggle(!!wa.battery, (v) => { wa.battery = v; render(); })),
    wa.battery ? fieldRow(T("wa_battery_percent"), null, h("input", { type: "number", min: 1, max: 100, step: 5, value: wa.battery_percent, onchange: (ev) => { wa.battery_percent = Number(ev.target.value) || 20; } })) : null,
    wa.battery ? fieldRow(T("wa_battery_voltage"), T("wa_battery_voltage_help"), h("input", { type: "number", min: 0.5, max: 4.5, step: 0.1, value: wa.battery_voltage, onchange: (ev) => { wa.battery_voltage = Number(ev.target.value) || 2.4; } })) : null,
    fieldRow(T("wa_notify"), T("wa_notify_help"), toggle(!!wa.notify, (v) => { wa.notify = v; })));

  const lg = F("log");
  const logCard = card(T("lg"), T("lg_help"),
    fieldRow(T("lg_days"), null, h("input", { type: "number", min: 1, max: 30, step: 1, value: lg.days,
      onchange: (ev) => { lg.days = Math.max(1, Math.min(30, Math.round(Number(ev.target.value) || 7))); ev.target.value = lg.days; } })));

  const notifyServices = Object.keys(hass.services?.notify || {}).filter((n) => n !== "send_message").sort();
  const notifyCard = featureCard(T("notify"), T("notify_help"), !!s.notify_enabled, (v) => { s.notify_enabled = v; render(); },
    fieldRow(T("notify_service"), T("notify_service_help"), h("select", { onchange: (ev) => { s.notify_service = ev.target.value || null; } },
      h("option", { value: "" }, T("notify_persistent")),
      ...[...new Set([...notifyServices.map((n) => `notify.${n}`), ...(s.notify_service ? [s.notify_service] : [])])].map((id) => h("option", { value: id, selected: id === s.notify_service }, id)))));

  const saveBarEl = saveBar(state, "settings", s, T("save_settings"), async () => {
    await call({ type: "thermoplan/set_settings", settings: s }, "saved");
    if (!state.error) { state.settingsDraft = null; render(); }
  });

  return h("div", {}, seasonCard, awayCard, presenceCard, delayCard, freeCard, calAwayCard, cutoffCard, forecastCard, frostCard, boostCard, warnCard, notifyCard, logCard, saveBarEl);
}

export function renderImport({ state, T, getHass, load, render }) {
  const holder = h("div", {});
  const textarea = h("textarea", { placeholder: "schedy_heating:\n  module: hass_apps_loader\n  ...", value: state.importText || "" });
  const createRooms = h("input", { type: "checkbox", checked: state.importCreate !== false,
    onchange: (ev) => { state.importCreate = ev.target.checked; preview(); } });
  const importBtn = h("button", { class: "btn" }, T("import"));
  const status = h("span", { class: "msg" });

  const list = (label, items, cls = "") => (items?.length
    ? [h("div", {}, h("strong", {}, label)), h("ul", { class: cls }, ...items.map((i) => h("li", {}, i)))] : []);

  function paint() {
    const busy = !!state.importBusy;
    importBtn.disabled = busy || !textarea.value.trim();
    importBtn.textContent = busy ? T("importing") : T("import");
    status.textContent = busy ? T("importing") : state.importChecking ? T("checking") : "";
    const report = state.importReport;
    if (state.importError) {
      holder.replaceChildren(h("div", { class: "msg error", style: "margin:12px 0 0" }, state.importError));
      return;
    }
    if (!report) { holder.replaceChildren(); return; }
    const summary = `${report.profiles.length} ${T("report_profiles")}, ${report.schedules.length} ${T("report_schedules")}, `
      + `${report.rooms_created.length} ${T("report_created")}, ${report.rooms_matched.length} ${T("report_matched")}`;
    holder.replaceChildren(h("div", { class: "report", style: "margin-top:12px" },
      h("h3", { style: "margin:0 0 4px" }, report.dry_run ? T("preview_title") : T("import_done")),
      h("p", { class: "help", style: "margin:0 0 8px" }, summary + (report.dry_run ? " - " + T("preview_hint") : "")),
      ...list(T("report_profiles"), report.profiles), ...list(T("report_schedules"), report.schedules),
      ...list(T("report_created"), report.rooms_created), ...list(T("report_matched"), report.rooms_matched),
      ...list(T("report_skipped"), report.rooms_skipped), ...list(T("report_warnings"), report.warnings, "warn")));
  }

  let timer = null;
  let ticket = 0;
  // A dry run on the backend shows what an import would do as soon as text is pasted.
  async function runPreview() {
    const yaml = textarea.value;
    const mine = ++ticket;
    if (!yaml.trim()) { state.importReport = null; state.importError = null; state.importChecking = false; paint(); return; }
    state.importChecking = true; paint();
    try {
      const report = await getHass().callWS({ type: "thermoplan/import_schedy", yaml, create_rooms: createRooms.checked, dry_run: true });
      if (mine !== ticket) return;
      state.importReport = report; state.importError = null;
    } catch (err) {
      if (mine !== ticket) return;
      const text = errText(err);
      state.importError = `${T("preview_failed")}: ${text}${err?.code && err.code !== "unknown_error" ? ` (${err.code})` : ""}`;
      state.importReport = null;
    }
    state.importChecking = false;
    paint();
  }
  function preview() { clearTimeout(timer); timer = setTimeout(runPreview, 500); }

  textarea.addEventListener("input", () => { state.importText = textarea.value; state.importError = null; paint(); preview(); });
  importBtn.addEventListener("click", async () => {
    const yaml = textarea.value;
    if (!yaml.trim()) { state.importError = T("import_empty"); paint(); return; }
    ticket++; // drop pending previews
    state.importBusy = true; state.importError = null; paint();
    try {
      const call = getHass().callWS({ type: "thermoplan/import_schedy", yaml, create_rooms: createRooms.checked });
      const timeout = new Promise((_, reject) => setTimeout(() => reject(new Error(T("import_timeout"))), 30000));
      state.importReport = await Promise.race([call, timeout]);
      state.settingsDraft = null;
      setTimeout(() => load().catch(() => {}), 2000); // rooms are created asynchronously (entry reload)
    } catch (err) {
      const text = errText(err);
      state.importError = err?.code && err.code !== "unknown_error" ? `${text} (${err.code})` : text;
    }
    state.importBusy = false;
    paint();
  });

  const out = h("div", {}, card(T("import_title"), T("import_hint"), textarea,
    h("div", { class: "row", style: "margin-top:12px" }, h("label", {}, createRooms, " " + T("create_rooms")), importBtn, status),
    holder));
  paint();
  if (textarea.value.trim() && !state.importReport && !state.importError) preview();
  return out;
}
