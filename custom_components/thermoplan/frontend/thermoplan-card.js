import { STYLE, addStrings, discover, mountOverview, tr } from "./thermoplan-common.js";
import { SEASON_STYLE, seasonPicker } from "./thermoplan-season.js";
import {
  MODES, SWITCHES, cardMode, cardSize, configFromData, editorData, overviewOptions, profileOptions, roomOptions,
} from "./thermoplan-card-config.js";

addStrings(
  {
    ce_mode: "Card type", ce_mode_profiles: "Profile", ce_mode_rooms: "Rooms", ce_mode_full: "Complete",
    ce_title: "Title", ce_show_title: "Show title", ce_rooms: "Rooms to show (none selected = all rooms)",
    ce_profiles: "Profiles to show (none selected = all profiles)",
    ce_show_profiles: "Profiles", ce_show_away: "Away", ce_show_season: "Heating season", ce_show_warnings: "Warnings",
    ce_show_rooms: "Rooms", ce_show_legend: "Colour legend", ce_show_reset: "Button: reset manual changes and holds",
  },
  {
    ce_mode: "Kartentyp", ce_mode_profiles: "Profil", ce_mode_rooms: "Räume", ce_mode_full: "Komplett",
    ce_title: "Titel", ce_show_title: "Titel anzeigen", ce_rooms: "Angezeigte Räume (keiner gewählt = alle Räume)",
    ce_profiles: "Angezeigte Profile (keins gewählt = alle Profile)",
    ce_show_profiles: "Profile", ce_show_away: "Abwesenheit", ce_show_season: "Heizperiode", ce_show_warnings: "Warnungen",
    ce_show_rooms: "Räume", ce_show_legend: "Farblegende", ce_show_reset: "Schaltfläche: manuelle Änderungen und Halten zurücksetzen",
  },
);

class ThermoplanCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._update = null;
    this._config = {};
  }

  setConfig(config) {
    this._config = config || {};
    this.shadowRoot.innerHTML = `<style>${STYLE}${SEASON_STYLE}</style><ha-card><div class="body"></div></ha-card>`;
    this._body = this.shadowRoot.querySelector(".body");
    this._update = mountOverview(this._body, () => this._hass, { ...overviewOptions(this._config), season: seasonPicker });
    if (this._hass) this._update(this._hass);
  }

  set hass(hass) {
    this._hass = hass;
    if (this._update) this._update(hass);
  }

  getCardSize() {
    const found = this._hass ? discover(this._hass) : null;
    const profiles = found?.profile ? this._hass.states[found.profile]?.attributes?.options?.length || 0 : 4;
    return cardSize(this._config, found ? found.rooms.length : 4, profiles);
  }

  static getConfigElement() {
    return document.createElement("thermoplan-card-editor");
  }

  static getStubConfig() {
    return { title: "Thermoplan" };
  }
}

// Card editor: uses Home Assistant's ha-form when it is loaded (it is in the dashboard editor), else plain inputs.
class ThermoplanCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...(config || {}) };
    this._render();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (this._form) this._form.hass = hass;
    // the room and profile lists come from hass: render again once they arrive or change
    const sig = discover(hass).rooms.map((r) => r.entityId + "=" + r.name).join("|") + "#" + this._profiles().join("|");
    if (first || sig !== this._roomSig) { this._roomSig = sig; this._render(); }
  }

  _data() {
    return editorData(this._config);
  }

  _profiles() {
    const found = this._hass ? discover(this._hass) : null;
    return (found?.profile && this._hass.states[found.profile]?.attributes?.options) || [];
  }

  // Only the fields that matter for the chosen card type.
  _schema() {
    const mode = cardMode(this._config);
    const multi = (name, options) => ({ name, selector: { select: { multiple: true, mode: "list", options } } });
    const fields = [
      { name: "mode", selector: { select: { mode: "box", options: MODES.map((m) => ({ value: m, label: tr(this._hass, `ce_mode_${m}`) })) } } },
      { name: "title", selector: { text: {} } },
      { name: "show_title", selector: { boolean: {} } },
    ];
    if (mode !== "rooms") fields.push(multi("profiles", profileOptions(this._profiles(), this._config.profiles)));
    if (mode !== "profiles") fields.push(multi("rooms", roomOptions(this._hass ? discover(this._hass).rooms : [], this._config.rooms)));
    fields.push(...SWITCHES[mode].map((key) => ({ name: `show_${key}`, selector: { boolean: {} } })));
    return fields;
  }

  _label(name) {
    return tr(this._hass, `ce_${name}`);
  }

  _changed(data) {
    const config = configFromData(this._config, data);
    this._config = config;
    this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
  }

  _render() {
    if (!this._config) return;
    if (customElements.get("ha-form")) {
      if (!this._form) {
        this._form = document.createElement("ha-form");
        this._form.computeLabel = (schema) => this._label(schema.name);
        this._form.addEventListener("value-changed", (ev) => { ev.stopPropagation(); this._changed(ev.detail.value); });
        this.replaceChildren(this._form);
      }
      this._form.hass = this._hass;
      this._form.schema = this._schema();
      this._form.data = this._data();
      return;
    }
    this._renderPlain();
  }

  // Fallback without ha-form (and for the screenshot harness).
  _renderPlain() {
    const data = this._data();
    const wrap = document.createElement("div");
    wrap.style.cssText = "display:flex;flex-direction:column;gap:10px;padding:8px 0";
    const emit = () => this._changed(data);
    for (const field of this._schema()) {
      const label = document.createElement("label");
      label.style.cssText = "display:flex;gap:8px;align-items:center";
      if (field.name === "mode") {
        label.style.flexDirection = "column"; label.style.alignItems = "stretch";
        const select = document.createElement("select");
        select.style.padding = "8px";
        for (const option of field.selector.select.options) {
          select.append(Object.assign(document.createElement("option"), { value: option.value, textContent: option.label, selected: option.value === data.mode }));
        }
        select.addEventListener("change", () => { data.mode = select.value; emit(); });
        label.append(this._label(field.name), select);
      } else if (field.selector.text) {
        label.style.flexDirection = "column"; label.style.alignItems = "stretch";
        const input = Object.assign(document.createElement("input"), { type: "text", value: data.title });
        input.style.cssText = "padding:8px;box-sizing:border-box";
        input.addEventListener("change", () => { data.title = input.value; emit(); });
        label.append(this._label(field.name), input);
      } else if (field.selector.boolean) {
        const box = Object.assign(document.createElement("input"), { type: "checkbox", checked: data[field.name] });
        box.addEventListener("change", () => { data[field.name] = box.checked; emit(); });
        label.append(box, this._label(field.name));
      } else {
        label.style.flexDirection = "column"; label.style.alignItems = "flex-start";
        label.append(this._label(field.name));
        for (const option of field.selector.select.options) {
          const row = document.createElement("label");
          const key = field.name;
          const box = Object.assign(document.createElement("input"), { type: "checkbox", checked: data[key].includes(option.value) });
          box.addEventListener("change", () => {
            data[key] = box.checked ? [...data[key], option.value] : data[key].filter((id) => id !== option.value);
            emit();
          });
          row.append(box, " ", option.label);
          label.append(row);
        }
      }
      wrap.append(label);
    }
    this.replaceChildren(wrap);
  }
}

customElements.define("thermoplan-card-editor", ThermoplanCardEditor);
customElements.define("thermoplan-card", ThermoplanCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "thermoplan-card",
  name: "Thermoplan",
  description: "Heating profile dropdown, rooms with their targets, or both",
  preview: false,
});
