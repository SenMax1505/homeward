'use strict';

/*
 * Erkennt einzelne Alarme aus den Einträgen in Home Assistant: Art und Auslöser.
 * Nur lesen: hier wird nichts geschaltet, auch nicht an der Alarmanlage.
 */
const KINDS = { smoke: 'fire', gas: 'gas', carbon_monoxide: 'co', moisture: 'water', tamper: 'tamper', safety: 'safety' };
const NAMES = { fire: 'Feuer', gas: 'Gas', co: 'Kohlenmonoxid', water: 'Wasser', tamper: 'Sabotage', safety: 'Gefahr', burglary: 'Einbruch', panic: 'Notruf' };
const OPENINGS = new Set(['door', 'window', 'opening', 'garage_door']);
const GONE = new Set(['unavailable', 'unknown']);

const attr = (s) => (s && s.attributes) || {};
const nameOf = (s) => String(attr(s).friendly_name || s.entity_id);

function openings(states) {
  return (states || []).filter((s) => s.entity_id.startsWith('binary_sensor.') && OPENINGS.has(attr(s).device_class) && s.state === 'on').map(nameOf);
}

/** Alle gerade aktiven Alarme: [{ key, kind, type, name }] */
function activeAlarms(states) {
  const out = [];
  for (const s of states || []) {
    const id = String(s.entity_id || '');
    if (id.startsWith('binary_sensor.')) {
      const kind = KINDS[attr(s).device_class];
      if (kind && s.state === 'on') out.push({ key: id, kind, type: NAMES[kind], name: nameOf(s) });
    } else if (id.startsWith('alarm_control_panel.') && s.state === 'triggered') {
      const open = openings(states);
      out.push({ key: id, kind: 'burglary', type: NAMES.burglary, name: open.length ? open.join(', ') : nameOf(s) });
    }
  }
  return out;
}

/** Meldet Beginn und Ende je Alarm. Nicht erreichbare Melder ändern nichts. */
class AlarmTracker {
  constructor() {
    this.active = null; // Map key -> Alarm; null = noch kein Ausgangsstand
  }

  update(states) {
    const now = new Map(activeAlarms(states).map((a) => [a.key, a]));
    if (this.active === null) {
      this.active = now;
      return { started: [], ended: [] };
    }
    const gone = new Set((states || []).filter((s) => GONE.has(s.state)).map((s) => s.entity_id));
    const started = [...now.values()].filter((a) => !this.active.has(a.key));
    const ended = [];
    for (const [key, alarm] of this.active) {
      if (now.has(key)) continue;
      if (gone.has(key)) now.set(key, alarm);
      else ended.push(alarm);
    }
    this.active = now;
    return { started, ended };
  }
}

module.exports = { AlarmTracker, activeAlarms, openings, NAMES };
