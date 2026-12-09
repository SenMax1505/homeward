'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { startModbus } = require('./mock-modbus');
const { poll } = require('../lib/alpitronic');

// Anschluss 1: Basis 100
const REGS = () => ({ 100: 3, 101: 0, 102: 40000 /* 400,00 V */, 103: 12550 /* 125,50 A */, 104: 0, 105: 50000 /* 50000 W */, 106: 900, 107: 2575 /* 25,75 kWh */, 108: 6200 /* 62 % */, 109: 1, 110: 2, 111: 18928, 112: 0, 113: 5000 });

test('Alpitronic: Werte werden richtig umgerechnet', async () => {
  const dev = await startModbus(REGS());
  try {
    const v = await poll({ host: '127.0.0.1', port: dev.port, unit: 1, timeoutMs: 2000 }, 1);
    assert.equal(v.charger_state, 'charging');
    assert.equal(v.alarm_generic, false);
    assert.equal(v.measure_voltage, 400);
    assert.equal(v.measure_current, 125.5);
    assert.equal(v.measure_power, 50000);
    assert.equal(v.meter_power, 25.75);
    assert.equal(v.ev_soc, 62);
    assert.equal(v.ev_max_power, 150000);
    assert.equal(v.ev_min_power, 5000);
  } finally { await dev.close(); }
});

test('Alpitronic: zweiter Anschluss und Fehlerzustand', async () => {
  const regs = {}; for (const [k, val] of Object.entries(REGS())) regs[Number(k) + 100] = val;
  regs[200] = 10;
  const dev = await startModbus(regs);
  try {
    const v = await poll({ host: '127.0.0.1', port: dev.port, unit: 1, timeoutMs: 2000 }, 2);
    assert.equal(v.charger_state, 'faulted');
    assert.equal(v.alarm_generic, true);
  } finally { await dev.close(); }
});

test('Alpitronic-Gerät: füllt die Fähigkeiten und meldet Ausfall', async () => {
  const dev = await startModbus(REGS());
  const Device = require('../drivers/alpitronic/device');
  const caps = ['charger_state', 'alarm_generic', 'measure_power', 'ev_soc'];
  const homey = { setTimeout: () => 0, clearTimeout: () => {} };
  const d = new Device({ homey, data: { id: 'x' }, capabilities: caps, store: { host: '127.0.0.1', port: dev.port, unit: 1, connector: 1 }, settings: { poll_seconds: 30 } });
  await d.onInit();
  assert.equal(d.values.measure_power, 50000);
  assert.equal(d.values.charger_state, 'charging');
  await dev.close();
  for (let i = 0; i < 3; i += 1) await d._poll();
  assert.equal(d.available, false);
});
