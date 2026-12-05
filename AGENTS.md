# HA-Thermoplan - project notes

Custom HA integration, domain `thermoplan`, HACS, English + German (`translations/en.json` and `de.json` always together).

## Decisions

- Runs on top of Better Thermostat (`climate.better_thermostat_*`). Does NOT use BT's outdoor cutoff; Thermoplan owns it.
- Profiles are global (one active), per-room profile override possible later.
- Rooms = config subentries (min HA 2025.3, confirm with user). Profiles and schedules live in HA storage (`Store`) with websocket commands for the editor.
- Schedule model: named schedules, non-overlapping blocks per weekday, "copy to other days", default target for gaps, blocks may cross midnight.
- Per room: off-behavior (hvac off or fixed target e.g. 4.5), override timeout in minutes (0 = none), optional window sensors (for users without BT), optional outdoor-cutoff scope (global/room).
- Outdoor cutoff: compare outdoor temp to the room's CURRENT target (+offset); off after >= X min above, on again after Z min below. Outdoor sensor first, weather entity as fallback if the sensor is unavailable. Both optional.
- Heating season: start/end day+month, replaces `sensor.heizperiode` + 4 input_selects. Outside season -> profile forced to Off. On season start -> restore the profile stored before.
- Away counter (days) replaces `input_text.nothomeintillint`; previous profile stored in the integration instead of `input_text.heaing_profile_which_was_set_before_nothome`. Season start is delayed while away days remain.
- Presence rules: entity state change / zone enter-leave -> switch profile.
- Frontend: one custom card with built-in editor (card picker) + sidebar panel sharing the same component.
- Schedy importer for the original `x: IncludeSchedule(...) if heating_mode() == '...'` + `v/rules` format.

## Origin (user's current setup)

Schedy (AppDaemon) with 6 profiles in `input_select.heizungsmodus`; rooms: Arbeitszimmer, Badezimmer, Kueche, Schlafzimmer, Wohnzimmer Balkon (+ commented Esszimmer, WC, WZ Fenster). `rescheduling_delay: 60` = manual override timeout. Schedy fallback value is "OFF". Some Zigbee TRVs only accept 4.5 as off.

## Resolved (2026-10-27)

- Min HA 2026.10 (user runs latest). Code, comments and docs in English; UI en + de.
- Away counter: days, configurable reset time (user used 13:00; they usually return ~19:00). Setting it to 0 = back early: restore previous profile immediately.
- Presence: `person.*` entity; its state is `home`, `not_home` or a zone NAME (zones are user-named, so rules use configurable zone names; offer a picker populated from existing `zone.*` entities). Rule: state A -> B switches profile P.
- Window logic that sets thermostats to off / 4.5 is ignored when detecting manual overrides.
- Importer: import everything possible (schedules, profile mapping parsed from `heating_mode() == '...'`, rescheduling_delay, rooms/actors); report clearly what could not be imported.
- Overlap: non-overlapping blocks per weekday, default fallback target for gaps.

## Workflow

- Keep the repo in sync with the work; every change set = new branch + PR against KrX3D/HA-Thermoplan `main`. No `gh` CLI: use the REST API (see user memory).
- Releases: every PR must bump `version` in `manifest.json` above the newest `v*` tag (patch for fixes, minor for features); the `version-bump` job in `validate.yml` fails otherwise. On every push to `main`, `.github/workflows/release.yml` tags the commit `v<version>` and creates the GitHub release with generated notes if that tag does not exist yet. HACS then shows the version instead of a commit hash. If another PR was merged first with the same version, raise it again.

- Away counter: set N days on day D -> resumes on D+N at the configurable reset time (default 13:00).
- Override tolerance 0.5 C.

## Layout

- `custom_components/thermoplan/engine/`: pure Python (schedule, away, cutoff, override), no HA imports. Tests in `tests/engine/`. Weekdays 0=Monday; times in minutes; a block `end` may exceed 1440 (max 2880) to cross midnight.

- HA layer: `controller.py` (evaluates rooms every minute + on state changes, applies targets, detects manual overrides), `store.py`, `config_flow.py` (hub + `room` subentries), entities (`select` profile, `binary_sensor` heating season, `number` away days, per-room `sensor` target+reason). HA imports in `__init__.py` stay inside functions so engine tests run without HA. HA tests (`tests/test_controller.py`) are skipped locally on Windows (no wheels); they run in CI on 3.14.
- `websocket_api.py` (admin only): `thermoplan/get`, `set_profiles`, `set_schedule` (validated), `delete_schedule`, `set_room_plan`, `set_settings`. Options flow edits global settings (not presence rules; those go via `set_settings`). Profile/settings changes reload the entry; schedule/plan changes only re-evaluate.
- `schedy_import.py` + `thermoplan/import_schedy` websocket command: parses Schedy YAML (first matching rule wins, `+1d` ends, `:59:59` ends round up), matches rooms by climate entity or creates them, returns a report with warnings for everything not imported.
- Frontend (`custom_components/thermoplan/frontend/`, vanilla JS web components, no build step, served at `/thermoplan_static`): `thermoplan-common.js` (strings en/de, entity discovery via `hass.entities` platform/translation_key, shared overview), `thermoplan-card.js` (`custom:thermoplan-card`, in card picker), `thermoplan-panel.js` (admin sidebar panel). Registered in `frontend.py` only when frontend/http/panel_custom are loaded.
- Panel tabs: Overview, Schedules (`thermoplan-editor.js`: per-day block rows with a colored 24h bar, copy day, +1 day end, off blocks, rename/delete) and Plans (profiles add/rename/remove, room x profile schedule matrix). `set_profiles` accepts `renames` to keep plans/active profile/presence rules.
- Settings tab (`thermoplan-settings.js`): season, away reset time, person + presence rules (states: home, not_home, zone names), global cutoff, Schedy import with report. Saves via `set_settings`.
- Drag-to-draw on the day bars is built (`thermoplan-schedule-editor.js`: click = 1 h block, drag = exact span). Card config editor (`thermoplan-card.js`): ha-form when loaded, plain inputs otherwise; options `title`, `show_title`, `rooms` (room target sensor ids, config order, empty = all) and `show_profiles|away|warnings|rooms|legend|reset` (only `false` is written). Pure frontend logic lives in DOM-free modules (`thermoplan-schedule-logic.js`: time parsing, gaps, overlap check, carve, drag/draw snapping; `thermoplan-card-config.js`: which card options get saved) with `node --test "tests/frontend/*.test.mjs"` (CI job `frontend`, Node 24); keep new pure logic there. `tools/screenshots/card.html#check=1` self-checks the card + editor in headless Chrome (result in the page title), otherwise verify in a browser.

## Open questions

- None right now.

## Update 2026-10-28

- The integration page has no forms: config flow only creates the hub; the options flow only links to `/thermoplan`; no subentry types are offered. Rooms are subentries managed by websocket (`save_room`, `delete_room`) from the panel Rooms tab. All settings are in the panel.
- Away: `date` entity "Away until" (+ `number` days, `binary_sensor` away). `Settings.away_profile`: profile used while away; None = rooms off. The active profile is never changed by away.
- `CutoffSettings.threshold`: optional fixed outdoor temperature, else the room's current target.
- Panel tabs: Overview, Rooms, Schedules, Plans, Settings, Schedy import.
- Log: `Controller.log()` keeps the last 300 events (`thermoplan/get_log`, Log tab) and writes to the HA log (INFO, commands at DEBUG). Block ends at or before the start mean next day (no +1 checkbox). The panel `load()` retries while the entry reloads after saves.
- Schedule editor lives in `frontend/thermoplan-schedule-editor.js` (port of `prototypes/schedule-editor.html`; keep them in sync). Screenshots: `tools/screenshots/` (harness with demo data + Chrome script) -> `docs/screenshots/`. `make_screenshots.py` (stdlib only, en + de by default, `--tab`) drives Chrome over DevTools, waits for the harness title `ready` and sizes each image to the content; `--virtual-time-budget` is not used because it fired before the harness was ready (half the images were taken early). `CHROME_NO_SANDBOX=1` in containers. The harness still waits on microtasks.
- A thermostat that is off is only switched on by Thermoplan if Thermoplan switched it off (`State.off_by_us`, persisted) or after Reset/profile change (`take_control`); otherwise Better Thermostat's window handling would be fought. Import has `dry_run` (live preview on paste). History tab reads the recorder via `history/history_during_period` for the room's climate entity and target sensor.

## Roadmap (agreed 2026-11-04, one PR each, every optional feature has its own on/off switch that keeps the configured entity)

1. Mobile layout (done). 2. Room features: occupancy (offset/profile/schedule when present/absent), adjustment, min/max, window modes (off | lower | observe, delay, too-long report + notification), real thermostat display, notification settings (done).
3. Global: presence delay (A2), workday/holiday (binary_sensor and/or calendar with event text, e.g. state Frei), calendar away (calendar + event text such as Urlaub/Frei), forecast cutoff.
4. Hold/boost tab + Overview, services (set_profile, boost, set_away, hold).
5. Adaptive preheating / coasting with a Learning tab (explain what was learned, can be disabled).
6. Warnings/notifications (C3) and heating statistics on the History tab.
- Heating statistics: `_record_stats` adds the time since the last evaluation (max 5 min) to `stats[room][day]` (minutes) while any thermostat of the room has `hvac_action == heating` (fallback: setpoint >= current + 1); saved every 10 min, 800 days kept. The History tab's heating card (`thermoplan-heating.js`) seeds the last ~10 recorder days once via `thermoplan/merge_stats` (`stats_seeded`). A thermostat that returns from unavailable triggers an immediate evaluation.
- Rooms: `climate_entity` is the main thermostat, `extra_climates` more of the same room (all get the same target; `RoomConfig.climates`). `off_by_us` stores entity ids (older versions stored room ids; still honoured). Optional external `temp_sensor` (feature switch) feeds `Controller.room_temperature` (else the average of the thermostats' readings). Occupancy changes apply after `occ_present_delay`/`occ_absent_delay` minutes (`_settled_occupancy`).
- Presence rules: optional `from_state` (more specific rules win) and `delay` (minutes; None = the general leave delay). A pending delayed switch is cancelled by any new person state, so arriving early applies the home rule at once.
- Coasting is skipped when the cooler block lasts less than `coast_min_block` (45) minutes; otherwise a held coast decision runs until the block start and the schedule then simply takes over (a new warmer block always re-evaluates and heats again).
- Log: events persist in their own store `thermoplan.log` (delayed save 60 s, flushed on unload; HA writes pending saves on shutdown), pruned to `features.log.days` (1-30, default 7) and at most 30000 events. `get_log` takes optional ISO `start`/`end`.
- A thermostat attribute `window_open: true` (Better Thermostat's own window sensor) is honoured without Thermoplan window sensors: it pauses the not-reached and real-thermostat mismatch warnings and learning, is logged, and shows as window open on the room sensor. Thermoplan does not change targets for it (BT handles the window itself).
- The optional real thermostat (room feature) is read only. Its state/hvac_action `heating` or an open valve (`level` > 0, Homematic IP; its `valve` attribute is not the opening) is the heating signal for learning and the heating statistics (`_heating_signal`); Thermoplan never sends it commands. When it is unavailable/unknown, `_check_real` logs it (and when it is back), heating detection falls back to the room thermostat, and after `warnings.unavailable_minutes` a `<room>:real_unavailable` warning is raised (notified if warning notifications are on).
- Learning quality: heat samples need a rise of at least 0.4 C and 0.3 C/h (`MIN_HEAT_RATE`); `fit` also drops stored slower ones. A thermostat reporting `hvac_action == heating` counts as heating even when the setpoint is less than 1 C above the room. Real data showed rooms kept near target gave 0.1 C/h samples and absurd 13 h heat-ups.
- Learning (engine/learning.py): model dT/dt = P - k (T - T_out) fitted from heat-up (setpoint >= room + 1 C) and idle segments (median of the last 40 samples per room); preheat when minutes to next warmer block <= time_to_reach + 5; coast when the predicted temperature without heating stays >= next target + margin; the decision is held until the block starts. Needs outdoor temperature (room/global cutoff sensor, else the forecast weather entity, else 10 C).
- Backup: `backup.py` (pure) builds the export (`format: thermoplan`, `version`, profiles, active_profile, schedules, settings, rooms with id/name/data/plan; no learning/stats/state) and `plan_restore` validates it and matches rooms by id, then climate entity, else creates. `thermoplan/export` + `thermoplan/restore` (`remove_rooms`, `dry_run`); restore replaces profiles/schedules/settings/plans, rooms not in the file are kept (plans cleaned) unless `remove_rooms`. UI: `thermoplan-backup.js` on the Import / Export tab (former Schedy import tab).
- Repairs: `Controller._check_missing` (each evaluation, after `STARTUP_GRACE` and once HA runs) raises an issue `missing_<room id|global>_<kind>_<entity>` for every entity from `model.entity_references` (switched-off features skipped) that is neither in the entity registry nor has a state; translation key `missing_<kind>` (en + de `issues`), placeholders `room`, `entity`, link to `/thermoplan`. Issues clear by themselves when the entity is back or no longer used; all are deleted when the integration is removed.
- Store versions: `model.STORE_VERSION`/`STORE_MINOR_VERSION` (1.1) and `migrate_store` (called by the HA store's migration hook for older data). `store_from_dict` keeps only known dataclass fields (`_known`) and skips presence rules without state/profile, so data written by a newer version (e.g. after a HACS downgrade) still loads. Tests: `tests/engine/test_store_versions.py`.
- Diagnostics: `diagnostics.py` (`async_get_config_entry_diagnostics`): version, global state (profile, season, away, free day, forecast, holds, warnings), profiles/settings/schedules/state, per room config + plan + runtime (decision, override, cutoff, learning, window, occupancy) + model + newest 40 samples + 14 stats days, state/attributes of every `entity_references` entity, newest 300 log events. Redacted (files land in public issues): person entity id and attributes, zone names (presence rule states and person state; `home`/`not_home` stay), calendar match text, event titles (`free_reason`, `away_info.event`, calendar `message`/`description`/`location`) and the same in log messages. Calendar entity ids and the notify service (often named after an e-mail address or phone) become `calendar.**REDACTED**` (`_1`/`_2` when the two calendar features use different ones) and `notify.**REDACTED**` everywhere in the file (`_private_ids`/`_replace_ids`). Tests: `test_diagnostics`, `test_diagnostics_hides_person_zone_and_calendar_text` in `tests/test_controller.py`.
- Card (2026-12-03): `mode` profiles | rooms | full (default; `type` is taken by Lovelace). `card-config.js` decides per mode which sections can show (`ALLOWED`) and which switches the editor offers (`SWITCHES`); `profiles` filters the profile dropdown (the active one is still listed, disabled). The card renders `mountOverview(..., { compact: true })`: profile dropdown (native styled `<select>`), season badge next to the title, two-line room rows (`roomView` is shared with the panel's table). STYLE has `[hidden] { display: none !important }`: `.row { display: flex }` used to beat `hidden`, so the profile/away/reset switches did nothing; the `card.html` check now tests real visibility (`getClientRects`).
- Heating season picker (2026-12-03): `thermoplan-season.js` (month strip, handles with pointer events + arrow/page keys, tap shows start/end chips with a month + day picker) on pure `thermoplan-season-logic.js` (leap-year strip of 366 days so 29 Feb exists, `moveEnd` keeps start != end, tests in `tests/frontend/season-logic.test.mjs`). Card: `mountOverview({ season: seasonPicker })` (factory passed in to avoid a common <-> season import cycle) reads `start`/`end` (MM-DD) from the heating season binary sensor's attributes and saves via admin-only `thermoplan/set_season` (`Controller.async_set_season`: save + evaluate, no reload); non-admins see it read only; a sent value is kept until hass confirms it (max 15 s). Settings tab: same picker with `expanded`, edits the draft. Card profiles are a styled native `<select>` (choice B).
- Mismatch warning (real thermostat setpoint vs room thermostat) is skipped when Better Thermostat lists the real entity in `calibration_balance`/`calibrator_health` (`Controller.bt_drives_setpoint`): BT 2026 `control_mode` optimal/PID drives the TRV setpoint as a valve actuator (6.5 = closed, 30.5 = open), so setpoints never match.
- History tab (2026-12-05): with the room's real thermostat feature on, `real_entity` is fetched too and drawn as thin dotted lines "Device setting" (`temperature`) and "Device reading" (`current_temperature`). The device setting is left out of the y scale (BT valve control sends 6.5/30.5) and drawn clamped to the edge; the tooltip shows the true value with "outside the scale".
