// Pure logic for entity pickers (no DOM): which entities to list, labels, search and sort order.

export const OPENING_CLASSES = ["window", "door", "opening", "garage_door"];

const nameOf = (states, id) => states[id]?.attributes?.friendly_name || id;
const fold = (text) => String(text).toLocaleLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");

// Options for a multi-select entity list, sorted A-Z by friendly name (then entity id).
// Without a query only entities passing `filter` are listed; a query searches every entity
// of the domain (name and entity id, accents ignored) so sensors without a device class can be found.
// Selected entities are always listed, also when they no longer exist.
export function entityOptions(states, { prefix, filter = () => true, selected = [], query = "", exclude = [] }) {
  const words = fold(query).split(/\s+/).filter(Boolean);
  const ids = Object.keys(states).filter((id) => id.startsWith(prefix) && !exclude.includes(id)
    && (words.length ? true : filter(states[id])));
  const options = [...new Set([...ids, ...selected])].map((id) => ({ id, name: nameOf(states, id) }))
    .filter((o) => !words.length || words.every((w) => fold(o.name + " " + o.id).includes(w)));
  return options.sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: "base" }) || a.id.localeCompare(b.id));
}

export const isOpening = (st) => OPENING_CLASSES.includes(st?.attributes?.device_class);
