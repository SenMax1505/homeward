'use strict';

/*
 * Heliotherm Wärmepumpe über das Remote Control Gateway X (RCG X), Modbus TCP, nur lesen.
 * Register laut Heliotherm "Dokumentation Fachmannebene Remote Control Gateway X" (Stand 31.10.2019),
 * Funktionscode 04. Die Adressen gelten wie im Handbuch; zeigen sich Unsinnswerte, den Versatz (offset) um 1 ändern.
 */

const { readRegisters, toInt16, toUint32 } = require('./modbus');

const FIRST = 10;
const LAST = 41;

function decode(block, energy) {
  const r = a => block[a - FIRST];
  const t = a => Math.round(toInt16(r(a))) / 10;
  const out = {
    measure_temperature: t(10),                    // Außen
    'measure_temperature.hotwater': t(11),         // Brauchwasser
    'measure_temperature.flow': t(12),             // Vorlauf
    'measure_temperature.return': t(13),           // Rücklauf
    'measure_temperature.buffer': t(14),           // Pufferspeicher
    compressor_speed: toInt16(r(29)) / 10,         // Verdichterdrehzahl in % (Register in Promille)
    cop: toInt16(r(30)) / 10,
    running: r(25) !== 0,                          // Wärmepumpe läuft
    alarm_generic: r(26) !== 0,                    // Störung
    heatpump_request: r(41),                       // 0 keine, 10 Kühlen, 20 Heizen, 30 Warmwasser
  };
  if (energy) {
    out.heat_energy = toUint32(energy[0], energy[1]);       // thermisch, Heizbetrieb, kWh (Register 60-61)
    out.meter_power = toUint32(energy[2], energy[3]);       // elektrisch, Heizbetrieb, kWh (Register 62-63)
  }
  return out;
}

/** Fragt alle Werte ab. Die Energiewerte sind freiwillig: schlagen sie fehl, bleiben die übrigen Werte gültig. */
async function poll(conn, offset = 0) {
  const block = await readRegisters(conn, FIRST + offset, LAST - FIRST + 1, true);
  let energy = null;
  try {
    energy = await readRegisters(conn, 60 + offset, 4, true);
  } catch (err) {
    energy = null;
  }
  return decode(block, energy);
}

module.exports = { poll, decode, FIRST, LAST };
