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
  water_heater: 'climate', // Warmwasser: wie ein Thermostat
  timer: 'switch',
  schedule: 'sensor', // Zeitplan aus Home Assistant: nur Anzeige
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
  media_player: 'media',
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

const MEDIA = { PAUSE: 1, VOLUME_SET: 4, VOLUME_MUTE: 8, PREVIOUS: 16, NEXT: 32, TURN_ON: 128, TURN_OFF: 256, PLAY: 16384 };

const HVAC_DE = { off: 'Aus', heat: 'Heizen', cool: 'Kühlen', auto: 'Automatik', heat_cool: 'Heizen und Kühlen', dry: 'Trocknen', fan_only: 'Nur Lüften' };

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
      const color = modes.some(m => ['hs', 'rgb', 'rgbw', 'rgbww', 'xy'].includes(m));
      const temp = modes.includes('color_temp');
      if (color) base.capabilities.push('light_hue', 'light_saturation');
      if (temp) base.capabilities.push('light_temperature');
      if (color && temp) base.capabilities.push('light_mode');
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
      const hvac = Array.isArray(a.hvac_modes) ? a.hvac_modes.map(String) : [];
      if (hvac.length > 1) {
        base.capabilities.push('ha_mode');
        base.capabilitiesOptions.ha_mode = { values: hvac.map((m) => ({ id: m, title: { en: m, de: HVAC_DE[m] || m } })) };
      }
      return base;
    }
    case 'water_heater': {
      base.capabilities = ['target_temperature', 'measure_temperature'];
      base.capabilitiesOptions.target_temperature = {
        min: num(a.min_temp) !== null ? num(a.min_temp) : 30,
        max: num(a.max_temp) !== null ? num(a.max_temp) : 70,
        step: num(a.target_temp_step) || 1,
      };
      const ops = Array.isArray(a.operation_list) ? a.operation_list.map(String) : [];
      if (ops.length > 1) {
        base.capabilities.push('ha_mode');
        base.capabilitiesOptions.ha_mode = { values: ops.map((m) => ({ id: m, title: { en: m, de: HVAC_DE[m] || m } })) };
      }
      return base;
    }
    case 'timer':
      base.capabilities = ['onoff'];
      return base;
    case 'schedule':
      base.capabilities = ['alarm_generic'];
      return base;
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
    case 'media_player': {
      const f = num(a.supported_features) || 0;
      if (f & (MEDIA.PLAY | MEDIA.PAUSE)) base.capabilities.push('speaker_playing');
      if (f & MEDIA.PREVIOUS) base.capabilities.push('speaker_prev');
      if (f & MEDIA.NEXT) base.capabilities.push('speaker_next');
      if (f & MEDIA.VOLUME_SET) base.capabilities.push('volume_set');
      if (f & MEDIA.VOLUME_MUTE) base.capabilities.push('volume_mute');
      if (!base.capabilities.length && !(f & (MEDIA.TURN_ON | MEDIA.TURN_OFF))) return null; // nichts zu bedienen
      base.capabilities.push('speaker_track', 'speaker_artist');
      if (f & (MEDIA.TURN_ON | MEDIA.TURN_OFF)) base.capabilities.push('onoff');
      return base;
    }
    case 'camera':
      base.capabilities = []; // nur Bild
      return base;
    default:
      return null;
  }
}

/* Homey: light_temperature 0 = kalt, 1 = warm. Home Assistant: Kelvin (klein = warm). */
function kelvinRange(a) {
  const lo = num(a && a.min_color_temp_kelvin) || 2000;
  const hi = num(a && a.max_color_temp_kelvin) || 6500;
  return hi > lo ? [lo, hi] : [2000, 6500];
}

function kelvinToHomey(k, a) {
  const [lo, hi] = kelvinRange(a);
  return round2(clamp01((hi - k) / (hi - lo)));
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
      if (s === 'on') {
        if (Array.isArray(a.hs_color)) {
          out.light_hue = round2(clamp01(Number(a.hs_color[0]) / 360));
          out.light_saturation = round2(clamp01(Number(a.hs_color[1]) / 100));
        }
        const k = num(a.color_temp_kelvin);
        if (k !== null) out.light_temperature = kelvinToHomey(k, a);
        if (a.color_mode) out.light_mode = a.color_mode === 'color_temp' ? 'temperature' : 'color';
      }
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
      if (s && Array.isArray(a.hvac_modes) && a.hvac_modes.length > 1) out.ha_mode = String(s);
      break;
    }
    case 'water_heater': {
      const unit = a.temperature_unit;
      const target = num(a.temperature);
      const current = num(a.current_temperature);
      if (target !== null) out.target_temperature = toCelsius(target, unit);
      if (current !== null) out.measure_temperature = toCelsius(current, unit);
      if (Array.isArray(a.operation_list) && a.operation_list.length > 1) out.ha_mode = String(a.operation_mode || s);
      break;
    }
    case 'timer':
      out.onoff = s === 'active';
      break;
    case 'schedule':
      out.alarm_generic = s === 'on';
      break;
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
    case 'media_player': {
      out.onoff = !['off', 'standby'].includes(s);
      out.speaker_playing = s === 'playing';
      const v = num(a.volume_level);
      if (v !== null) out.volume_set = round2(clamp01(v));
      if (a.is_volume_muted !== undefined) out.volume_mute = !!a.is_volume_muted;
      out.speaker_track = String(a.media_title || '');
      out.speaker_artist = String(a.media_artist || '');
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
function commandFor(entityId, capability, value, current = {}) {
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
      if (capability === 'light_hue' || capability === 'light_saturation') {
        const hue = capability === 'light_hue' ? Number(value) : Number(current.light_hue || 0);
        const sat = capability === 'light_saturation' ? Number(value) : Number(current.light_saturation === undefined || current.light_saturation === null ? 1 : current.light_saturation);
        return { domain, action: 'turn_on', data: { ...target, hs_color: [Math.round(clamp01(hue) * 360), Math.round(clamp01(sat) * 100)] } };
      }
      if (capability === 'light_temperature') {
        const [lo, hi] = kelvinRange(current.attributes);
        return { domain, action: 'turn_on', data: { ...target, color_temp_kelvin: Math.round(hi - clamp01(Number(value)) * (hi - lo)) } };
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
      if (capability === 'ha_mode') return { domain, action: 'set_hvac_mode', data: { ...target, hvac_mode: String(value) } };
      if (capability === 'target_temperature') return { domain, action: 'set_temperature', data: { ...target, temperature: Number(value) } };
      return null;
    case 'water_heater':
      if (capability === 'ha_mode') return { domain, action: 'set_operation_mode', data: { ...target, operation_mode: String(value) } };
      if (capability === 'target_temperature') return { domain, action: 'set_temperature', data: { ...target, temperature: Number(value) } };
      return null;
    case 'timer':
      if (capability === 'onoff') return { domain, action: value ? 'start' : 'cancel', data: target };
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
    case 'media_player': {
      const act = (action, extra) => ({ domain, action, data: { ...target, ...extra } });
      if (capability === 'onoff') return act(value ? 'turn_on' : 'turn_off');
      if (capability === 'speaker_playing') return act(value ? 'media_play' : 'media_pause');
      if (capability === 'speaker_next') return act('media_next_track');
      if (capability === 'speaker_prev') return act('media_previous_track');
      if (capability === 'volume_set') return act('volume_set', { volume_level: clamp01(Number(value)) });
      if (capability === 'volume_mute') return act('volume_mute', { is_volume_muted: !!value });
      return null;
    }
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
