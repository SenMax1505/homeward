'use strict';

/*
 * Kleiner, abhängigkeitsfreier Client für die REST-Schnittstelle von Home Assistant.
 *
 * Sicherheit:
 *  - Spricht nur mit der einen Adresse, die in den App-Einstellungen steht.
 *  - Lesen: nur GET /api/, /api/config, /api/states und das Bild einer Kamera (/api/camera_proxy/camera.xyz).
 *  - Schreiben: nur die unten gelisteten Aktionen (Whitelist). Alles andere wird
 *    VOR dem Senden abgelehnt (zum Beispiel keine Alarmanlage scharf/unscharf,
 *    kein Neustart, keine Skripte).
 *  - Der Token wird nie geloggt.
 */

const ALLOWED_GET = new Set(['/api/', '/api/config', '/api/states']);

const ALLOWED_ACTIONS = new Set([
  'light.turn_on', 'light.turn_off',
  'switch.turn_on', 'switch.turn_off',
  'cover.open_cover', 'cover.close_cover', 'cover.stop_cover',
  'cover.set_cover_position', 'cover.set_cover_tilt_position',
  'lock.lock', 'lock.unlock',
  'button.press',
  'climate.set_temperature', 'climate.set_hvac_mode',
  'water_heater.set_temperature', 'water_heater.set_operation_mode', 'timer.start', 'timer.cancel',
  'media_player.turn_on', 'media_player.turn_off', 'media_player.media_play', 'media_player.media_pause',
  'media_player.media_next_track', 'media_player.media_previous_track', 'media_player.volume_set', 'media_player.volume_mute',
  'vacuum.start', 'vacuum.stop', 'vacuum.return_to_base',
  'lawn_mower.start_mowing', 'lawn_mower.pause', 'lawn_mower.dock',
  'scene.turn_on', 'script.turn_on', 'input_button.press',
  'input_boolean.turn_on', 'input_boolean.turn_off',
  'fan.turn_on', 'fan.turn_off', 'fan.set_percentage',
  'valve.open_valve', 'valve.close_valve',
  'input_select.select_option', 'select.select_option', 'input_number.set_value', 'number.set_value',
]);

class HaError extends Error {
  constructor(message, status) {
    super(message);
    this.name = 'HaError';
    this.status = status || 0;
  }
}

function normalizeUrl(raw) {
  const text = String(raw || '').trim().replace(/\/+$/, '');
  if (!/^https?:\/\/[^\s/]+(:\d+)?$/i.test(text)) {
    throw new HaError('Adresse ungültig. Beispiel: http://192.168.1.20:8123');
  }
  return text;
}

class HaClient {
  constructor({ url, token, timeoutMs = 8000, fetchImpl } = {}) {
    this.url = normalizeUrl(url);
    this.token = String(token || '').trim();
    if (!this.token) throw new HaError('Zugriffstoken fehlt.');
    this.timeoutMs = timeoutMs;
    this.fetch = fetchImpl || globalThis.fetch;
    if (typeof this.fetch !== 'function') throw new HaError('Keine fetch-Funktion verfügbar.');
  }

  async _request(method, path, body, rawLimit) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);
    let response;
    try {
      response = await this.fetch(this.url + path, {
        method,
        headers: {
          Authorization: 'Bearer ' + this.token,
          'Content-Type': 'application/json',
        },
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: controller.signal,
      });
    } catch (err) {
      if (err && err.name === 'AbortError') throw new HaError('Home Assistant antwortet nicht (Zeitüberschreitung).');
      throw new HaError('Home Assistant nicht erreichbar: ' + ((err && err.cause && err.cause.code) || (err && err.message) || 'unbekannt'));
    } finally {
      clearTimeout(timer);
    }
    if (response.status === 401) throw new HaError('Zugriffstoken ungültig.', 401);
    if (response.status === 403) throw new HaError('Zugriff verweigert.', 403);
    if (response.status === 503) throw new HaError('Home Assistant fährt gerade herunter oder startet.', 503);
    if (!response.ok) throw new HaError('Home Assistant meldet Fehler ' + response.status + '.', response.status);
    if (rawLimit) {
      const buf = Buffer.from(await response.arrayBuffer());
      if (buf.length > rawLimit) throw new HaError('Bild zu groß.');
      return buf;
    }
    const text = await response.text();
    try {
      return text ? JSON.parse(text) : null;
    } catch (err) {
      throw new HaError('Antwort von Home Assistant nicht lesbar.');
    }
  }

  async get(path) {
    if (!ALLOWED_GET.has(path)) throw new HaError('Abfrage nicht erlaubt: ' + path);
    return this._request('GET', path);
  }

  /** Prüft Adresse und Token. */
  async ping() {
    await this.get('/api/');
    const config = await this.get('/api/config');
    return { version: config && config.version ? String(config.version) : '' };
  }

  async getStates() {
    const states = await this.get('/api/states');
    if (!Array.isArray(states)) throw new HaError('Antwort von Home Assistant unerwartet.');
    return states;
  }

  /** Aktuelles Bild einer Kamera (nur Einträge camera.xyz, höchstens 10 MB). */
  async getImage(entityId) {
    if (!/^camera\.[a-z0-9_]+$/.test(String(entityId))) throw new HaError('Kamera ungültig: ' + entityId);
    return this._request('GET', '/api/camera_proxy/' + entityId, undefined, 10 * 1024 * 1024);
  }

  /** Gäste-Code über Homeward Zugänge. Die Grenzen (Türen, Dauer) prüft Home Assistant. */
  async createGuest({ name, doors, hours }) {
    const list = String(doors || '').split(',').map((d) => d.trim()).filter(Boolean);
    const h = Number(hours);
    if (!String(name || '').trim() || !list.length || !(h > 0)) throw new HaError('Name, Türen und Stunden angeben.');
    const res = await this._request('POST', '/api/services/homeward_access/create_guest?return_response',
      { name: String(name).trim(), doors: list, hours: h });
    const guest = res && res.service_response;
    if (!guest || !guest.pin) throw new HaError('Kein Code erhalten. Ist der Teil "access" in Home Assistant eingerichtet?');
    return guest;
  }

  /** Personen und Verlauf über Homeward Zugänge; nur diese Dienste, die Grenzen prüft Home Assistant. */
  async access(service, data) {
    if (!['create_person', 'list_persons', 'set_pin', 'history', 'invite_phone'].includes(service)) throw new HaError('Aktion nicht erlaubt: ' + service);
    const path = '/api/services/homeward_access/' + service;
    if (service === 'invite_phone') return this._request('POST', path, data || {});
    const res = await this._request('POST', path + '?return_response', data || {});
    if (!res || !res.service_response) throw new HaError('Keine Antwort. Ist der Teil "access" in Home Assistant eingerichtet?');
    return res.service_response;
  }

  /** Heizpläne lesen und ändern; nur diese Dienste, geprüft wird in Home Assistant. */
  async heatPlans(service, data) {
    if (!['get', 'select', 'combine', 'set_room', 'new_plan', 'delete_plan'].includes(service)) throw new HaError('Aktion nicht erlaubt: ' + service);
    const path = '/api/services/homeward_heatplans/' + service;
    if (service !== 'get') return this._request('POST', path, data || {});
    const res = await this._request('POST', path + '?return_response', {});
    if (!res || !res.service_response) throw new HaError('Keine Antwort. Sind die Heizpläne in Home Assistant eingerichtet?');
    return res.service_response;
  }

  /** Nachricht in Home Assistant: in die Oberfläche oder an ein Handy mit der Home-Assistant-App. */
  async notify({ target, title, message, camera }) {
    const to = String(target || '').trim();
    const text = String(message || '').trim().slice(0, 1000);
    if (!text) throw new HaError('Nachricht fehlt.');
    const data = { title: String(title || 'Homeward').slice(0, 120), message: text };
    if (to === 'persistent_notification') return this._request('POST', '/api/services/persistent_notification/create', data);
    if (!/^mobile_app_[a-z0-9_]+$/.test(to)) throw new HaError('Ziel: persistent_notification oder mobile_app_... (Name aus Home Assistant).');
    const cam = String(camera || '').trim();
    if (cam) {
      if (!/^camera\.[a-z0-9_]+$/.test(cam)) throw new HaError('Kamera ungültig: ' + cam);
      data.data = { image: '/api/camera_proxy/' + cam };
    }
    return this._request('POST', '/api/services/notify/' + to, data);
  }

  /** Zeitschaltuhr; welche Geräte sie schalten darf, steht in Home Assistant. */
  async timers(service, data) {
    if (!['get', 'on_for', 'off', 'save_plan', 'delete_plan'].includes(service)) throw new HaError('Aktion nicht erlaubt: ' + service);
    const path = '/api/services/homeward_timers/' + service;
    if (service !== 'get') return this._request('POST', path, data || {});
    const res = await this._request('POST', path + '?return_response', {});
    if (!res || !res.service_response) throw new HaError('Keine Antwort. Ist die Zeitschaltuhr in Home Assistant eingerichtet?');
    return res.service_response;
  }

  async share(service, data) {
    if (!['get', 'set'].includes(service)) throw new HaError('Aktion nicht erlaubt: ' + service);
    const path = '/api/services/homeward_share/' + service;
    if (service !== 'get') return this._request('POST', path, data || {});
    const res = await this._request('POST', path + '?return_response', {});
    if (!res || !res.service_response) throw new HaError('Keine Antwort. Ist der Teil "Systeme" in Home Assistant eingerichtet?');
    return res.service_response;
  }

  async callAction(domain, action, data) {
    const key = domain + '.' + action;
    if (!ALLOWED_ACTIONS.has(key)) throw new HaError('Aktion nicht erlaubt: ' + key);
    return this._request('POST', '/api/services/' + domain + '/' + action, data || {});
  }
}

module.exports = { HaClient, HaError, ALLOWED_ACTIONS, ALLOWED_GET, normalizeUrl };
