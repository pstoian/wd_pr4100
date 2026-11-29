/* WD My Cloud PR4100 card. Served by the wd_pr4100 integration.
 *
 * type: custom:wd-pr4100-card
 * entity_prefix: nas1        # the NAS device name in lowercase, e.g. sensor.nas1_raid_state
 * name: Media Room NAS       # optional title
 */
class WdPr4100Card extends HTMLElement {
  setConfig(config) {
    if (!config || !config.entity_prefix) {
      throw new Error("entity_prefix is required (for example: nas1)");
    }
    this._config = config;
    this._sig = null;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
  }

  static getStubConfig() {
    return { entity_prefix: "nas1" };
  }

  getCardSize() {
    return 6;
  }

  set hass(hass) {
    this._hass = hass;
    const sig = this._keys().map((k) => {
      const s = this._st(k);
      return s ? `${s.state}|${s.attributes.unit_of_measurement || ""}` : "-";
    }).join("~");
    if (sig !== this._sig) {
      this._sig = sig;
      this._render();
    }
  }

  _keys() {
    const keys = [
      "binary_sensor.online", "binary_sensor.storage_problem", "sensor.raid_state",
      "sensor.volume_used_percent", "sensor.volume_used", "sensor.volume_size",
      "sensor.cpu_usage", "sensor.memory_used", "sensor.system_temperature", "sensor.fan",
    ];
    for (let n = 1; n <= 4; n++) {
      keys.push(`sensor.bay_${n}_temperature`, `sensor.bay_${n}_health`, `binary_sensor.bay_${n}_drive_missing`);
    }
    return keys;
  }

  _st(key) {
    const [domain, name] = key.split(".");
    return this._hass.states[`${domain}.${this._config.entity_prefix}_${name}`];
  }

  _val(key, fallback = "-") {
    const s = this._st(key);
    if (!s || s.state === "unavailable" || s.state === "unknown") return fallback;
    return s.state;
  }

  _num(key, digits = 0, unit = "") {
    const v = parseFloat(this._val(key, ""));
    return Number.isFinite(v) ? `${v.toFixed(digits)}${unit}` : "-";
  }

  _render() {
    const online = this._val("binary_sensor.online", "off") === "on";
    const problem = this._val("binary_sensor.storage_problem", "off") === "on";
    const raid = this._val("sensor.raid_state", "n/a");
    const pct = parseFloat(this._val("sensor.volume_used_percent", "0")) || 0;
    const used = this._st("sensor.volume_used");
    const size = this._st("sensor.volume_size");
    const unit = (s) => (s && s.attributes.unit_of_measurement) || "";
    const raidClass = raid === "healthy" ? "ok" : raid === "rebuilding" ? "warn" : raid === "degraded" ? "bad" : "dim";
    const reasons = this._st("binary_sensor.storage_problem")?.attributes?.reasons || "";

    let bays = "";
    for (let n = 1; n <= 4; n++) {
      const missing = this._val(`binary_sensor.bay_${n}_drive_missing`, "off") === "on";
      const health = this._val(`sensor.bay_${n}_health`, "n/a");
      const cls = missing || health === "failed" ? "bad" : health === "passed" ? "ok" : "dim";
      bays += `<div class="bay ${cls}"><b>Bay ${n}</b>
        <span>${missing ? "missing" : this._num(`sensor.bay_${n}_temperature`, 0, "°C")}</span>
        <span>${missing ? "" : health}</span></div>`;
    }

    this.shadowRoot.innerHTML = `
      <style>
        ha-card { padding: 16px; }
        .head { display:flex; justify-content:space-between; align-items:center; margin-bottom:12px; }
        .title { font-size: 1.2em; font-weight: 500; }
        .chip { padding: 2px 10px; border-radius: 12px; font-size: .85em; color: #fff; }
        .ok { background: var(--success-color, #4caf50); } .warn { background: var(--warning-color, #ff9800); }
        .bad { background: var(--error-color, #f44336); } .dim { background: var(--disabled-color, #9e9e9e); }
        .bar { height: 10px; border-radius: 5px; background: var(--divider-color, #ddd); overflow: hidden; margin: 6px 0; }
        .bar > div { height: 100%; background: var(--primary-color, #03a9f4); }
        .row { display:flex; justify-content:space-between; font-size:.9em; color: var(--secondary-text-color); }
        .bays { display:grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin: 14px 0; }
        .bay { border-radius: 8px; padding: 8px; color:#fff; display:flex; flex-direction:column; align-items:center; font-size:.85em; }
        .stats { display:flex; justify-content:space-around; font-size:.9em; }
        .problem { margin-top: 10px; color: var(--error-color, #f44336); font-size: .9em; }
      </style>
      <ha-card>
        <div class="head">
          <span class="title">${this._config.name || "NAS"}</span>
          <span class="chip ${online ? raidClass : "bad"}">${online ? "RAID " + raid : "offline"}</span>
        </div>
        <div class="row"><span>Volume</span>
          <span>${used && size ? `${parseFloat(used.state).toFixed(2)} of ${parseFloat(size.state).toFixed(2)} ${unit(size)}` : "-"} (${pct.toFixed(1)}%)</span></div>
        <div class="bar"><div style="width:${Math.min(pct, 100)}%"></div></div>
        <div class="bays">${bays}</div>
        <div class="stats">
          <span>CPU ${this._num("sensor.cpu_usage", 0, "%")}</span>
          <span>Memory ${this._num("sensor.memory_used", 0, "%")}</span>
          <span>NAS ${this._num("sensor.system_temperature", 0, "°C")}</span>
          <span>Fan ${this._val("sensor.fan")}</span>
        </div>
        ${problem && reasons ? `<div class="problem">${reasons}</div>` : ""}
      </ha-card>`;
  }
}

if (!customElements.get("wd-pr4100-card")) {
  customElements.define("wd-pr4100-card", WdPr4100Card);
}
window.customCards = window.customCards || [];
window.customCards.push({
  type: "wd-pr4100-card",
  name: "WD PR4100 NAS",
  description: "RAID state, volume usage, drive bays and temperatures for a WD My Cloud PR4100.",
});
