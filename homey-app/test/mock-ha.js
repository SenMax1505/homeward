'use strict';

/* Einfacher Test-Server, der sich wie Home Assistant verhält (nur für die Tests). */

const http = require('node:http');

const TOKEN = 'test-token';

function makeStates() {
  const s = (entity_id, state, attributes = {}) => ({ entity_id, state, attributes: { friendly_name: entity_id, ...attributes } });
  return [
    s('light.wohnzimmer', 'off', { friendly_name: 'Wohnzimmer Decke', supported_color_modes: ['brightness'] }),
    s('light.flur', 'on', { friendly_name: 'Flur', supported_color_modes: ['onoff'] }),
    s('switch.pumpe', 'on', { friendly_name: 'Pumpe' }),
    s('cover.rollo_kueche', 'open', { friendly_name: 'Rollo Küche', supported_features: 1 | 2 | 4 | 8 | 128, current_position: 100, current_tilt_position: 50 }),
    s('lock.haustuer', 'locked', { friendly_name: 'Haustür' }),
    s('button.haustuer_unlock', 'unknown', { friendly_name: 'Haustür öffnen' }),
    s('event.haustuer_doorbell', '2026-12-06T10:00:00.000+00:00', { friendly_name: 'Haustür Klingel', event_types: ['ring'] }),
    s('sensor.temp_bad', '21.5', { friendly_name: 'Bad Temperatur', device_class: 'temperature', unit_of_measurement: '°C' }),
    s('sensor.temp_us', '70', { friendly_name: 'Temperatur US', device_class: 'temperature', unit_of_measurement: '°F' }),
    s('sensor.solar', '2.5', { friendly_name: 'Solar', device_class: 'power', unit_of_measurement: 'kW' }),
    s('sensor.energie', '1500', { friendly_name: 'Energie', device_class: 'energy', unit_of_measurement: 'Wh' }),
    s('sensor.ohne_klasse', '5', { friendly_name: 'Ohne Klasse' }),
    s('binary_sensor.fenster_bad', 'on', { friendly_name: 'Fenster Bad', device_class: 'window' }),
    s('binary_sensor.bewegung_flur', 'off', { friendly_name: 'Bewegung Flur', device_class: 'motion' }),
    s('climate.bad', 'heat', { friendly_name: 'Heizung Bad', temperature: 22, current_temperature: 20.5, min_temp: 5, max_temp: 25, target_temp_step: 0.5 }),
    s('alarm_control_panel.haus', 'armed_away', { friendly_name: 'Alarmanlage' }),
    s('vacuum.roborock', 'docked', { friendly_name: 'Roborock' }),
    s('camera.haustuer', 'idle', { friendly_name: 'Kamera Haustür' }),
    s('device_tracker.handy', 'home', { friendly_name: 'Handy' }),
    s('script.aufzug_ruf_3og', 'off', { friendly_name: 'Aufzug rufen 3. Stock' }),
    s('scene.kino', 'unknown', { friendly_name: 'Kino' }),
    s('input_boolean.urlaub', 'off', { friendly_name: 'Urlaub' }),
    s('fan.bad', 'off', { friendly_name: 'Lüfter Bad', supported_features: 1 }),
    s('valve.garten', 'closed', { friendly_name: 'Ventil Garten' }),
  ];
}

function startMock() {
  const states = makeStates();
  const calls = [];
  const find = id => states.find(x => x.entity_id === id);

  function applyAction(domain, action, data) {
    const st = find(data.entity_id);
    if (!st) return;
    if (domain === 'light' || domain === 'switch') {
      if (action === 'turn_on') {
        st.state = 'on';
        if (data.brightness_pct !== undefined) st.attributes.brightness = Math.round(data.brightness_pct * 2.55);
      } else {
        st.state = 'off';
        delete st.attributes.brightness;
      }
    } else if (domain === 'cover') {
      if (action === 'set_cover_position') st.attributes.current_position = data.position;
      if (action === 'set_cover_tilt_position') st.attributes.current_tilt_position = data.tilt_position;
      if (action === 'open_cover') { st.state = 'open'; st.attributes.current_position = 100; }
      if (action === 'close_cover') { st.state = 'closed'; st.attributes.current_position = 0; }
    } else if (domain === 'climate' && action === 'set_temperature') {
      st.attributes.temperature = data.temperature;
    } else if (domain === 'input_boolean') {
      st.state = action === 'turn_on' ? 'on' : 'off';
    } else if (domain === 'valve') {
      st.state = action === 'open_valve' ? 'open' : 'closed';
    } else if (domain === 'vacuum') {
      st.state = action === 'start' ? 'cleaning' : action === 'return_to_base' ? 'returning' : 'idle';
    }
  }

  const server = http.createServer((req, res) => {
    let body = '';
    req.on('data', c => { body += c; });
    req.on('end', () => {
      const send = (code, obj) => { res.writeHead(code, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(obj)); };
      if (req.headers.authorization !== 'Bearer ' + TOKEN) return send(401, { message: '401: Unauthorized' });
      if (req.method === 'GET' && req.url === '/api/') return send(200, { message: 'API running.' });
      if (req.method === 'GET' && req.url === '/api/config') return send(200, { version: '2026.12.0' });
      if (req.method === 'GET' && req.url === '/api/states') return send(200, states);
      if (req.method === 'GET' && req.url === '/api/camera_proxy/camera.haustuer') { res.writeHead(200, { 'Content-Type': 'image/jpeg' }); return res.end(Buffer.from([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3, 0xff, 0xd9])); }
      const m = req.url.match(/^\/api\/services\/([a-z_]+)\/([a-z_]+)$/);
      if (req.method === 'POST' && m) {
        const data = body ? JSON.parse(body) : {};
        calls.push({ domain: m[1], action: m[2], data });
        applyAction(m[1], m[2], data);
        return send(200, []);
      }
      return send(404, { message: 'nicht gefunden' });
    });
  });

  return new Promise(resolve => {
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address();
      resolve({ url: 'http://127.0.0.1:' + port, token: TOKEN, states, calls, find, close: () => new Promise(r => server.close(r)) });
    });
  });
}

module.exports = { startMock, TOKEN };
