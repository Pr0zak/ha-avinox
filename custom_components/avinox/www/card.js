// The bike card. Home Assistant lists it in the "Add card" dialog.

const MODES = [
  ["eco", "Eco", "#4caf50"],
  ["trail", "Trail", "#2196f3"],
  ["turbo", "Turbo", "#f44336"],
  ["auto", "Auto", "#ab47bc"],
  ["boost", "Boost", "#ff9800"],
  ["off", "Off", "#9e9e9e"],
];
const UNKNOWN = new Set(["unknown", "unavailable"]);

const PARTS = [
  ["show_range", "Range"],
  ["show_last_ride", "Last ride"],
  ["show_modes", "Time in each mode"],
  ["show_totals", "All rides"],
];

const STYLE = `
  :host { display: block; }
  ha-card { height: 100%; box-sizing: border-box; padding: 16px; container-type: inline-size; }
  button { all: unset; cursor: pointer; border-radius: 8px; min-width: 0; }
  button:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .head { display: flex; align-items: center; gap: 12px; }
  .head ha-icon { --mdc-icon-size: 28px; color: var(--accent); }
  .name { font-size: 1.1em; font-weight: 500; flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .battery { font-size: 1.7em; font-weight: 500; line-height: 1; }
  .bar { position: relative; height: 10px; border-radius: 5px; margin: 14px 0 8px; background: var(--divider-color); }
  .fill { height: 100%; border-radius: 5px; background: var(--accent); }
  .limit { position: absolute; top: -3px; bottom: -3px; width: 2px; background: var(--primary-text-color); }
  .status, .label, h3 { color: var(--secondary-text-color); }
  .status { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 2px 12px; font-size: .9em; }
  h3 { font-size: .9em; font-weight: 500; margin: 18px 0 8px; }
  .grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px 12px; }
  .grid button { display: flex; flex-direction: column; gap: 1px; }
  .label { font-size: .8em; }
  .value { font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .modes { display: flex; gap: 2px; height: 8px; border-radius: 4px; overflow: hidden; margin-top: 14px; }
  .legend { display: flex; flex-wrap: wrap; gap: 4px 14px; margin-top: 8px; font-size: .8em; color: var(--secondary-text-color); }
  .dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 5px; }
  .empty { color: var(--secondary-text-color); }
  @container (max-width: 320px) { .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
`;

/** The bikes: device ID to its entities, by translation key. */
function bikes(hass) {
  const found = {};
  for (const e of Object.values(hass.entities)) {
    if (e.platform !== "avinox" || !e.device_id || !e.translation_key) continue;
    (found[e.device_id] ??= {})[e.translation_key] = e.entity_id;
  }
  return found;
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "style") node.style.cssText = v;
    else if (k === "onclick") node.addEventListener("click", v);
    else node.setAttribute(k, v);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined));
  return node;
}

class AvinoxCard extends HTMLElement {
  static getStubConfig(hass) {
    const device = Object.keys(bikes(hass))[0];
    return device ? { device } : {};
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "device", selector: { device: { integration: "avinox" } } },
        { name: "name", selector: { text: {} } },
        ...PARTS.map(([name]) => ({ name, default: true, selector: { boolean: {} } })),
      ],
      computeLabel: (field) =>
        ({ device: "Bike", name: "Name", ...Object.fromEntries(PARTS) })[field.name],
    };
  }

  setConfig(config) {
    this._config = config;
    this._seen = undefined;
    if (this._hass) this._update();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._config) this._update();
  }

  getCardSize() {
    return 3 + 2 * PARTS.filter(([part]) => this._shows(part)).length;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  _shows(part) {
    return this._config?.[part] !== false;
  }

  _update() {
    const hass = this._hass;
    const all = bikes(hass);
    const device = this._config.device || Object.keys(all)[0];
    this._ids = all[device] || {};
    // Home Assistant sets hass on every change of any entity.
    const seen = [device, hass.devices[device], hass.locale, ...Object.values(this._ids).map((id) => hass.states[id])];
    if (this._seen?.length === seen.length && seen.every((v, i) => v === this._seen[i])) return;
    this._seen = seen;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this.shadowRoot.replaceChildren(el("style", {}, STYLE), this._render(hass.devices[device]));
  }

  /** The state of a sensor, or undefined when it is turned off or has no value. */
  _state(key) {
    const state = this._hass.states[this._ids[key]];
    return state && !UNKNOWN.has(state.state) ? state : undefined;
  }

  _number(key) {
    const state = this._state(key);
    return state ? Number(state.state) : undefined;
  }

  _text(key) {
    const state = this._state(key);
    return state ? this._hass.formatEntityState(state) : undefined;
  }

  _seconds(key) {
    const state = this._state(key);
    return Number(state?.state) * { s: 1, min: 60, h: 3600, d: 86400 }[state?.attributes.unit_of_measurement];
  }

  /** A duration. Home Assistant rounds it to minutes, so a short one is given in seconds. */
  _duration(key) {
    const seconds = this._seconds(key);
    return seconds < 59.5 ? `${Math.round(seconds)}s` : this._text(key);
  }

  _time(key, options) {
    const state = this._state(key);
    if (!state) return undefined;
    const { locale, config } = this._hass;
    const hour12 = { 12: true, 24: false }[locale.time_format];
    return new Date(state.state).toLocaleString(locale.language, {
      ...options, hour12, timeZone: locale.time_zone === "server" ? config.time_zone : undefined,
    });
  }

  _open(key) {
    return () => this.dispatchEvent(new CustomEvent("hass-more-info", {
      detail: { entityId: this._ids[key] }, bubbles: true, composed: true,
    }));
  }

  /** Values side by side. What is not known is left out. */
  _grid(items) {
    const shown = items.filter(([key]) => this._state(key));
    if (!shown.length) return null;
    return el("div", { class: "grid" }, shown.map(([key, label]) =>
      el("button", { onclick: this._open(key) },
        el("span", { class: "label" }, label), el("span", { class: "value" }, this._text(key)))));
  }

  _section(title, ...content) {
    const filled = content.flat().filter(Boolean);
    return filled.length ? [el("h3", {}, title), ...filled] : [];
  }

  _charging() {
    const state = this._state("charging")?.state;
    if (state === "off") return "Not charging";
    const done = this._time("charging_done", { hour: "numeric", minute: "2-digit" });
    if (state !== "on") return done ? `Charging finishes ${done}` : null;
    const power = this._text("charging_power");
    return `Charging${power ? ` at ${power}` : ""}${done ? `, finishes ${done}` : ""}`;
  }

  _modes() {
    const times = MODES.map(([key, name, color]) => ({ key: `ride_time_${key}`, name, color }))
      .map((m) => ({ ...m, value: this._seconds(m.key) })).filter((m) => m.value > 0);
    if (!times.length) return [];
    return [
      this._shows("show_last_ride") ? null : el("h3", {}, "Time in each mode, last ride"),
      el("div", { class: "modes" }, times.map((m) => el("div", { style: `flex:${m.value};background:${m.color}` }))),
      el("div", { class: "legend" }, times.map((m) => el("button", { onclick: this._open(m.key) },
        el("span", { class: "dot", style: `background:${m.color}` }), `${m.name} ${this._duration(m.key)}`))),
    ];
  }

  _render(device) {
    if (!device) {
      return el("ha-card", {}, el("div", { class: "empty" }, this._config.device
        ? "The bike of this card is no longer in the Avinox integration."
        : "No bike has been added to the Avinox integration."));
    }
    const battery = this._number("battery");
    const limit = this._number("charge_limit");
    const day = { month: "short", day: "numeric" };
    const minute = { hour: "numeric", minute: "2-digit" };
    const read = this._time("last_reading", { ...day, ...minute });
    const accent = battery === undefined ? "var(--disabled-color)" : battery <= 20 ? "var(--error-color)" : "var(--success-color)";
    const start = this._time("ride_start", { weekday: "short", ...day, ...minute });
    return el("ha-card", { style: `--accent:${accent}` },
      el("div", { class: "head" },
        el("ha-icon", { icon: "mdi:bicycle-electric" }),
        el("div", { class: "name" }, this._config.name || device.name_by_user || device.name || "Bike"),
        el("button", { class: "battery", "aria-label": "Battery", onclick: this._open("battery") }, this._text("battery") ?? "—")),
      el("div", { class: "bar" },
        battery === undefined ? null : el("div", { class: "fill", style: `width:${battery}%` }),
        limit === undefined || limit >= 100 ? null
          : el("div", { class: "limit", style: `left:${limit}%`, title: `Charge limit ${this._text("charge_limit")}` })),
      el("div", { class: "status" },
        el("span", {}, this._charging() ?? ""), el("span", {}, read ? `Updated ${read}` : "")),
      this._shows("show_range") ? this._section("Range", this._grid(
        MODES.slice(0, 4).map(([key, name]) => [`range_${key}`, name]))) : [],
      this._shows("show_last_ride") ? this._section(`Last ride${start ? `: ${start}` : ""}`, this._grid([
        ["ride_distance", "Distance"], ["ride_moving_time", "Moving time"], ["ride_climb", "Climb"],
        ["ride_battery_used", "Battery used"], ["ride_avg_speed", "Average speed"], ["ride_top_speed", "Top speed"],
        ["ride_heart_rate", "Heart rate"], ["ride_pedaling_power", "Pedaling power"],
      ])) : [],
      this._shows("show_modes") ? this._modes() : [],
      this._shows("show_totals") ? this._section("All rides", this._grid([
        ["total_rides", "Rides"], ["total_distance", "Distance"], ["total_climb", "Climb"],
        ["total_moving_time", "Moving time"],
      ])) : []);
  }
}

if (!customElements.get("avinox-card")) {
  customElements.define("avinox-card", AvinoxCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "avinox-card",
    name: "Avinox e-bike",
    description: "Battery, charging, range, the last ride and totals of a bike.",
    preview: true,
    documentationURL: "https://github.com/Pr0zak/ha-avinox#card",
  });
}
