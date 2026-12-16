// Pure logic for the History chart (no DOM).

// compressed history -> [{t, state, attrs}] with attributes carried forward
export function points(list) {
  let attrs = {};
  return (list || []).map((p) => {
    if (p.a) attrs = p.a;
    return { t: (p.lu ?? p.lc ?? p.last_updated ?? 0) * 1000 || Date.parse(p.last_updated), state: p.s ?? p.state, attrs };
  }).sort((a, b) => a.t - b.t);
}

// A window of the room was open: either Thermoplan acted on it (reason) or it was only reported, e.g. when
// Better Thermostat handles the window itself, in "observe" mode or during the open delay (window_open).
export const windowOpen = (p) => p.attrs.reason === "window" || p.attrs.window_open === true;
