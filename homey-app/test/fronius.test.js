'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const http = require('node:http');
const { poll, decode, normalizeHost } = require('../lib/fronius');

const BODY = { Body: { Data: { Inverters: { 1: { DT: 1, E_Day: 12345, E_Total: 9876543, P: 3000, SOC: 55.4 } }, Site: { E_Day: 12345, E_Total: 9876543, E_Year: 1, Meter_Location: 'grid', Mode: 'bidirectional', P_Akku: -500, P_Grid: -1200, P_Load: -1800, P_PV: 3500, rel_Autonomy: 100 }, Version: '12' } }, Head: { Status: { Code: 0 } } };

function start(handler) {
  const s = http.createServer(handler);
  return new Promise(r => s.listen(0, '127.0.0.1', () => r({ port: s.address().port, close: () => new Promise(x => { s.close(x); s.closeAllConnections && s.closeAllConnections(); }) })));
}

test('Fronius: Werte umrechnen', () => {
  const v = decode(BODY);
  assert.equal(v.measure_power, 3500);
  assert.equal(v['measure_power.grid'], -1200);
  assert.equal(v['measure_power.load'], 1800);
  assert.equal(v['measure_power.battery'], -500);
  assert.equal(v.soc, 55.4);
  assert.equal(v.meter_power, 9876.54);
  assert.equal(v.energy_day, 12.35);
});

test('Fronius: Wechselrichter schläft (null) und ohne Batterie', () => {
  const sleeping = { Body: { Data: { Inverters: {}, Site: { P_PV: null, P_Akku: null, P_Grid: 300, P_Load: -300 } } } };
  const v = decode(sleeping);
  assert.equal(v.measure_power, 0);
  assert.ok(!('measure_power.battery' in v));
  assert.ok(!('soc' in v));
  assert.throws(() => decode({}), /unerwartet/);
});

test('Fronius: Abfrage über HTTP, Fehler und Adresse', async () => {
  const srv = await start((req, res) => {
    if (req.url === '/solar_api/v1/GetPowerFlowRealtimeData.fcgi') { res.writeHead(200, { 'Content-Type': 'application/json' }); return res.end(JSON.stringify(BODY)); }
    res.writeHead(404); res.end();
  });
  try {
    const v = await poll({ host: '127.0.0.1:' + srv.port, timeoutMs: 2000 });
    assert.equal(v.measure_power, 3500);
  } finally { await srv.close(); }
  const bad = await start((req, res) => { res.writeHead(403); res.end(); });
  try {
    await assert.rejects(() => poll({ host: '127.0.0.1:' + bad.port, timeoutMs: 2000 }), /Solar API freigegeben/);
  } finally { await bad.close(); }
  await assert.rejects(() => poll({ host: '127.0.0.1:1', timeoutMs: 500 }), /nicht erreichbar/);
  assert.throws(() => normalizeHost('a b'), /ungültig/);
  assert.throws(() => normalizeHost('http://x/../'), /ungültig/);
});

test('Fronius-Gerät: füllt die Fähigkeiten', async () => {
  const srv = await start((req, res) => { res.writeHead(200, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(BODY)); });
  const Device = require('../drivers/fronius/device');
  const homey = { setTimeout: () => 0, clearTimeout: () => {} };
  const d = new Device({ homey, data: { id: 'x' }, capabilities: ['measure_power', 'measure_power.grid', 'soc'], store: { host: '127.0.0.1:' + srv.port }, settings: { poll_seconds: 30 } });
  try {
    await d.onInit();
    assert.equal(d.values.measure_power, 3500);
    assert.equal(d.values.soc, 55.4);
  } finally { await srv.close(); }
});
