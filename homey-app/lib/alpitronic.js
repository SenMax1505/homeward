'use strict';

/*
 * Alpitronic Hypercharger über Modbus TCP, nur lesen.
 * Die Registerbelegung stammt NICHT vom Hersteller, sondern aus dem offenen Programm OpenEMS
 * (Treiber "evse.chargepoint.alpitronic"). Vor dem Einsatz mit dem Alpitronic-Handbuch prüfen.
 * Anschluss 1 beginnt bei Adresse 100, Anschluss 2 bei 200, 3 bei 300, 4 bei 400 (Funktion 04).
 * Am Lader muss Modbus aktiviert sein (laut gridX: Service-Anschluss XF1 verwenden).
 */

const { readRegisters, toUint32 } = require('./modbus');

const STATES = {
  0: 'available', 1: 'preparing', 2: 'preparing', 3: 'charging', 4: 'suspended', 5: 'suspended',
  6: 'finishing', 7: 'reserved', 8: 'unavailable', 9: 'unavailable', 10: 'faulted', 11: 'unavailable',
};

function decode(r) {
  const state = STATES[r[0]] || 'unavailable';
  return {
    charger_state: state,
    alarm_generic: state === 'faulted',
    measure_voltage: toUint32(r[1], r[2]) / 100,
    measure_current: r[3] / 100,
    measure_power: toUint32(r[4], r[5]),
    meter_power: r[7] / 100,                       // geladene Energie der laufenden Sitzung in kWh
    ev_soc: r[8] / 100,                          // Ladestand des Autos in Prozent
    ev_max_power: toUint32(r[10], r[11]),
    ev_min_power: toUint32(r[12], r[13]),
  };
}

async function poll(conn, connector = 1) {
  const base = 100 * connector;
  const regs = await readRegisters(conn, base, 14, true);
  return decode(regs);
}

module.exports = { poll, decode, STATES };
