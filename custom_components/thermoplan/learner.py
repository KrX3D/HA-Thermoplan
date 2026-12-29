"""Learning: preheating and coasting from the fitted room model."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN

from .engine import learning as learn
from .engine.accuracy import MAX_HEATUPS, HeatUp, judge
from .engine.adjust import adjust
from .engine.decision import Reason
from .engine.schedule import Schedule, next_change, next_switch
from .model import RoomConfig
from .runtime import LEARN_SETTLE, RoomRuntime


def _preheat_window(lead: float | None, cfg: dict) -> float:
    """Minutes before the block at which preheating starts; ``lead`` None = the target is out of reach."""
    longest = float(cfg["max_lead"])
    return longest if lead is None else min(lead + 5, longest)


class LearningMixin:
    """Part of the Controller; uses its ``hass``, ``data``, ``rooms``, ``runtime`` and ``log``."""

    def _fit(self, room_id: str) -> learn.Model:
        raw = self.data.learning.get(room_id, {}).get("samples", [])
        return learn.fit([learn.Sample.from_dict(s) for s in raw])

    def _outdoor_any(self, room: RoomConfig) -> float | None:
        """Outdoor temperature for the model: the room's or the global sensor, else the forecast's weather entity."""
        for cutoff in (self._cutoff_for(room), self.data.settings.cutoff):
            value = self._outdoor(cutoff)
            if value is not None:
                return value
        entity = self.data.settings.feature("forecast").get("entity")
        state = self.hass.states.get(entity) if entity else None
        try:
            return float(state.attributes["temperature"]) if state is not None else None
        except (KeyError, TypeError, ValueError):
            return None

    def _learning_active(self, room: RoomConfig) -> bool:
        return bool(self.data.settings.feature("learning")["enabled"] and room.learn_enabled)

    def _learning_pause(self, room: RoomConfig, rt: RoomRuntime, now: datetime) -> str | None:
        """Why the room's data must not be learned right now; None when it can be.

        Heat-ups while a window is open, a thermostat is unavailable or still starting, or the real
        thermostat does not follow (its setpoint or Better Thermostat's valve demand) would teach far too long heat-up times.
        """
        if rt.window_since is not None or self.device_window_open(room):
            return "window open"
        entities = [*room.climates, *([room.real_entity] if room.real_enabled and room.real_entity else [])]
        states = [self.hass.states.get(entity) for entity in entities]
        down = [e for e, st in zip(entities, states) if st is None or st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)]
        if down:
            rt.learn_settle_until = now + LEARN_SETTLE
            return f"{', '.join(down)} unavailable"
        if self._started_at is not None and now - self._started_at < LEARN_SETTLE:
            return "starting"
        if rt.learn_settle_until is not None:
            if now < rt.learn_settle_until:
                return "thermostat starting up again"
            rt.learn_settle_until = None
        gap = self.real_setpoint_gap(room, states[0])
        if gap is not None and gap >= float(self.data.settings.feature("warnings")["mismatch"]):
            return f"the real thermostat does not follow (setpoint differs by {gap:g} °C)"
        if self.bt_ignored(rt, now):
            return f"the real thermostat does not follow Better Thermostat ({rt.bt_no_effect[0]:.0f} % asked for)"
        return None

    async def _learn_sample(self, room: RoomConfig, rt: RoomRuntime, now: datetime) -> None:
        """Feed the segment tracker with what the thermostat does right now."""
        if not self._learning_active(room):
            rt.tracker = learn.SegmentTracker()
            rt.learn_paused = None
            return
        pause = self._learning_pause(room, rt, now)
        if pause != rt.learn_paused:
            # the window and Thermoplan's own start are logged elsewhere or expected
            quiet = {pause, rt.learn_paused} <= {None, "window open", "starting"}
            if not quiet:
                self.log(f"Learning paused: {pause}" if pause else "Learning resumed", room.name, kind="learning")
            rt.learn_paused = pause
        current = self.room_temperature(room)
        if pause is not None or current is None:
            # ends the running segment; what was measured before the pause is still a valid sample
            sample = rt.tracker.update(now, None, None, None, valid=False)
        else:
            state = self.hass.states.get(room.climates[0])
            try:
                setpoint = float(state.attributes.get("temperature"))
            except (TypeError, ValueError):
                setpoint = None
            kind = learn.classify(state.state, current, setpoint, self._heating_signal(room) or state.attributes.get("hvac_action"))
            sample = rt.tracker.update(now, kind, current, self._outdoor_any(room))
        if sample is None:
            return
        entry = self.data.learning.setdefault(room.id, {"samples": []})
        entry["samples"] = (entry["samples"] + [sample.to_dict()])[-learn.MAX_SAMPLES:]
        self.models[room.id] = self._fit(room.id)
        what = "heated up" if sample.kind == learn.HEAT else "cooled down"
        self.log(
            f"Learned: the room {what} {abs(sample.delta):.1f} °C in {sample.minutes:.0f} min "
            f"({abs(sample.rate) * 60:.1f} °C/h, outdoor {sample.t_out if sample.t_out is not None else '?'} °C)",
            room.name, kind="learning",
        )
        await self._store.async_save(self.data)

    def _learned_target(
        self, room: RoomConfig, rt: RoomRuntime, now: datetime, schedule: Schedule | None,
        free_weekday: int | None, current_target: float | None, offset: float,
        minimum: float | None, maximum: float | None,
    ) -> tuple[float, str] | None:
        """Preheat before a warmer block or coast before a cooler one, when the model is ready."""
        cfg = self.data.settings.feature("learning")
        rt.learning, rt.learn_note = None, ""
        held = rt.learn_state
        if held and now < held["until"] and schedule != rt.learn_schedule:
            # another profile or plan, or the schedule was edited: that block may not exist any more
            preheating = held["kind"] == "preheat"
            if preheating:
                rt.heatup = None
            rt.learn_state = None
            self.log(f"{'Preheating' if preheating else 'Coasting'} stopped: the schedule in use changed", room.name, kind="learning")
        if not self._learning_active(room) or schedule is None or current_target is None:
            rt.learn_state = None
            return None
        # keep an earlier decision until the block starts (no flapping)
        held = rt.learn_state
        if held and now < held["until"]:
            rt.learning, rt.learn_note = held["kind"], held["note"]
            return held["target"], held["note"]
        rt.learn_state, rt.learn_schedule = None, schedule
        model = self.models.get(room.id) or learn.Model(None, None, 0, 0)
        cur = self.room_temperature(room)
        if cur is None:
            return None
        change = next_change(schedule, now, free_weekday, horizon=int(cfg["max_lead"]) + 15)
        if change is None:
            return None
        minutes, raw_next = change
        next_target, _ = adjust(raw_next, offset=offset, minimum=minimum, maximum=maximum)
        if next_target is None:
            return None
        outdoor = self._outdoor_any(room)
        at = now + timedelta(minutes=minutes)
        if cfg["preheat"] and next_target > current_target + 0.5 and cur < next_target - 0.2 and model.ready(int(cfg["min_samples"])):
            lead = learn.time_to_reach(model, cur, next_target, outdoor)
            if minutes <= _preheat_window(lead, cfg):
                if lead is None:
                    note = (
                        f"preheating for {at:%H:%M}: {next_target:g} °C is out of reach with the learned heating power "
                        f"(room {cur:g} °C, outdoor {'?' if outdoor is None else f'{outdoor:g}'} °C), "
                        f"so it starts as early as allowed ({cfg['max_lead']:g} min)"
                    )
                else:
                    note = f"preheating for {at:%H:%M}: about {lead:.0f} min needed from {cur:g} °C"
                rt.learn_state = {"kind": "preheat", "target": next_target, "until": at, "note": note, "start": now, "lead": lead}
                rt.learning, rt.learn_note = "preheat", note
                self.log(f"Preheating started: {note}", room.name, kind="learning")
                return next_target, note
        if cfg["coast"] and next_target < current_target - 0.5 and cur > next_target and model.k is not None:
            predicted = learn.temp_after(model, cur, minutes, outdoor, heating=False)
            later = next_change(schedule, at, free_weekday, horizon=int(cfg["coast_min_block"]) + 5)
            short_dip = later is not None and later[0] < int(cfg["coast_min_block"])  # heats up again soon
            if predicted is not None and predicted >= next_target + float(cfg["coast_margin"]) and not short_dip:
                note = f"coasting until {at:%H:%M}: without heating about {predicted:.1f} °C by then"
                rt.learn_state = {"kind": "coast", "target": next_target, "until": at, "note": note}
                rt.learning, rt.learn_note = "coast", note
                self.log(f"Coasting started: {note}", room.name, kind="learning")
                return next_target, note
        return None

    def _plan_next(
        self, room: RoomConfig, rt: RoomRuntime, now: datetime, schedule: Schedule | None,
        free_weekday: int | None, current_target: float | None, offset: float,
        minimum: float | None, maximum: float | None,
    ) -> None:
        """Next schedule switch and the (planned) preheat start, for the room sensor's attributes."""
        rt.next_at = rt.next_target = rt.preheat_start = rt.preheat_minutes = None
        if schedule is None:  # no schedule, outside the season or away without an away profile
            return
        held = rt.learn_state
        if held and held["kind"] == "preheat" and now < held["until"]:  # preheating right now
            rt.next_at, rt.next_target = held["until"], held["target"]
            rt.preheat_start = held.get("start")
            rt.preheat_minutes = round(held["lead"]) if held.get("lead") is not None else None
            return
        change = next_switch(schedule, now, free_weekday)
        if change is None:
            return
        minutes, raw_next = change
        rt.next_at = now.replace(second=0, microsecond=0) + timedelta(minutes=minutes)
        rt.next_target = adjust(raw_next, offset=offset, minimum=minimum, maximum=maximum)[0] if raw_next is not None else None
        cfg = self.data.settings.feature("learning")
        cur = self.room_temperature(room)
        model = self.models.get(room.id)
        if (
            rt.next_target is None or current_target is None or cur is None or model is None
            or not cfg["preheat"] or not self._learning_active(room)
            or rt.next_target <= current_target + 0.5 or cur >= rt.next_target - 0.2
            or not model.ready(int(cfg["min_samples"]))
        ):
            return
        lead = learn.time_to_reach(model, cur, rt.next_target, self._outdoor_any(room))
        rt.preheat_minutes = None if lead is None else round(lead)
        rt.preheat_start = rt.next_at - timedelta(minutes=_preheat_window(lead, cfg))

    def _heatup_blocked(self, room: RoomConfig, rt: RoomRuntime, target: float) -> str | None:
        """Why the room is not heated to the preheating target right now; None when it is."""
        if rt.learn_paused is not None:
            return rt.learn_paused
        decision = rt.decision
        if decision.reason not in (Reason.SCHEDULE, Reason.DEFAULT):
            return str(decision.reason).replace("_", " ")
        if decision.target < target:
            return "the target was lowered"
        state = self.hass.states.get(room.climates[0])
        return "thermostat off" if state is not None and state.state == "off" else None

    async def _track_heatup(self, room: RoomConfig, rt: RoomRuntime, now: datetime) -> None:
        """Compare each preheating with when the room really was warm (needs this evaluation's decision)."""
        if not self._learning_active(room):
            rt.heatup = None
            return
        current = self.room_temperature(room)
        held = rt.learn_state
        started = held is not None and held["kind"] == "preheat" and held["start"] == now
        run, record = rt.heatup, None
        if run is not None:
            record = run.update(now, current, self._heatup_blocked(room, rt, run.target))
            if record is None and run.dropped is None and started:
                record = run.end(now, "preheating for the next block started")
            if record is not None or run.dropped is not None:
                rt.heatup = None
        if started and held["lead"] is not None:  # without a predicted time there is nothing to rate
            rt.heatup = HeatUp(
                now, held["until"].replace(second=0, microsecond=0), held["target"], held["lead"], current, self._outdoor_any(room)
            )
            # never really started (window open, cutoff, ...): _heatup_blocked drops it after a few minutes
            rt.heatup.update(now, current, self._heatup_blocked(room, rt, held["target"]))
        if record is None:
            if run is not None and run.dropped is not None and run.blocked_since != run.start:
                self.log(f"Preheating for {run.due:%H:%M} not rated: {run.dropped}", room.name, kind="learning")
            return
        entry = self.data.learning.setdefault(room.id, {"samples": []})
        entry["heatups"] = [*entry.get("heatups", []), record][-MAX_HEATUPS:]
        rated = judge(record)
        if rated["offset"] is None:
            text = f"{record['target']:g} °C not reached for {run.due:%H:%M}, last {record['t_end']:g} °C (planned {record['planned']} min)"
        else:
            offset = rated["offset"]
            when = "at the start of the block" if offset == 0 else f"{abs(offset)} min {'after' if offset > 0 else 'before'} {run.due:%H:%M}"
            text = f"warm {when} (planned {record['planned']} min, took {rated['actual']} min)"
        self.log(f"Preheating result: {text}", room.name, kind="learning")
        await self._store.async_save(self.data)

    def learning_overview(self) -> dict:
        """Everything the Learning tab shows."""
        cfg = self.data.settings.feature("learning")
        rooms = []
        for room in self.rooms.values():
            model = self.models.get(room.id) or learn.Model(None, None, 0, 0)
            outdoor = self._outdoor_any(room)
            example = learn.time_to_reach(model, 18.0, 20.0, outdoor) if model.power else None
            rooms.append({
                "id": room.id, "name": room.name, "enabled": room.learn_enabled,
                "k": model.k, "power": model.power, "n_heat": model.n_heat, "n_idle": model.n_idle,
                "ready": model.ready(int(cfg["min_samples"])), "outdoor": outdoor,
                "example_minutes": example,
                "state": self.runtime[room.id].learning, "note": self.runtime[room.id].learn_note,
                "samples": list(reversed(self.data.learning.get(room.id, {}).get("samples", [])))[:15],
                "all_samples": self.data.learning.get(room.id, {}).get("samples", []),
                "heatups": [judge(r) for r in reversed(self.data.learning.get(room.id, {}).get("heatups", []))],
                "thermostats": room.climates, "room_temperature": self.room_temperature(room),
            })
        events = [e for e in reversed(self.events) if e.get("kind") == "learning"][:30]
        return {"settings": cfg, "rooms": rooms, "events": events}

    async def async_reset_learning(self, room_id: str | None = None) -> None:
        for rid in list(self.rooms):
            if room_id is None or rid == room_id:
                self.data.learning.pop(rid, None)
                self.models[rid] = learn.Model(None, None, 0, 0)
                self.runtime[rid].learn_state = None
                self.runtime[rid].heatup = None
                self.runtime[rid].tracker = learn.SegmentTracker()
        self.log("Learning reset" + (f" for {self.rooms[room_id].name}" if room_id in self.rooms else " for all rooms"), kind="learning")
        await self._store.async_save(self.data)
        await self.async_evaluate()
