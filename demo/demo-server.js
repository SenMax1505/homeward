#!/usr/bin/env node
'use strict';

/*
 * Homeward Demo: ein kleiner Nachbau von Home Assistant mit Spiel-Geräten.
 * Zum Testen der Homey-App, bevor es echte Geräte gibt. Keine Fremdpakete.
 *
 *   node demo/demo-server.js            (Port 8123, Token: demo-token)
 *   PORT=9000 TOKEN=abc node demo/demo-server.js
 *
 * In der Homey-App eintragen: Adresse http://<IP dieses PCs>:8123, Token demo-token.
 * Klingel auslösen: im Browser http://<IP>:8123/ öffnen und auf "Klingeln" drücken.
 */

const http = require('node:http');
const os = require('node:os');

const PORT = Number(process.env.PORT || 8123);
const TOKEN = process.env.TOKEN || 'demo-token';
const TALK_SECRET = process.env.TALK_SECRET || 'demo-sprechen-geheim';
const crypto = require('node:crypto');
const DOORS = [{ key: 'haustuer', name: 'Haustür', camera: 'camera.haustuer', unlock: 'button.haustuer_oeffnen' }];
const talk = { bytes: 0 };
const IMAGE = Buffer.from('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', 'base64');

const s = (entity_id, state, attributes = {}) => ({ entity_id, state, attributes: { friendly_name: entity_id, ...attributes } });
const states = [
  s('light.wohnzimmer', 'off', { friendly_name: 'Wohnzimmer Decke', supported_color_modes: ['brightness'] }),
  s('light.flur', 'on', { friendly_name: 'Flur', supported_color_modes: ['onoff'] }),
  s('switch.steckdose_balkon', 'off', { friendly_name: 'Steckdose Balkon' }),
  s('cover.rollo_kueche', 'open', { friendly_name: 'Rollo Küche', supported_features: 1 | 2 | 4 | 8 | 128, current_position: 100, current_tilt_position: 50 }),
  s('lock.haustuer', 'locked', { friendly_name: 'Haustür (Schloss)' }),
  s('button.haustuer_oeffnen', 'unknown', { friendly_name: 'Haustür öffnen' }),
  s('event.haustuer_klingel', new Date().toISOString(), { friendly_name: 'Haustür Klingel', event_types: ['ring'], event_type: 'ring' }),
  s('camera.haustuer', 'idle', { friendly_name: 'Kamera Haustür' }),
  s('sensor.temperatur_bad', '21.5', { friendly_name: 'Bad Temperatur', device_class: 'temperature', unit_of_measurement: '°C' }),
  s('sensor.solarleistung', '3.2', { friendly_name: 'Solarleistung', device_class: 'power', unit_of_measurement: 'kW' }),
  s('binary_sensor.fenster_bad', 'off', { friendly_name: 'Fenster Bad', device_class: 'window' }),
  s('binary_sensor.bewegung_flur', 'off', { friendly_name: 'Bewegung Flur', device_class: 'motion' }),
  s('climate.heizung_bad', 'heat', { friendly_name: 'Heizung Bad', temperature: 22, current_temperature: 21, min_temp: 5, max_temp: 25, target_temp_step: 0.5 }),
  s('alarm_control_panel.alarmanlage', 'disarmed', { friendly_name: 'Alarmanlage' }),
  s('vacuum.saugroboter', 'docked', { friendly_name: 'Saugroboter' }),
  s('script.aufzug_rufen_3og', 'off', { friendly_name: 'Aufzug rufen 3. Stock' }),
  s('scene.kino', 'unknown', { friendly_name: 'Szene Kino' }),
  s('input_boolean.urlaub', 'off', { friendly_name: 'Urlaubsmodus' }),
];
const find = id => states.find(x => x.entity_id === id);
const log = [];
const note = t => { log.unshift(new Date().toLocaleTimeString('de-DE') + '  ' + t); log.length = Math.min(log.length, 30); console.log(t); };

function apply(domain, action, data) {
  const st = find(data.entity_id);
  if (!st) return;
  if (domain === 'light' || domain === 'switch' || domain === 'input_boolean') {
    if (action === 'turn_on') { st.state = 'on'; if (data.brightness_pct !== undefined) st.attributes.brightness = Math.round(data.brightness_pct * 2.55); }
    else { st.state = 'off'; delete st.attributes.brightness; }
  } else if (domain === 'cover') {
    if (action === 'set_cover_position') st.attributes.current_position = data.position;
    if (action === 'set_cover_tilt_position') st.attributes.current_tilt_position = data.tilt_position;
    if (action === 'open_cover') { st.state = 'open'; st.attributes.current_position = 100; }
    if (action === 'close_cover') { st.state = 'closed'; st.attributes.current_position = 0; }
  } else if (domain === 'lock') {
    st.state = action === 'unlock' ? 'unlocked' : 'locked';
    if (action === 'unlock') setTimeout(() => { st.state = 'locked'; }, 5000);
  } else if (domain === 'button' || domain === 'script' || domain === 'scene') {
    st.state = new Date().toISOString();
    const lockEntity = find('lock.haustuer');
    if (domain === 'button' && data.entity_id === 'button.haustuer_oeffnen') { lockEntity.state = 'unlocked'; setTimeout(() => { lockEntity.state = 'locked'; }, 5000); }
  } else if (domain === 'climate') {
    st.attributes.temperature = data.temperature;
  } else if (domain === 'vacuum') {
    st.state = action === 'start' ? 'cleaning' : action === 'return_to_base' ? 'returning' : 'idle';
    if (action === 'return_to_base') setTimeout(() => { st.state = 'docked'; }, 8000);
  }
}

function ring() {
  const e = find('event.haustuer_klingel');
  e.state = new Date().toISOString();
  note('Klingel an der Haustür');
}

// kleine Bewegung in den Messwerten, damit man Änderungen sieht
const ticker = setInterval(() => {
  const t = find('sensor.temperatur_bad'); t.state = (21 + Math.round(Math.random() * 20) / 10).toFixed(1);
  const p = find('sensor.solarleistung'); p.state = (2.5 + Math.round(Math.random() * 30) / 10).toFixed(1);
}, 15000);
ticker.unref();

const PAGE = () => `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Homeward Demo</title><style>body{font-family:system-ui,sans-serif;max-width:720px;margin:24px auto;padding:0 16px;color:#1c2b33}
h1{color:#0f4c5c}a.b{display:inline-block;background:#0f4c5c;color:#fff;padding:12px 18px;border-radius:10px;text-decoration:none;margin:4px 6px 4px 0}
table{border-collapse:collapse;width:100%}td{padding:6px 8px;border-bottom:1px solid #dde4e8;font-size:14px}code{background:#eef3f5;padding:2px 5px;border-radius:4px}</style>
<h1>Homeward Demo</h1>
<p>Dies ist ein Nachbau von Home Assistant mit Spiel-Geräten. Adresse für die Homey-App: <code>http://${ips()[0] || 'IP-DES-PCS'}:${PORT}</code>, Token: <code>${TOKEN}</code>.</p>
<p><a class="b" href="/demo/ring">Klingeln</a><a class="b" href="/demo/window">Fenster Bad auf/zu</a><a class="b" href="/demo/alarm">Alarm scharf/unscharf</a></p>
<h3>Geräte</h3><table>${states.map(x => `<tr><td>${x.attributes.friendly_name}</td><td><code>${x.entity_id}</code></td><td>${x.state.length > 20 ? 'Zeit ' + x.state.slice(11, 19) : x.state}</td></tr>`).join('')}</table>
<h3>Protokoll</h3><pre>${log.join('\n') || 'noch nichts'}</pre><script>setTimeout(()=>location.href='/',5000)</script>`;

function ips() {
  const out = [];
  for (const list of Object.values(os.networkInterfaces())) for (const i of list || []) if (i.family === 'IPv4' && !i.internal) out.push(i.address);
  return out;
}

const server = http.createServer((req, res) => {
  let body = '';
  req.on('data', c => { body += c; });
  req.on('end', () => {
    const json = (code, obj) => { res.writeHead(code, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(obj)); };
    const back = () => { res.writeHead(302, { Location: '/' }); res.end(); };
    const url = req.url.split('?')[0];
    if (req.method === 'GET' && url === '/') { res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' }); return res.end(PAGE()); }
    if (req.method === 'GET' && url === '/demo/ring') { ring(); return back(); }
    if (req.method === 'GET' && url === '/demo/window') { const w = find('binary_sensor.fenster_bad'); w.state = w.state === 'on' ? 'off' : 'on'; note('Fenster Bad: ' + w.state); return back(); }
    if (req.method === 'GET' && url === '/demo/alarm') { const a = find('alarm_control_panel.alarmanlage'); a.state = a.state === 'disarmed' ? 'armed_away' : 'disarmed'; note('Alarmanlage: ' + a.state); return back(); }
    if (req.method === 'GET' && url === '/api/homeward_intercom/doors') {
      const q = new URL(req.url, 'http://x').searchParams;
      return (req.headers['x-homeward-secret'] || q.get('secret')) === TALK_SECRET ? json(200, DOORS) : json(401, { message: 'falsches Geheimwort' });
    }
    if (req.headers.authorization !== 'Bearer ' + TOKEN) return json(401, { message: '401: Unauthorized' });
    if (req.method === 'GET' && url === '/api/') return json(200, { message: 'API running.' });
    if (req.method === 'GET' && url === '/api/config') return json(200, { version: 'demo' });
    if (req.method === 'GET' && url === '/api/states') return json(200, states);
    if (req.method === 'GET' && url === '/api/camera_proxy/camera.haustuer') { res.writeHead(200, { 'Content-Type': 'image/jpeg' }); return res.end(IMAGE); }
    const m = url.match(/^\/api\/services\/([a-z_]+)\/([a-z_]+)$/);
    if (req.method === 'POST' && m) {
      let data = {}; try { data = body ? JSON.parse(body) : {}; } catch (e) { res.writeHead(400); res.end('{}'); return; }
      note(`${m[1]}.${m[2]} ${data.entity_id || ''}`);
      apply(m[1], m[2], data);
      return json(200, []);
    }
    return json(404, { message: 'nicht gefunden' });
  });
});

// Sprechen: Websocket wie bei "Homeward Sprechen" in Home Assistant. Die Demo-Tür zählt nur den Ton.
server.on('upgrade', (req, socket) => {
  const u = new URL(req.url, 'http://x');
  const m = u.pathname.match(/^\/api\/homeward_intercom\/talk\/([a-z0-9_]+)$/);
  if (!m || u.searchParams.get('secret') !== TALK_SECRET || !DOORS.some(d => d.key === m[1])) { socket.end('HTTP/1.1 401 Unauthorized\r\n\r\n'); return; }
  const accept = crypto.createHash('sha1').update(req.headers['sec-websocket-key'] + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest('base64');
  socket.write('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ' + accept + '\r\n\r\n');
  const send = (text) => { const p = Buffer.from(text); socket.write(Buffer.concat([Buffer.from([0x81, p.length]), p])); };
  send('bereit');
  let buf = Buffer.alloc(0), got = 0;
  note('Sprechen an der ' + m[1] + ' beginnt');
  socket.on('data', (chunk) => {
    buf = Buffer.concat([buf, chunk]);
    while (buf.length >= 2) {
      const op = buf[0] & 0x0f; let len = buf[1] & 0x7f, off = 2;
      if (len === 126) { if (buf.length < 4) return; len = buf.readUInt16BE(2); off = 4; }
      else if (len === 127) { if (buf.length < 10) return; len = Number(buf.readBigUInt64BE(2)); off = 10; }
      const masked = (buf[1] & 0x80) !== 0; const mk = masked ? buf.slice(off, off + 4) : null; if (masked) off += 4;
      if (buf.length < off + len) return;
      const payload = buf.slice(off, off + len); if (mk) for (let i = 0; i < payload.length; i++) payload[i] ^= mk[i % 4];
      buf = buf.slice(off + len);
      if (op === 0x2) { got += payload.length; talk.bytes += payload.length; }
      if (op === 0x8) { socket.end(Buffer.from([0x88, 0])); }
    }
  });
  socket.on('close', () => note('Tür hat ' + (got / 32000).toFixed(1) + ' Sekunden Ton gehört'));
  socket.on('error', () => {});
});

if (require.main === module) {
  server.listen(PORT, process.env.HOST || '0.0.0.0', () => {
    console.log('Homeward Demo läuft. Token: ' + TOKEN);
    for (const ip of ips()) console.log('  Adresse für Homey: http://' + ip + ':' + PORT);
    console.log('  Bedienseite im Browser: http://localhost:' + PORT + '/');
    console.log('  Sprech-Geheimwort für das Widget: ' + TALK_SECRET);
  });
}
module.exports = { server, states, talk, TALK_SECRET };

