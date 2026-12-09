'use strict';

/* Prüft Treiber und Gerät zusammen mit dem Test-Server (Homey-Teil nur als Ersatz-Modul). */

const test = require('node:test');
const assert = require('node:assert/strict');
const { startMock } = require('./mock-ha');
const { HaClient } = require('../lib/ha-client');
const { HaLink } = require('../lib/link');
const { EntityDevice } = require('../lib/entity-device');
const { EntityDriver } = require('../lib/entity-driver');
const { listDevices } = require('../lib/mapping');

function makeHomey(ha, intervalMs = 25) {
  const homey = {
    setTimeout: (fn) => setTimeout(fn, 30), // Impuls für den Test verkürzt
    clearTimeout: id => clearTimeout(id),
  };
  homey.app = {
    getClient: () => new HaClient({ url: ha.url, token: ha.token }),
    link: null,
  };
  homey.app.link = new HaLink({ getClient: () => homey.app.getClient(), intervalMs });
  return homey;
}

async function makeDevice(homey, ha, entityId, driverId) {
  const states = await homey.app.getClient().getStates();
  const entry = listDevices(states, driverId).find(d => d.data.id === entityId);
  assert.ok(entry, 'Eintrag in der Geräteliste: ' + entityId);
  const dev = new EntityDevice({ homey, data: entry.data, capabilities: entry.capabilities });
  await dev.onInit();
  await homey.app.link.refresh();
  return dev;
}

const wait = ms => new Promise(r => setTimeout(r, ms));

test('Hinzufügen: Liste je Treiber aus Home Assistant', async () => {
  const ha = await startMock();
  try {
    const homey = makeHomey(ha);
    const driver = new EntityDriver(homey, { id: 'sensor' });
    driver.driverId = () => 'sensor';
    let handler;
    await driver.onPair({ setHandler: (name, fn) => { if (name === 'list_devices') handler = fn; } });
    const list = await handler();
    const ids = list.map(d => d.data.id);
    assert.ok(ids.includes('sensor.temp_bad'));
    assert.ok(ids.includes('binary_sensor.fenster_bad'));
    assert.ok(ids.includes('event.haustuer_doorbell'), 'UniFi-Klingel steht zur Auswahl');
    assert.ok(!ids.includes('sensor.ohne_klasse'));
    assert.ok(!ids.includes('camera.haustuer'));
    homey.app.link.stop();
  } finally { await ha.close(); }
});

test('Hinzufügen ohne Einrichtung gibt eine verständliche Meldung', async () => {
  const homey = { app: { getClient: () => null } };
  const driver = new EntityDriver(homey, { id: 'light' });
  driver.driverId = () => 'light';
  let handler;
  await driver.onPair({ setHandler: (n, fn) => { handler = fn; } });
  await assert.rejects(() => handler(), /App-Einstellungen/);
});

test('Licht dimmen: Befehl kommt an, Wert kommt zurück', async () => {
  const ha = await startMock();
  try {
    const homey = makeHomey(ha);
    const dev = await makeDevice(homey, ha, 'light.wohnzimmer', 'light');
    assert.equal(dev.values.onoff, false);
    await dev.trigger('dim', 0.4);
    await wait(80);
    assert.deepEqual(ha.calls.at(-1), { domain: 'light', action: 'turn_on', data: { entity_id: 'light.wohnzimmer', brightness_pct: 40 } });
    assert.equal(dev.values.onoff, true);
    assert.equal(dev.values.dim, 0.4);
    await dev.onDeleted();
    homey.app.link.stop();
  } finally { await ha.close(); }
});

test('Rollladen: Position und Lamellen (KNX-Fall)', async () => {
  const ha = await startMock();
  try {
    const homey = makeHomey(ha);
    const dev = await makeDevice(homey, ha, 'cover.rollo_kueche', 'cover');
    assert.equal(dev.values.windowcoverings_set, 1);
    assert.equal(dev.values.windowcoverings_tilt_set, 0.5);
    await dev.trigger('windowcoverings_set', 0.25);
    await dev.trigger('windowcoverings_tilt_set', 0.8);
    await wait(80);
    assert.equal(dev.values.windowcoverings_set, 0.25);
    assert.equal(dev.values.windowcoverings_tilt_set, 0.8);
    await dev.onDeleted();
    homey.app.link.stop();
  } finally { await ha.close(); }
});

test('UniFi: Tür öffnen per Taste und Klingel als Impuls', async () => {
  const ha = await startMock();
  try {
    const homey = makeHomey(ha);
    const btn = await makeDevice(homey, ha, 'button.haustuer_unlock', 'button');
    await btn.trigger('button', true);
    assert.deepEqual(ha.calls.at(-1), { domain: 'button', action: 'press', data: { entity_id: 'button.haustuer_unlock' } });

    const bell = await makeDevice(homey, ha, 'event.haustuer_doorbell', 'sensor');
    assert.equal(bell.values.alarm_generic, false, 'erster Wert ist nur der Ausgangspunkt, kein Klingeln');
    await wait(60);
    assert.equal(bell.values.alarm_generic, false);

    ha.find('event.haustuer_doorbell').state = '2026-12-06T10:05:00.000+00:00'; // jemand klingelt
    await homey.app.link.refresh();
    assert.equal(bell.values.alarm_generic, true, 'Klingel löst aus');
    await wait(100);
    assert.equal(bell.values.alarm_generic, false, 'Impuls endet wieder');

    await homey.app.link.refresh(); // gleicher Zeitstempel: nicht noch einmal
    assert.equal(bell.values.alarm_generic, false);
    await btn.onDeleted(); await bell.onDeleted();
    homey.app.link.stop();
  } finally { await ha.close(); }
});

test('Alarmanlage ist nur Anzeige und Sensoren lassen sich nicht schalten', async () => {
  const ha = await startMock();
  try {
    const homey = makeHomey(ha);
    const alarm = await makeDevice(homey, ha, 'alarm_control_panel.haus', 'alarm');
    assert.equal(alarm.values.homealarm_state, 'armed');
    await assert.rejects(() => alarm.trigger('homealarm_state', 'disarmed'), /Nur Anzeige/);
    assert.equal(ha.calls.length, 0);
    await alarm.onDeleted();
    homey.app.link.stop();
  } finally { await ha.close(); }
});

test('Heizung, Solar, Saugroboter', async () => {
  const ha = await startMock();
  try {
    const homey = makeHomey(ha);
    const heat = await makeDevice(homey, ha, 'climate.bad', 'climate');
    assert.equal(heat.values.target_temperature, 22);
    await heat.trigger('target_temperature', 23);
    await wait(80);
    assert.equal(heat.values.target_temperature, 23);

    const solar = await makeDevice(homey, ha, 'sensor.solar', 'sensor');
    assert.equal(solar.values.measure_power, 2500);

    const vac = await makeDevice(homey, ha, 'vacuum.roborock', 'vacuum');
    assert.equal(vac.values.vacuumcleaner_state, 'docked');
    await vac.trigger('vacuumcleaner_state', 'cleaning');
    await wait(80);
    assert.equal(vac.values.vacuumcleaner_state, 'cleaning');
    for (const d of [heat, solar, vac]) await d.onDeleted();
    homey.app.link.stop();
  } finally { await ha.close(); }
});

test('Home Assistant nicht erreichbar: Gerät wird "nicht verfügbar"', async () => {
  const ha = await startMock();
  const homey = makeHomey(ha);
  const dev = await makeDevice(homey, ha, 'switch.pumpe', 'switch');
  assert.equal(dev.available, true);
  await ha.close();
  for (let i = 0; i < 3; i += 1) await homey.app.link.refresh();
  assert.equal(dev.available, false);
  assert.match(dev.unavailableMessage, /nicht erreichbar/);
  await dev.onDeleted();
  homey.app.link.stop();
});
