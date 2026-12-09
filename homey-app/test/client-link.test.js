'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { startMock } = require('./mock-ha');
const { HaClient, HaError } = require('../lib/ha-client');
const { HaLink } = require('../lib/link');

test('Client: Verbindung, Zustände, erlaubte Aktion', async () => {
  const ha = await startMock();
  try {
    const c = new HaClient({ url: ha.url, token: ha.token });
    const info = await c.ping();
    assert.equal(info.version, '2026.12.0');
    const states = await c.getStates();
    assert.ok(states.length > 10);
    await c.callAction('light', 'turn_on', { entity_id: 'light.wohnzimmer', brightness_pct: 50 });
    assert.equal(ha.find('light.wohnzimmer').state, 'on');
  } finally { await ha.close(); }
});

test('Client: falsches Token, verbotene Aktionen und Adressen', async () => {
  const ha = await startMock();
  try {
    const bad = new HaClient({ url: ha.url, token: 'falsch' });
    await assert.rejects(() => bad.getStates(), err => err instanceof HaError && err.status === 401);

    const c = new HaClient({ url: ha.url, token: ha.token });
    for (const [d, a] of [['alarm_control_panel', 'alarm_disarm'], ['homeassistant', 'restart'], ['script', 'reload'], ['lock', 'open'], ['shell_command', 'x']]) {
      await assert.rejects(() => c.callAction(d, a, {}), /nicht erlaubt/);
    }
    await assert.rejects(() => c.get('/api/config/core/restart'), /nicht erlaubt/);
    assert.equal(ha.calls.length, 0, 'verbotene Aktionen dürfen den Server nie erreichen');

    assert.throws(() => new HaClient({ url: 'ftp://x', token: 'a' }), /Adresse ungültig/);
    assert.throws(() => new HaClient({ url: 'http://a.b/pfad', token: 'a' }), /Adresse ungültig/);
    assert.throws(() => new HaClient({ url: ha.url, token: '' }), /Zugriffstoken fehlt/);
  } finally { await ha.close(); }
});

test('Client: nicht erreichbar und Zeitüberschreitung', async () => {
  const c = new HaClient({ url: 'http://127.0.0.1:1', token: 'a', timeoutMs: 500 });
  await assert.rejects(() => c.getStates(), err => err instanceof HaError);
  const slow = new HaClient({
    url: 'http://127.0.0.1:2', token: 'a', timeoutMs: 100,
    fetchImpl: (url, opts) => new Promise((_, reject) => opts.signal.addEventListener('abort', () => { const e = new Error('abort'); e.name = 'AbortError'; reject(e); })),
  });
  await assert.rejects(() => slow.getStates(), /Zeitüberschreitung/);
});

test('Link: eine Abfrage für alle Geräte, Fehler erst nach drei Fehlversuchen', async () => {
  const ha = await startMock();
  try {
    let polls = 0;
    const real = new HaClient({ url: ha.url, token: ha.token });
    let broken = false;
    const client = { getStates: async () => { polls += 1; if (broken) throw new HaError('weg'); return real.getStates(); } };
    const link = new HaLink({ getClient: () => client, intervalMs: 20 });
    const seen = { a: [], b: [] };
    const offA = link.register('light.flur', (s, e) => seen.a.push([s && s.state, e && e.message]));
    link.register('switch.pumpe', (s, e) => seen.b.push([s && s.state, e && e.message]));
    await link.refresh();
    assert.equal(polls, 1);
    assert.deepEqual(seen.a[0], ['on', null]);
    assert.deepEqual(seen.b[0], ['on', null]);

    broken = true;
    await link.refresh(); await link.refresh();
    assert.equal(seen.a.length, 1, 'bei zwei Fehlern noch keine Meldung');
    await link.refresh();
    assert.equal(seen.a.length, 2);
    assert.equal(seen.a[1][1], 'weg');

    broken = false;
    await link.refresh();
    assert.equal(seen.a[seen.a.length - 1][0], 'on');

    offA();
    const before = seen.a.length;
    await link.refresh();
    assert.equal(seen.a.length, before, 'abgemeldetes Gerät bekommt nichts mehr');
    link.stop();
  } finally { await ha.close(); }
});

test('Link: unbekannter Eintrag und fehlende Einrichtung', async () => {
  const ha = await startMock();
  try {
    const real = new HaClient({ url: ha.url, token: ha.token });
    const link = new HaLink({ getClient: () => real, intervalMs: 20 });
    const got = [];
    link.register('light.gibt_es_nicht', (s, e) => got.push(e && e.message));
    await link.refresh();
    assert.match(got[0], /nicht gefunden/);
    link.stop();

    const link2 = new HaLink({ getClient: () => null, intervalMs: 20 });
    const got2 = [];
    link2.register('light.a', (s, e) => got2.push(e && e.message));
    await link2.refresh();
    assert.match(got2[0], /noch nicht eingerichtet/);
    link2.stop();
  } finally { await ha.close(); }
});

test('Link: Abfrage läuft von selbst und stoppt ohne Geräte', async () => {
  const ha = await startMock();
  try {
    const real = new HaClient({ url: ha.url, token: ha.token });
    let polls = 0;
    const link = new HaLink({ getClient: () => ({ getStates: async () => { polls += 1; return real.getStates(); } }), intervalMs: 30 });
    const off = link.register('light.flur', () => {});
    await new Promise(r => setTimeout(r, 200));
    assert.ok(polls >= 3, 'mindestens drei Abfragen, war ' + polls);
    off();
    const stopped = polls;
    await new Promise(r => setTimeout(r, 120));
    assert.ok(polls - stopped <= 1, 'ohne Geräte keine Abfragen mehr');
    link.stop();
  } finally { await ha.close(); }
});
