'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { startModbus } = require('./mock-modbus');
const { readRegisters, writeRegister, ModbusError } = require('../lib/modbus');
const { poll } = require('../lib/heliotherm');

const REGS = () => ({ 10: 65451 /* -8,5 °C */, 11: 480, 12: 350, 13: 300, 14: 450, 25: 1, 26: 0, 29: 650, 30: 42, 41: 20, 60: 0, 61: 1500, 62: 0, 63: 400 });

test('Modbus: Register lesen und schreiben', async () => {
  const dev = await startModbus(REGS());
  try {
    const conn = { host: '127.0.0.1', port: dev.port, unit: 1, timeoutMs: 2000 };
    assert.deepEqual(await readRegisters(conn, 11, 3, true), [480, 350, 300]);
    assert.deepEqual(await readRegisters(conn, 11, 2, false), [480, 350]);
    await writeRegister(conn, 117, 1);
    assert.deepEqual(dev.writes, [[117, 1]]);
    await assert.rejects(() => readRegisters(conn, 0, 0), /ungültig/);
  } finally { await dev.close(); }
});

test('Modbus: Fehler, Zeitüberschreitung, falsche Antwort', async () => {
  const strict = await startModbus({ 10: 1 }, { strict: true });
  try {
    await assert.rejects(() => readRegisters({ host: '127.0.0.1', port: strict.port, timeoutMs: 1000 }, 500, 2), err => err instanceof ModbusError && err.code === 2);
  } finally { await strict.close(); }
  const silent = await startModbus({}, { silent: true });
  try {
    await assert.rejects(() => readRegisters({ host: '127.0.0.1', port: silent.port, timeoutMs: 200 }, 10, 1), /Zeitüberschreitung/);
  } finally { await silent.close(); }
  const bad = await startModbus({ 10: 1 }, { badTid: true });
  try {
    await assert.rejects(() => readRegisters({ host: '127.0.0.1', port: bad.port, timeoutMs: 1000 }, 10, 1), /passt nicht/);
  } finally { await bad.close(); }
  await assert.rejects(() => readRegisters({ host: '127.0.0.1', port: 1, timeoutMs: 500 }, 10, 1), /Verbindung/);
});

test('Heliotherm: Werte werden richtig umgerechnet', async () => {
  const dev = await startModbus(REGS());
  try {
    const v = await poll({ host: '127.0.0.1', port: dev.port, unit: 1, timeoutMs: 2000 }, 0);
    assert.equal(v.measure_temperature, -8.5);
    assert.equal(v['measure_temperature.hotwater'], 48);
    assert.equal(v['measure_temperature.flow'], 35);
    assert.equal(v['measure_temperature.return'], 30);
    assert.equal(v['measure_temperature.buffer'], 45);
    assert.equal(v.compressor_speed, 65);
    assert.equal(v.cop, 4.2);
    assert.equal(v.running, true);
    assert.equal(v.alarm_generic, false);
    assert.equal(v.heatpump_request, 20);
    assert.equal(v.heat_energy, 1500);
    assert.equal(v.meter_power, 400);
  } finally { await dev.close(); }
});

test('Heliotherm: Energiewerte freiwillig, Adress-Versatz', async () => {
  const regs = REGS(); delete regs[60]; delete regs[61]; delete regs[62]; delete regs[63];
  const dev = await startModbus(regs, { strict: false });
  try {
    const v = await poll({ host: '127.0.0.1', port: dev.port, unit: 1, timeoutMs: 2000 }, 0);
    assert.equal(v.cop, 4.2);
  } finally { await dev.close(); }
  const shifted = {}; for (const [k, val] of Object.entries(REGS())) shifted[Number(k) + 1] = val;
  const dev2 = await startModbus(shifted);
  try {
    const v = await poll({ host: '127.0.0.1', port: dev2.port, unit: 1, timeoutMs: 2000 }, 1);
    assert.equal(v['measure_temperature.hotwater'], 48);
  } finally { await dev2.close(); }
});

test('Heliotherm-Gerät: füllt die Fähigkeiten und meldet Ausfall', async () => {
  const dev = await startModbus(REGS());
  const Homey = require('homey');
  const HeliothermDevice = require('../drivers/heliotherm/device');
  const caps = ['measure_temperature', 'measure_temperature.hotwater', 'compressor_speed', 'running', 'alarm_generic', 'meter_power'];
  const homey = { setTimeout: () => 0, clearTimeout: () => {} };
  const d = new HeliothermDevice({ homey, data: { id: 'x' }, capabilities: caps, store: { host: '127.0.0.1', port: dev.port, unit: 1 }, settings: { poll_seconds: 30 } });
  await d.onInit();
  assert.equal(d.values.measure_temperature, -8.5);
  assert.equal(d.values.running, true);
  assert.equal(d.values.meter_power, 400);
  await dev.close();
  for (let i = 0; i < 3; i += 1) await d._poll();
  assert.equal(d.available, false);
  assert.ok(Homey);
});
