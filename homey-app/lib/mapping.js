'use strict';

/*
 * Übersetzt Home-Assistant-Einträge (Entitäten) in Homey-Geräte und zurück.
 * Reine Funktionen, ohne Homey und ohne Netzwerk, damit sie getestet werden können.
 */

// Treiber-Gruppen (je ein Homey-Treiber, damit die Geräteklasse fest ist)
const DRIVER_FOR_DOMAIN = {
  light: 'light',
  switch: 'switch',
  cover: 'cover',
  lock: 'lock',
  button: 'button',
  sensor: 'sensor',
  binary_sensor: 'sensor',
  climate: 'climate',
  alarm_control_panel: 'alarm',
  event: 'sensor', // zum Beispiel UniFi-Klingel und Zutrittsereignisse
  vacuum: 'vacuum',
  lawn_mower: 'vacuum', // Mähroboter: gleiche Bedienung wie der Saugroboter
  scene: 'button',
  script: 'button',
  input_button: 'button',
  input_boolean: 'switch',
  fan: 'switch',
  valve: 'switch',
  camera: 'camera',
  input_select: 'choice',
  select: 'choice',
  input_number: 'choice',
  number: 'choice',
};

const SENSORS = {
  temperature: { cap: 'measure_temperature' },
  humidity: { cap: 'measure_humidity' },
  battery: { cap: 'measure_battery' },
  illuminance: { cap: 'measure_luminance' },
  carbon_dioxide: { cap: 'measure_co2' },
  power: { cap: 'measure_power', factors: { W: 1, kW: 1000, MW: 1e6 } },
  energy: { cap: 'meter_power', factors: { kWh: 1, Wh: 0.001, MWh: 1000 } },
  pressure: { cap: 'measure_pressure', factors: { hPa: 1, mbar: 1, Pa: 0.01, kPa: 10, bar: 1000 } },
  atmospheric_pressure: { cap: 'measure_pressure', factors: { hPa: 1, mbar: 1, Pa: 0.01, kPa: 10, bar: 1000 } },
  voltage: { cap: 'measure_voltage', factors: { V: 1, mV: 0.001, kV: 1000 } },
  current: { cap: 'measure_current', factors: { A: 1, mA: 0.001 } },
};

const BINARY = {
  door: 'alarm_contact',
  window: 'alarm_contact',
  opening: 'alarm_contact',
  garage_door: 'alarm_contact',
  motion: 'alarm_motion',
  occupancy: 'alarm_motion',
  presence: 'alarm_motion',
  smoke: 'alarm_smoke',
  moisture: 'alarm_water',
  tamper: 'alarm_tamper',
  carbon_monoxide: 'alarm_co',
};

const COVER = { OPEN: 1, CLOSE: 2, SET_POSITION: 4, STOP: 8, SET_TILT_POSITION: 128 };

function domainOf(entityId) {
  return String(entityId || '').split('.')[0];
}

function attrs(state) {
  return (state && state.attributes) || {};
}

function num(value) {
  if (value === null || value === undefined || value === '') return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

function clamp01(n) {
  return Math.min(1, Math.max(0, n));
}

function round2(n) {
  return Math.round(n * 100) / 100;
}

function isUnavailable(state) {
  return !state || state.state === 'unavailable' || state.state === 'unknown';
}

/** Beschreibt, wie ein Eintrag in Homey aussieht. null = wird nicht unterstützt. */
function describe(state) {
  if (!state || !state.entity_id) return null;
  const id = state.entity_id;
  const domain = domainOf(id);
  const a = attrs(state);
  const name = String(a.friendly_name || id);
  const base = { entityId: id, name, driver: DRIVER_FOR_DOMAIN[domain], capabilities: [], capabilitiesOptions: {} };
  if (!base.driver) return null;

  switch (domain) {
    case 'light': {
      const modes = Array.isArray(a.supported_color_modes) ? a.supported_color_modes : [];
      const dimmable = modes.some(m => m !== 'onoff' && m !== 'unknown');
      base.capabilities = dimmable ? ['onoff', 'dim'] : ['onoff'];
      return base;
    }
    case 'switch':
      base.capabilities = ['onoff'];
      return base;
    case 'cover': {
      const f = num(a.supported_features) || 0;
      if (f & (COVER.OPEN | COVER.CLOSE)) base.capabilities.push('windowcoverings_state');
      if (f & COVER.SET_POSITION) base.capabilities.push('windowcoverings_set');
      if (f & COVER.SET_TILT_POSITION) base.capabilities.push('windowcoverings_tilt_set');
      return base.capabilities.length ? base : null;
    }
    case 'lock':
      base.capabilities = ['locked'];
      return base;
    case 'input_select':
    case 'select': {
      const opts = Array.isArray(a.options) ? a.options.map(String) : [];
      if (!opts.length) return null;
      base.capabilities = ['ha_option'];
      base.capabilitiesOptions = { ha_option: { values: opts.map((o) => ({ id: o, title: { en: o, de: o } })) } };
      return base;
    }
    case 'input_number':
    case 'number': {
      const min = num(a.min), max = num(a.max), step = num(a.step);
      base.capabilities = ['ha_number'];
      base.capabilitiesOptions = { ha_number: { min: min === null ? 0 : min, max: max === null ? 100 : max, step: step || 1,
        units: a.unit_of_measurement ? { en: String(a.unit_of_measurement) } : undefined } };
      return base;
    }
    case 'button':
      base.capabilities = ['button'];
      return base;
    case 'sensor': {
      const map = SENSORS[a.device_class];
      if (!map) return null;
      base.capabilities = [map.cap];
      return base;
    }
    case 'binary_sensor':
      base.capabilities = [BINARY[a.device_class] || 'alarm_generic'];
      return base;
    case 'climate': {
      base.capabilities = ['target_temperature', 'measure_temperature'];
      base.capabilitiesOptions.target_temperature = {
        min: num(a.min_temp) !== null ? num(a.min_temp) : 5,
        max: num(a.max_temp) !== null ? num(a.max_temp) : 30,
        step: num(a.target_temp_step) || 0.5,
      };
      return base;
    }
    case 'alarm_control_panel':
      base.capabilities = ['homealarm_state', 'alarm_generic'];
      return base;
    case 'event':
      // Ereignis (Klingel, Zugriff): in Homey ein kurzer Alarm-Impuls, den ein Flow auswerten kann
      base.capabilities = ['alarm_generic'];
      return base;
    case 'lawn_mower':
    case 'vacuum':
      base.capabilities = ['vacuumcleaner_state'];
      return base;
    case 'scene':
    case 'script':
    case 'input_button':
      base.capabilities = ['button'];
      return base;
    case 'input_boolean':
    case 'valve':
      base.capabilities = ['onoff'];
      return base;
    case 'fan': {
      const f = num(a.supported_features) || 0;
      base.capabilities = (f & 1) ? ['onoff', 'dim'] : ['onoff'];
      return base;
    }
    case 'camera':
      base.capabilities = []; // nur Bild
      return base;
    default:
      return null;
  }
}

function toCelsius(value, unit) {
  return unit === '°F' ? round2((value - 32) / 1.8) : value;
}

/**
 * Liest aus dem Home-Assistant-Zustand die Werte für Homey.
 * Rückgabe: { fähigkeit: wert }. Fehlt ein Wert, fehlt der Schlüssel.
 */
function readCapabilities(state) {
  const out = {};
  if (!state) return out;
  const domain = domainOf(state.entity_id);
  const a = attrs(state);
  const s = state.state;

  switch (domain) {
    case 'light': {
      out.onoff = s === 'on';
      const b = num(a.brightness);
      if (s === 'on' && b !== null) out.dim = round2(clamp01(b / 255));
      break;
    }
    case 'switch':
      out.onoff = s === 'on';
      break;
    case 'cover': {
      out.windowcoverings_state = s === 'opening' ? 'up' : s === 'closing' ? 'down' : 'idle';
      const p = num(a.current_position);
      if (p !== null) out.windowcoverings_set = round2(clamp01(p / 100));
      const t = num(a.current_tilt_position);
      if (t !== null) out.windowcoverings_tilt_set = round2(clamp01(t / 100));
      break;
    }
    case 'lock':
      out.locked = s === 'locked' || s === 'locking';
      break;
    case 'input_select':
    case 'select':
      out.ha_option = String(s);
      break;
    case 'input_number':
    case 'number': {
      const v = num(s);
      if (v !== null) out.ha_number = v;
      break;
    }
    case 'button':
      break;
    case 'sensor': {
      const map = SENSORS[a.device_class];
      if (!map) break;
      let v = num(s);
      if (v === null) break;
      if (a.device_class === 'temperature') v = toCelsius(v, a.unit_of_measurement);
      else if (map.factors && a.unit_of_measurement in map.factors) v = v * map.factors[a.unit_of_measurement];
      out[map.cap] = Math.round(v * 1000) / 1000;
      break;
    }
    case 'binary_sensor':
      out[BINARY[a.device_class] || 'alarm_generic'] = s === 'on';
      break;
    case 'climate': {
      const unit = a.temperature_unit;
      const target = num(a.temperature);
      const current = num(a.current_temperature);
      if (target !== null) out.target_temperature = toCelsius(target, unit);
      if (current !== null) out.measure_temperature = toCelsius(current, unit);
      break;
    }
    case 'alarm_control_panel': {
      out.alarm_generic = s === 'triggered';
      if (s === 'disarmed') out.homealarm_state = 'disarmed';
      else if (s === 'armed_away' || s === 'arming') out.homealarm_state = 'armed';
      else if (s === 'armed_home' || s === 'armed_night' || s === 'armed_vacation' || s === 'armed_custom_bypass') out.homealarm_state = 'partially_armed';
      break;
    }
    case 'lawn_mower': {
      if (s === 'mowing') out.vacuumcleaner_state = 'cleaning';
      else if (s === 'docked') out.vacuumcleaner_state = 'docked';
      else if (s === 'returning') out.vacuumcleaner_state = 'charging';
      else if (s === 'paused' || s === 'error') out.vacuumcleaner_state = 'stopped';
      break;
    }
    case 'vacuum': {
      if (s === 'cleaning') out.vacuumcleaner_state = 'cleaning';
      else if (s === 'docked') out.vacuumcleaner_state = 'docked';
      else if (s === 'returning') out.vacuumcleaner_state = 'charging';
      else if (s === 'idle' || s === 'paused' || s === 'error') out.vacuumcleaner_state = 'stopped';
      break;
    }
    case 'input_boolean':
      out.onoff = s === 'on';
      break;
    case 'valve':
      out.onoff = s === 'open' || s === 'opening';
      break;
    case 'fan': {
      out.onoff = s === 'on';
      const p = num(a.percentage);
      if (p !== null && s === 'on') out.dim = round2(clamp01(p / 100));
      break;
    }
    default:
      break; // Ereignisse (event), Tasten, Szenen, Skripte und Kameras haben keinen Wert
  }
  return out;
}

/**
 * Welche Home-Assistant-Aktion gehört zu einer Eingabe in Homey?
 * Rückgabe: { domain, action, data } oder null (nur Anzeige, kein Schalten).
 */
function commandFor(entityId, capability, value) {
  const domain = domainOf(entityId);
  const target = { entity_id: entityId };

  switch (domain) {
    case 'light':
      if (capability === 'onoff') return { domain, action: value ? 'turn_on' : 'turn_off', data: target };
      if (capability === 'dim') {
        const v = clamp01(Number(value));
        if (v <= 0) return { domain, action: 'turn_off', data: target };
        return { domain, action: 'turn_on', data: { ...target, brightness_pct: Math.max(1, Math.round(v * 100)) } };
      }
      return null;
    case 'switch':
      if (capability === 'onoff') return { domain, action: value ? 'turn_on' : 'turn_off', data: target };
      return null;
    case 'cover':
      if (capability === 'windowcoverings_state') {
        if (value === 'up') return { domain, action: 'open_cover', data: target };
        if (value === 'down') return { domain, action: 'close_cover', data: target };
        return { domain, action: 'stop_cover', data: target };
      }
      if (capability === 'windowcoverings_set') {
        return { domain, action: 'set_cover_position', data: { ...target, position: Math.round(clamp01(Number(value)) * 100) } };
      }
      if (capability === 'windowcoverings_tilt_set') {
        return { domain, action: 'set_cover_tilt_position', data: { ...target, tilt_position: Math.round(clamp01(Number(value)) * 100) } };
      }
      return null;
    case 'lock':
      if (capability === 'locked') return { domain, action: value ? 'lock' : 'unlock', data: target };
      return null;
    case 'button':
      if (capability === 'button') return { domain, action: 'press', data: target };
      return null;
    case 'climate':
      if (capability === 'target_temperature') return { domain, action: 'set_temperature', data: { ...target, temperature: Number(value) } };
      return null;
    case 'scene':
    case 'script':
    case 'input_button':
      if (capability !== 'button') return null;
      return { domain, action: domain === 'input_button' ? 'press' : 'turn_on', data: target };
    case 'input_boolean':
      if (capability === 'onoff') return { domain, action: value ? 'turn_on' : 'turn_off', data: target };
      return null;
    case 'input_select':
    case 'select':
      if (capability === 'ha_option') return { domain, action: 'select_option', data: { ...target, option: String(value) } };
      return null;
    case 'input_number':
    case 'number':
      if (capability === 'ha_number') return { domain, action: 'set_value', data: { ...target, value: Number(value) } };
      return null;
    case 'fan':
      if (capability === 'onoff') return { domain, action: value ? 'turn_on' : 'turn_off', data: target };
      if (capability === 'dim') {
        const v = clamp01(Number(value));
        if (v <= 0) return { domain, action: 'turn_off', data: target };
        return { domain, action: 'set_percentage', data: { ...target, percentage: Math.max(1, Math.round(v * 100)) } };
      }
      return null;
    case 'valve':
      if (capability === 'onoff') return { domain, action: value ? 'open_valve' : 'close_valve', data: target };
      return null;
    case 'lawn_mower':
      if (capability !== 'vacuumcleaner_state') return null;
      if (value === 'cleaning' || value === 'spot_cleaning') return { domain, action: 'start_mowing', data: target };
      if (value === 'docked' || value === 'charging') return { domain, action: 'dock', data: target };
      if (value === 'stopped') return { domain, action: 'pause', data: target };
      return null;
    case 'vacuum':
      if (capability !== 'vacuumcleaner_state') return null;
      if (value === 'cleaning' || value === 'spot_cleaning') return { domain, action: 'start', data: target };
      if (value === 'docked' || value === 'charging') return { domain, action: 'return_to_base', data: target };
      if (value === 'stopped') return { domain, action: 'stop', data: target };
      return null;
    default:
      return null; // Sensoren, Ereignisse und Alarmanlage: nur Anzeige
  }
}

/** Entitäten für die Geräteliste beim Hinzufügen. */
function listDevices(states, driverId) {
  const out = [];
  for (const state of states || []) {
    const d = describe(state);
    if (!d || d.driver !== driverId) continue;
    out.push({
      name: d.name,
      data: { id: d.entityId },
      capabilities: d.capabilities,
      capabilitiesOptions: d.capabilitiesOptions,
    });
  }
  out.sort((x, y) => x.name.localeCompare(y.name, 'de'));
  return out;
}

module.exports = {
  DRIVER_FOR_DOMAIN, describe, readCapabilities, commandFor, listDevices, isUnavailable, domainOf,
};
