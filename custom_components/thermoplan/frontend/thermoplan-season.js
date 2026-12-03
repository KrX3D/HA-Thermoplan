// Heating season month strip: 12 months with the season highlighted, a line for today and two handles to drag
// (day exact). Tapping the strip shows start and end; tapping one of them opens a month + day picker.
// Used by the card (saves via thermoplan/set_season) and the Settings tab (edits the draft, saved with the tab).
import { addStrings, h, tr } from "./thermoplan-common.js";
import { MONTH_DAYS, dateAt, handlePositions, inSeason, moveEnd, position, segments, status } from "./thermoplan-season-logic.js";

addStrings(
  {
    sp_title: "Heating season", sp_start: "Start", sp_end: "End",
    sp_active: "active, {n} days left", sp_active_1: "active, last day", sp_inactive: "starts in {n} days", sp_inactive_1: "starts tomorrow",
    sp_hint: "Drag the handles or pick a date. The blue line is today.", sp_readonly: "Only administrators can change the heating season.",
    sp_save_failed: "Could not save the heating season",
  },
  {
    sp_title: "Heizperiode", sp_start: "Beginn", sp_end: "Ende",
    sp_active: "aktiv, noch {n} Tage", sp_active_1: "aktiv, letzter Tag", sp_inactive: "beginnt in {n} Tagen", sp_inactive_1: "beginnt morgen",
    sp_hint: "Griffe ziehen oder Datum wählen. Die blaue Linie ist heute.", sp_readonly: "Nur Administratoren können die Heizperiode ändern.",
    sp_save_failed: "Heizperiode konnte nicht gespeichert werden",
  },
);

export const SEASON_STYLE = `
  .season { margin-bottom: 12px; }
  .season-head { display: flex; align-items: baseline; gap: 8px; margin-bottom: 6px; }
  .season-head b { font-weight: 500; flex: 1; }
  .season-status { font-size: 0.8em; color: var(--secondary-text-color); }
  .season-status.on { color: var(--success-color, #43a047); }
  .strip { position: relative; display: grid; grid-template-columns: repeat(12, 1fr); gap: 2px; height: 32px;
    cursor: pointer; touch-action: pan-y; user-select: none; -webkit-user-select: none; }
  .strip .month { display: grid; place-items: center; border-radius: 4px; font-size: 0.72em; overflow: hidden;
    background: var(--secondary-background-color); color: var(--secondary-text-color); }
  .strip .month span { position: relative; z-index: 2; pointer-events: none; }
  .strip .month.in { color: var(--primary-text-color); }
  .strip .seg { position: absolute; top: 0; bottom: 0; background: rgba(255, 112, 67, 0.38); border-radius: 4px; pointer-events: none; z-index: 1; }
  .strip .today { position: absolute; top: -3px; bottom: -3px; width: 2px; margin-left: -1px; background: var(--primary-color); pointer-events: none; z-index: 2; }
  .strip .handle { position: absolute; top: 50%; width: 28px; height: 44px; margin-left: -14px; transform: translateY(-50%);
    cursor: ew-resize; z-index: 3; touch-action: none; background: none; border: 0; padding: 0; }
  .strip .handle::before { content: ""; position: absolute; left: 7px; top: 4px; bottom: 4px; width: 14px; border-radius: 7px;
    background: #ff7043; border: 2px solid var(--card-background-color, #1c1c1c); box-sizing: border-box; }
  .strip .handle:focus-visible::before { outline: 2px solid var(--primary-color); }
  .strip .tip { position: absolute; bottom: calc(100% + 6px); transform: translateX(-50%); white-space: nowrap; z-index: 4;
    background: var(--primary-text-color); color: var(--card-background-color, #1c1c1c); font-size: 0.75em; padding: 2px 6px; border-radius: 4px; pointer-events: none; }
  .season-detail { margin-top: 10px; }
  .season-range { display: flex; gap: 8px; }
  .season-range button { flex: 1; text-align: left; font: inherit; color: var(--primary-text-color); cursor: pointer;
    background: var(--secondary-background-color); border: 0; border-radius: 8px; padding: 6px 10px; }
  .season-range button[disabled] { cursor: default; }
  .season-range button small { display: block; font-size: 0.75em; color: var(--secondary-text-color); }
  .season-range button.open { outline: 2px solid var(--primary-color); }
  .season-pop { margin-top: 8px; padding: 10px; border-radius: 10px; background: var(--secondary-background-color); }
  .season-pop .months { display: grid; grid-template-columns: repeat(6, 1fr); gap: 4px; }
  .season-pop .days { display: grid; grid-template-columns: repeat(auto-fill, minmax(34px, 1fr)); gap: 3px; margin-top: 8px; }
  .season-pop button { font: inherit; font-size: 0.85em; border: 0; border-radius: 6px; padding: 6px 0; cursor: pointer;
    background: var(--card-background-color, #1c1c1c); color: var(--primary-text-color); }
  .season-pop .days button { height: 30px; padding: 0; }
  .season-pop button.sel { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .season-hint { font-size: 0.75em; color: var(--secondary-text-color); margin-top: 6px; }
  .season-error { font-size: 0.8em; color: var(--error-color, #db4437); margin-top: 6px; }
`;

const fmt = (T) => (text, n) => T(text).replace("{n}", n);

// Build the picker. `expanded`: start/end always shown (Settings tab). `onChange(start, end)` is called once a
// drag ends or a day is picked; it may return a promise (the card saves), a rejection shows an error.
// Returns { el, update(hass, { start, end, readOnly }) }.
export function seasonPicker({ expanded = false, onChange }) {
  let hass = null;
  let value = null; // { start, end } shown now
  let readOnly = true;
  let open = expanded;
  let editing = null; // "start" | "end" while the month/day picker is open
  let pickMonth = null;
  let drag = null; // { which, moved, pointerId }
  let pending = null; // value sent, not yet confirmed by hass
  let error = "";
  const T = (key) => tr(hass, key);

  const status_ = h("span", { class: "season-status" });
  const title = h("b", {});
  const strip = h("div", { class: "strip" });
  const months = Array.from({ length: 12 }, () => h("div", { class: "month" }));
  const today = h("div", { class: "today" });
  const tip = h("div", { class: "tip", hidden: true });
  const handles = { start: h("button", { class: "handle", type: "button" }), end: h("button", { class: "handle", type: "button" }) };
  let segEls = [];
  strip.append(...months, today, handles.start, handles.end, tip);
  const detail = h("div", { class: "season-detail" });
  const errorEl = h("div", { class: "season-error", hidden: true });
  const el = h("div", { class: "season" }, h("div", { class: "season-head" }, title, status_), strip, detail, errorEl);

  const longDate = ([month, day]) => new Date(2024, month - 1, day).toLocaleDateString(hass?.language, { day: "numeric", month: "long" });
  const shortMonth = (month) => new Date(2024, month - 1, 1).toLocaleDateString(hass?.language, { month: "short" }).replace(".", "");

  const emit = (next) => {
    value = next;
    error = "";
    const result = onChange?.(next.start, next.end);
    if (result && typeof result.then === "function") {
      pending = { ...next, at: Date.now() };
      result.catch((err) => { pending = null; error = `${T("sp_save_failed")}: ${err?.message || err}`; draw(); });
    }
    draw();
  };

  // --- dragging (pointer events work for mouse, touch and pen) ---
  const fractionAt = (ev) => {
    const rect = strip.getBoundingClientRect();
    return rect.width ? (ev.clientX - rect.left) / rect.width : 0;
  };
  for (const which of ["start", "end"]) {
    const handle = handles[which];
    handle.addEventListener("pointerdown", (ev) => {
      if (readOnly) return;
      ev.preventDefault();
      ev.stopPropagation();
      handle.setPointerCapture?.(ev.pointerId);
      drag = { which, moved: false, before: value };
    });
    handle.addEventListener("pointermove", (ev) => {
      if (!drag || drag.which !== which) return;
      // the end handle sits after its day, so it picks the day left of the pointer
      const md = dateAt(fractionAt(ev) - (which === "end" ? 1 / 366 / 2 : -1 / 366 / 2));
      const next = moveEnd(value, which, md);
      if (next.start.join() === value.start.join() && next.end.join() === value.end.join()) return;
      drag.moved = true;
      value = next;
      draw();
    });
    const finish = (ev) => {
      if (!drag || drag.which !== which) return;
      const { moved } = drag;
      drag = null;
      handle.releasePointerCapture?.(ev.pointerId);
      if (moved) emit(value); else draw();
    };
    handle.addEventListener("pointerup", finish);
    handle.addEventListener("pointercancel", (ev) => { if (drag) { value = drag.before; } finish(ev); });
    // keyboard: arrows move one day, page keys one month
    handle.addEventListener("keydown", (ev) => {
      if (readOnly) return;
      const step = { ArrowLeft: -1, ArrowRight: 1, PageDown: -30, PageUp: 30 }[ev.key];
      if (!step) return;
      ev.preventDefault();
      const from = which === "start" ? value.start : value.end;
      const md = dateAt((position(from) * 366 + step + 0.5) / 366);
      emit(moveEnd(value, which, md));
    });
  }
  strip.addEventListener("click", (ev) => {
    if (expanded || ev.target.closest(".handle")) return;
    open = !open;
    if (!open) editing = null;
    draw();
  });

  const drawDetail = () => {
    detail.hidden = !open;
    if (!open) return;
    const chip = (which) => h("button", {
      type: "button", class: editing === which ? "open" : "", disabled: readOnly,
      onclick: () => { editing = editing === which ? null : which; pickMonth = value[which][0]; draw(); },
    }, h("small", {}, T(which === "start" ? "sp_start" : "sp_end")), longDate(value[which]));
    const children = [h("div", { class: "season-range" }, chip("start"), chip("end"))];
    if (editing && !readOnly) {
      const current = value[editing];
      const month = pickMonth || current[0];
      children.push(h("div", { class: "season-pop" },
        h("div", { class: "months" }, ...Array.from({ length: 12 }, (_, i) => h("button", {
          type: "button", class: i + 1 === month ? "sel" : "", onclick: () => { pickMonth = i + 1; draw(); },
        }, shortMonth(i + 1)))),
        h("div", { class: "days" }, ...Array.from({ length: MONTH_DAYS[month - 1] }, (_, i) => h("button", {
          type: "button", class: month === current[0] && i + 1 === current[1] ? "sel" : "",
          onclick: () => { const which = editing; editing = null; emit(moveEnd(value, which, [month, i + 1])); },
        }, String(i + 1))))));
    }
    children.push(h("div", { class: "season-hint" }, T(readOnly ? "sp_readonly" : "sp_hint")));
    detail.replaceChildren(...children);
  };

  const draw = () => {
    if (!value) return;
    title.textContent = T("sp_title");
    months.forEach((m, i) => {
      m.replaceChildren(h("span", {}, shortMonth(i + 1)));
      m.classList.toggle("in", inSeason([i + 1, 15], value.start, value.end));
    });
    segEls.forEach((s) => s.remove());
    segEls = segments(value.start, value.end).map(([a, b]) => h("div", { class: "seg", style: `left:${a * 100}%;width:${(b - a) * 100}%` }));
    strip.prepend(...segEls);
    const pos = handlePositions(value.start, value.end);
    for (const which of ["start", "end"]) {
      handles[which].style.left = `${pos[which] * 100}%`;
      handles[which].hidden = readOnly;
      handles[which].title = `${T(which === "start" ? "sp_start" : "sp_end")}: ${longDate(value[which])}`;
      handles[which].setAttribute("aria-label", handles[which].title);
    }
    tip.hidden = !drag;
    if (drag) {
      tip.style.left = `${pos[drag.which] * 100}%`;
      tip.textContent = longDate(value[drag.which]);
    }
    const now = new Date();
    today.style.left = `${position([now.getMonth() + 1, now.getDate()]) * 100 + 100 / 366 / 2}%`;
    const st = status(now, value.start, value.end);
    const say = fmt(T);
    status_.textContent = "● " + (st.active
      ? (st.days === 1 ? T("sp_active_1") : say("sp_active", st.days))
      : (st.days === 1 ? T("sp_inactive_1") : say("sp_inactive", st.days)));
    status_.classList.toggle("on", st.active);
    errorEl.hidden = !error;
    errorEl.textContent = error;
    drawDetail();
  };

  return {
    el,
    update(nextHass, { start, end, readOnly: ro = false }) {
      hass = nextHass;
      readOnly = ro;
      if (drag || editing) { if (!value) value = { start, end }; return; } // do not jump while the user edits
      const same = (a, b) => a && b && a.start.join() === b.start.join() && a.end.join() === b.end.join();
      // keep a sent value until hass confirms it (or 15 s pass)
      if (pending && !same(pending, { start, end }) && Date.now() - pending.at < 15000) return draw();
      pending = null;
      if (!same(value, { start, end })) value = { start: [...start], end: [...end] };
      draw();
    },
  };
}
