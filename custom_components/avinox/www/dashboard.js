// The bike dashboard. Home Assistant offers it in the "Add dashboard" dialog and runs
// generate() each time the dashboard opens, so it always fits the sensors that exist.

const NAME = "Avinox e-bike";
const WIDE = { grid_options: { columns: "full" } };

/** The bikes: device ID to its entities, by translation key. */
function bikes(hass) {
  const found = {};
  for (const e of Object.values(hass.entities)) {
    if (e.platform !== "avinox" || !e.device_id || !e.translation_key || e.hidden) continue;
    (found[e.device_id] ??= {})[e.translation_key] = e.entity_id;
  }
  return found;
}

function view(name, path, device, ids) {
  /** Only shown when it has a value: not every ride or bike has all of them. */
  const tile = (key, label) => ids[key] ? [{
    type: "tile", entity: ids[key], name: label,
    visibility: ["unknown", "unavailable"].map((state) => ({ condition: "state", entity: ids[key], state_not: state })),
  }] : [];
  const bars = (key, title) => ids[key] ? [{
    type: "statistics-graph", title, entities: [{ entity: ids[key], name: title }], stat_types: ["change"],
    chart_type: "bar", period: "week", days_to_show: 84, hide_legend: true, ...WIDE,
  }] : [];
  const section = (title, icon, cards) =>
    cards.length ? [{ type: "grid", cards: [{ type: "heading", heading: title, icon }, ...cards] }] : [];

  return {
    title: name,
    path,
    icon: "mdi:bicycle-electric",
    type: "sections",
    max_columns: 3,
    sections: [
      { type: "grid", cards: [{ type: "custom:avinox-card", device, ...WIDE }] },
      ...section("Bike", "mdi:bicycle-electric", [
        ...tile("odometer", "Odometer"),
        ...tile("charge_limit", "Charge limit"),
        ...tile("battery_health", "Battery health"),
        ...tile("charge_cycles", "Charge cycles"),
        ...(ids.battery ? [{
          type: "history-graph", title: "Battery, last 2 weeks", hours_to_show: 336,
          entities: [{ entity: ids.battery, name: "Battery" }], ...WIDE,
        }] : []),
      ]),
      ...section("More about the last ride", "mdi:map-marker-path", [
        ...tile("ride_battery_per_distance", "Battery use"),
        ...tile("ride_cadence", "Cadence"),
        ...tile("ride_max_heart_rate", "Top heart rate"),
        ...tile("ride_pedaling_energy", "Pedaling energy"),
        ...tile("ride_motor_power", "Motor power"),
        ...tile("ride_max_motor_power", "Top motor power"),
        ...tile("ride_max_pedaling_power", "Top pedal power"),
      ]),
      ...section("Per week", "mdi:chart-bar", [
        ...bars("total_distance", "Distance"),
        ...bars("total_climb", "Climb"),
        ...bars("total_moving_time", "Moving time"),
      ]),
    ],
  };
}

class AvinoxDashboardStrategy extends HTMLElement {
  static noEditor = true;

  static async generate(_config, hass) {
    const views = Object.entries(bikes(hass)).map(([id, ids], n) => {
      const device = hass.devices[id];
      return view(device?.name_by_user || device?.name || "Bike", `bike-${n + 1}`, id, ids);
    });
    return { title: NAME, views: views.length ? views : [{ title: NAME, cards: [{ type: "custom:avinox-card" }] }] };
  }
}

if (!customElements.get("ll-strategy-dashboard-avinox")) {
  customElements.define("ll-strategy-dashboard-avinox", AvinoxDashboardStrategy);
  window.customStrategies = window.customStrategies || [];
  window.customStrategies.push({
    type: "avinox",
    strategyType: "dashboard",
    name: NAME,
    description: "Battery, range, the last ride and weekly charts of each bike.",
    documentationURL: "https://github.com/Pr0zak/ha-avinox#dashboard",
  });
}
