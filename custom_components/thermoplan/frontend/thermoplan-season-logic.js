// Pure heating season logic for the month strip (no DOM), tested with `node --test` (tests/frontend).
// A date is [month, day] like the integration's settings (season_start / season_end), without a year.
// The strip is one leap year (366 days) so 29 Feb exists; positions are fractions 0..1 of the strip.

export const MONTH_DAYS = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
const YEAR = 366;
const START_OF = MONTH_DAYS.reduce((acc, days, i) => [...acc, acc[i] + days], [0]); // day index of each 1st

export const validDate = (md) => Array.isArray(md) && Number.isInteger(md[0]) && Number.isInteger(md[1])
  && md[0] >= 1 && md[0] <= 12 && md[1] >= 1 && md[1] <= MONTH_DAYS[md[0] - 1];

// [month, day] -> day index 0..365 and back
export const dayIndex = ([month, day]) => START_OF[month - 1] + day - 1;
export function fromDayIndex(index) {
  const i = ((Math.round(index) % YEAR) + YEAR) % YEAR;
  let month = 0;
  while (i >= START_OF[month + 1]) month += 1;
  return [month + 1, i - START_OF[month] + 1];
}

// Left edge of a day on the strip, and the day under a strip position (clamped to the year).
export const position = (md) => dayIndex(md) / YEAR;
export const dateAt = (fraction) => fromDayIndex(Math.min(YEAR - 1, Math.max(0, Math.floor(fraction * YEAR))));

// The start handle sits on the left edge of the start day, the end handle on the right edge of the end day.
export const handlePositions = (start, end) => ({ start: position(start), end: (dayIndex(end) + 1) / YEAR });

// Highlighted parts of the strip as [from, to] fractions; a season over the new year gives two parts.
export function segments(start, end) {
  const { start: a, end: b } = handlePositions(start, end);
  if (dayIndex(start) <= dayIndex(end)) return [[a, b]];
  return [[0, b], [a, 1]];
}

// Same rule as engine/season.py: both ends inclusive, wrapping over the new year.
export function inSeason(md, start, end) {
  const d = dayIndex(md); const s = dayIndex(start); const e = dayIndex(end);
  return s <= e ? s <= d && d <= e : d >= s || d <= e;
}

// Whole days from `today` (a Date, local time) to the next `md` (0 = today). 29 Feb is taken in the next leap year.
export function daysUntil(today, md) {
  const base = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  for (let year = base.getFullYear(); year <= base.getFullYear() + 8; year += 1) {
    const target = new Date(year, md[0] - 1, md[1]);
    if (target.getMonth() !== md[0] - 1) continue; // 29 Feb in a common year
    if (target >= base) return Math.round((target - base) / 86400000);
  }
  return null;
}

// What the header says: active with days left until the end (inclusive), or days until the start.
export function status(today, start, end) {
  const md = [today.getMonth() + 1, today.getDate()];
  if (inSeason(md, start, end)) return { active: true, days: daysUntil(today, end) + 1 };
  return { active: false, days: daysUntil(today, start) };
}

// Move one end of the season to `md`. Start and end may not be the same day (that would be a one-day season,
// which nobody means when dragging one handle onto the other); then the other end moves along by a day.
export function moveEnd(season, which, md) {
  const next = { start: [...season.start], end: [...season.end], [which]: [...md] };
  if (dayIndex(next.start) === dayIndex(next.end)) {
    const other = which === "start" ? "end" : "start";
    next[other] = fromDayIndex(dayIndex(md) + (which === "start" ? 1 : -1));
  }
  return next;
}

// "MM-DD" (the heating season sensor's attributes) <-> [month, day]
export const parseMd = (text) => {
  const m = /^(\d{1,2})-(\d{1,2})$/.exec(String(text ?? ""));
  const md = m ? [Number(m[1]), Number(m[2])] : null;
  return md && validDate(md) ? md : null;
};
export const formatMd = ([month, day]) => `${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
