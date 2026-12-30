# HA-Thermoplan

Home Assistant integration for schedule-based thermostat control with global heating profiles.
It replaces AppDaemon + Schedy and the helper/automation glue around it (profile select, heating period, away counter).

Requires Home Assistant 2026.10 or newer. English and German.

## Screenshots

**Overview**: switch profile, set away, see current / thermostat / plan temperature and status per room, reset manual changes. The current temperature is coloured against the plan (blue below, green on plan, orange above) and arrows show whether heating is wanted.

![Overview](docs/screenshots/overview.png)

**History**: per room, pick a range or a day; current temperature, thermostat setting and plan on one chart, with bands for manual changes, a thermostat that was off and open windows. Hover for exact values.

![History](docs/screenshots/history.png)

**Schedules**: draw, move and resize blocks on a week grid; click a block to change its temperature on the spot. Blocks crossing midnight continue on the next day. The list can be filtered by profile; schedules used by several profiles are marked, and schedules that are not part of any plan are listed separately.

![Schedules](docs/screenshots/schedules.png)

**Plans**: choose which schedule applies per room and profile.

![Plans](docs/screenshots/plans.png)

<details>
<summary>More: Rooms, Settings, Import / Export, Log</summary>

![Rooms](docs/screenshots/rooms.png)
![Settings](docs/screenshots/settings.png)
![Import / Export](docs/screenshots/import.png)
![Log](docs/screenshots/log.png)

</details>

The panel is available in English and German (`docs/screenshots/*-de.png`). Screenshots use demo data and are generated with `tools/screenshots/make_screenshots.py`.

## Concept

- **Profiles** are global modes (e.g. "Home office", "Away", "Saving"). One profile is active at a time.
- **Schedules** are reusable, named weekly plans: time blocks with a target temperature (or off) per weekday. Blocks may cross midnight.
- Each **room** (one thermostat) maps every profile to a schedule.
- Thermoplan sits on top of [Better Thermostat](https://github.com/KartoffelToby/better_thermostat): it only sets targets or turns the thermostat off. Window sensors and the external temperature sensor stay with Better Thermostat. Without Better Thermostat you can add window sensors per room.

## Features

- Sidebar panel with a graphical week-grid schedule editor, rooms, profile plans, settings, import and a log; overview card for dashboards (`Thermoplan` in the card picker)
- Heating season (start/end date); outside it all rooms are off
- Away until a date (or a number of days) with a configurable resume time (e.g. back on the 4th, heating resumes at 13:00), optional profile while away (e.g. basic warmth); set 0 when you are back early
- Presence rules: when a person entity changes to `home`, `not_home` or a zone name, switch profile. Several people count as one household: `home` when anyone is home, a zone when all are in it, otherwise `not_home`; the profile stays while nobody is home and somebody's location is unknown. Leaving or coming home while Home Assistant restarts is noticed afterwards, a running delay continues, and a restart alone never replaces the profile you chose
- Heating statistics (History tab): heating time per day, week or month for any period (last 7/30 days, this month/year, heating season or from-to), per room or combined; Thermoplan records it itself, so it reaches back further than the Home Assistant history
- The Log keeps its events across restarts (7 days by default, up to 30, set in Settings) and can show today, yesterday, the last days or any single day
- The schedule editor marks today and the block that is running now; the Learning tab can copy all learned data to the clipboard
- Entity pickers open a searchable list with domain/device-class chips (room occupancy starts on presence and motion sensors)
- Away pre-warm: a presence rule can be limited to a change from a certain state and wait some minutes first, e.g. from `work` to `not_home` after 90 min switches to a warm profile 30 minutes before you arrive from a two-hour trip; arriving earlier applies the home rule at once
- Several thermostats per room (all get the same target) and an optional external room temperature sensor used for the Overview, warnings and learning
- Outdoor cutoff: heating off when the outdoor temperature has stayed at or above the room's current target for X minutes, on again after Y minutes below. Global or per room; outdoor sensor with weather entity as fallback
- Per-room manual-override timeout (0 = off), per-room "off" behavior (turn the thermostat off, or set a fixed temperature such as 4.5), optional window sensors
- Manual changes, open-window times and the outdoor cutoff keep running across a restart or when you save settings, profiles or a room
- Each room has a target sensor whose `reason` attribute tells why it is in its current state
- Optional per-room features, each with its own switch: window handling (switch off, lower, or only observe and report when a window stays open), room occupancy (raise/lower or use another profile or schedule when the room has been empty for X or occupied for Y minutes), temperature limits, room adjustment and a display of the real thermostat behind Better Thermostat
- Optional room fan (destratification) during the heating season: continuous or on X minutes every Y (by the clock), or only while the room really heats with a run-on; speed or preset, winter direction (forward/reverse), faster while preheating; stops while a window is open, away, the room is off, at a lowered target (unless allowed), when the room is empty or in quiet hours. A manual change pauses it for a while; Thermoplan only turns off fans it turned on and does nothing outside the season
- Free days: holidays and days off (workday sensor, holiday sensor and/or calendar events such as `Frei`) use the blocks of another weekday, each source with its own switch
- Away from a calendar (e.g. event `Urlaub`), delay before the presence rules switch when leaving, and a forecast cutoff (pause heating when today's forecast maximum is warm)
- Adaptive heating (optional, switch per room and globally): Thermoplan learns how fast each room heats up and cools down and can start heating early so a room is warm when a warmer block begins (preheating), or stop early when the room stays warm enough until a cooler block (coasting; skipped when the cooler block is short, as the room would be heated again soon). The Learning tab shows what was learned, the observations behind it, what it did, and for each preheating the planned and the actual time (on time, too early, too late or not reached)
- Frost protection (optional, off by default): a room that is switched off or set very low is heated to 1 °C above a minimum (default 10 °C) once it has been colder than that for 10 minutes, also outside the season and while away, with one warning per cold spell. Not while a window is open or when you switched the thermostat off yourself during an active schedule (warning only). It cannot switch on the boiler and needs Home Assistant running; a room's fixed "off" temperature is the fallback for that
- Warnings (log, `Problem` sensor, Overview, optional notification): a thermostat unavailable for a while, a room that does not reach its target (with a likely cause from the real thermostat, e.g. valve only 35 % open or its setpoint equals the target because Better Thermostat does not calibrate), the real thermostat not following Better Thermostat, a room that is too cold for 30 minutes because its thermostat was switched off by something other than Thermoplan, and (optional, off by default) a low thermostat battery. The Overview shows such a room as *Thermostat is off* with a *Reset* button that switches it on again. History tab: heating hours per day
- Hold / boost: keep rooms at a temperature or raise them for a while (Hold tab, or the Boost button next to each room on the Overview); it ends by itself, by hand on the thermostat, or with Cancel
- Services for your own automations: `thermoplan.set_profile`, `hold`, `boost`, `cancel_hold`, `set_away`
- Notifications for warnings (notify service or Home Assistant notification)
- Backup: export the whole setup as JSON and restore it (with a preview), e.g. to undo bad edits or move it to a test instance
- Schedy importer

## Installation

1. HACS > Custom repositories > add `https://github.com/KrX3D/HA-Thermoplan` as *Integration*, install, restart Home Assistant.
2. Settings > Devices & services > Add integration > Thermoplan. The integration page only links to the sidebar; everything is configured there.
3. Open **Thermoplan** in the sidebar.

## Setup (sidebar)

- **Rooms**: add each thermostat (the Better Thermostat climate entity), its off behavior, override duration, optional window sensors and outdoor-cutoff scope.
- **Schedules**: pick a temperature, then click or drag on a day bar to add a block; click a block to change its temperature; drag to move or resize. An end at or before the start continues on the next day (e.g. 22:00 to 01:00).
- **Plans**: add profiles, then choose which schedule applies per room and profile.
- **Settings**: heating season (drag the handles on the month strip or pick start and end), away resume time and profile, person and presence rules, global outdoor cutoff.
- **Overview**: switch profile, set *Away until* (date) or *Days away*, see each room's target.

### Dashboard card

Add the **Thermoplan** card from the card picker. Pick a card type first; the editor then only shows what fits it:

- **Profile**: only the profile dropdown (no away, heating season or warnings). Optionally limit which profiles are shown.
- **Rooms**: the rooms with temperature, target and status (Boost / Reset buttons), plus warnings, legend and reset button.
- **Complete** (default): profiles, away, heating season, warnings and rooms; each part can be switched off. The heating season is a month strip: drag its handles to change start or end, or tap it to show start and end and pick a month and day (administrators only; others only see it).

In YAML:

```yaml
type: custom:thermoplan-card
mode: profiles        # profiles | rooms | full (default)
title: Heizprofil
profiles: [Heizen (Arbeiten), Aus]  # profiles to show; omit for all
rooms: [sensor.living_room_target, sensor.kitchen_target]  # room target sensors; omit for all rooms
show_title: true      # all show_* default to true; only used where the mode shows that part
show_away: true       # away date/days
show_season: true     # heating season month strip
show_warnings: true
show_legend: true
show_reset: true      # "Reset manual changes and holds" button
```

### Backup and restore

On the *Import / Export* tab, *Export* downloads profiles, schedules, rooms with their plans and all settings (including presence rules) as a JSON file. Tick *Include learned data and heating statistics* to take those along too, e.g. when moving to a new Home Assistant; the log and the list of preheating results are not included. *Restore from a file* shows a preview first and then replaces profiles, schedules, plans and settings with the file. Rooms are matched by id (same installation), then by main thermostat, and created otherwise; rooms that are not in the file are kept unless *Remove rooms that are not in the file* is ticked. Learned data and heating statistics in the file are added to what is already there (the newest 40 learned measurements per room, and for a day in both the larger number). Thermostats that do not exist on this instance are listed as warnings. Deleting a room also deletes its learned data and statistics.

### Migrating from Schedy

The Schedy part of the *Import / Export* tab: paste your Schedy YAML. A preview appears right away and shows what would be imported (and what cannot be); press *Import* to apply it. Profiles are taken from the `heating_mode() == '...'` expressions, schedules from `schedule_snippets`, and `rescheduling_delay` becomes the room's override duration. Rooms are matched by thermostat entity or created. Anything that could not be converted (extra expressions, `watched_entities`, `schedule_prepend`, ...) is listed in the report.

Afterwards you can remove the `input_select.heizungsmodus` card, the heating-period helpers and the `Heizperiode` automation.

## Troubleshooting

- **Log tab** in the sidebar: why each room is at its current target (profile, schedule, reason), manual changes, overrides, away and season changes, and failed commands. The last 300 events are kept in memory.
- **Home Assistant log:** the same events are written at INFO level; the exact commands sent to thermostats are written at DEBUG level. To enable them:

```yaml
logger:
  logs:
    custom_components.thermoplan: debug
```

- **Download diagnostics** (Settings > Devices & services > Thermoplan > three-dot menu): one JSON file with settings, schedules, plans, each room's config, current decision, override, cutoff, learned model and samples, the last 14 days of heating statistics, the state of every configured entity and the newest 300 log events. Attach it to bug reports.
- Each decision is one entry; the command sent to the thermostat is shown beneath it. *Copy log* copies everything shown (one line per event, details indented).
- Example lines: `Target 26 °C (was 27 °C): schedule (profile 'Home', schedule 'bedroom', block 00:00-07:00)`, `Sent climate.set_temperature {'temperature': 26.0} (thermostat was heat, target 27.0)`, `Manual change detected (21.5 °C on the thermostat, expected 22.0); schedule paused for 60 min`, `Profile changed from 'Home' to 'Away' (presence rule: person.alex changed from 'home' to 'not_home'); 2 manual change(s) cleared`.
- Each room's target sensor has the attributes `reason`, `schedule_target`, `climate_entity` and `override_until`.
- It also shows what comes next: `next_change` (time of the next switch in the schedule in use, within 24 h; empty outside the season or while away without an away profile), `next_target` (target after it, `null` = off), and with learning on `preheat_start` (when preheating starts, or started) and `preheat_minutes` (learned heat-up time; empty when the learned heating power is too low to reach the target, e.g. on a very cold day: preheating then starts as early as *Longest preheating* allows). Card and panel show it as `17:00 → 21.5 °C · preheat 16:20`.

### Windows and Better Thermostat

If Better Thermostat switches a thermostat off because a window is open, Thermoplan leaves it alone: it only switches a thermostat back on if it switched it off itself (or after you press *Reset*, or change the profile). When Better Thermostat turns the thermostat on again, Thermoplan makes sure it is at the planned temperature. You do not need to add window sensors in Thermoplan when Better Thermostat handles them.

## Entities

| Entity | Purpose |
|---|---|
| `select` Profile | Active profile |
| `binary_sensor` Heating season | On inside the heating season; attributes `start` and `end` (MM-DD) |
| `date` Away until | Day you are back; heating resumes that day at the configured time |
| `number` Away days | Days away; 0 = home |
| `binary_sensor` Away | On while away; use it to trigger your own automations (lights, MQTT, vacuum, notifications) |
| `binary_sensor` Problem | On while Thermoplan has a warning, attribute `warnings` |
| `binary_sensor` Free day | On on a holiday or day off found by the free-day sources |
| `sensor` Target (per room) | Current target, attributes `reason`, `schedule_target`, `override_until`, `next_change`, `next_target`, `preheat_start`, `preheat_minutes` |
| `sensor` Heating time today (per room) | Minutes the room was heated today, starts at 0 at midnight. Has long-term statistics: use it in a statistics graph (*Change* per day), dashboards and automations |

## Development

- `prototypes/schedule-editor.html` is a standalone version of the schedule editor (no Home Assistant needed). Open it in a browser to try or change the editing behavior (drawing, moving and resizing blocks, midnight-crossing blocks, undo/redo) before porting changes into `custom_components/thermoplan/frontend/`.
- Engine tests run anywhere: `pip install pytest pyyaml && pytest`. Tests that need Home Assistant run in CI.
- Frontend logic tests (schedule editor, card config) need only Node (24 in CI): `node --test "tests/frontend/*.test.mjs"`.

## License

MIT
