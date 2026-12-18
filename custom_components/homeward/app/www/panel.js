/* Homeward Verwaltung als Seite in Home Assistant. */
const TABS = [
  ['today', 'Heute', 'M4 11l8-7 8 7v9H4z'],
  ['access', 'Zutritt', 'M6 21V4h12v17M3 21h18M15 12h.01'],
  ['plans', 'Pläne', 'M5 5h14v15H5zM5 10h14M9 3v4M15 3v4'],
];
const GEAR = 'M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2';

/* Was die Seiten ändern dürfen. Geschaltet wird nirgends. */
const ALLOWED = {
  access: { homeward_access: ['create_person', 'update_person', 'set_pin', 'remove_person', 'create_guest', 'revoke_guest'] },
  plans: { homeward_heatplans: ['select', 'combine', 'set_room', 'new_plan', 'delete_plan'], homeward_timers: ['save_plan', 'delete_plan'] },
  share: { homeward_share: ['set'] },
};
const ANSWERS = new Set(['get', 'history', 'list_persons', 'list_guests', 'list_doors', 'create_person', 'set_pin', 'create_guest']);
const OPENINGS = ['door', 'window', 'opening', 'garage_door'];
const ALARMS = ['smoke', 'gas', 'carbon_monoxide', 'moisture', 'tamper'];

async function call(hass, domain, service, data) {
  try {
    const res = await hass.callWS({ type: 'call_service', domain, service, service_data: data || {}, return_response: ANSWERS.has(service) });
    return (res && res.response) || {};
  } catch (err) {
    throw new Error((err && err.message) || 'Home Assistant antwortet nicht. Ist dieser Teil eingerichtet?');
  }
}

const get = (hass, part) => call(hass, 'homeward_' + part, 'get');

async function accessData(hass) {
  const [p, g, d, h] = await Promise.all([call(hass, 'homeward_access', 'list_persons'), call(hass, 'homeward_access', 'list_guests'),
    call(hass, 'homeward_access', 'list_doors'), call(hass, 'homeward_access', 'history', { days: 7 })]);
  return { persons: p.persons || [], guests: g.guests || [], doors: d.doors || [], log: h.entries || [] };
}

async function plansData(hass) {
  const [heat, timers] = await Promise.allSettled([get(hass, 'heatplans'), get(hass, 'timers')]);
  return { heat: heat.value && heat.value.areas ? heat.value : { areas: {}, combinations: [] },
    timers: timers.value && timers.value.plans ? timers.value : { devices: [], plans: [] } };
}

const minutesOf = (t) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3));

/* Was heute zählt. Ein nicht eingerichteter Teil fehlt einfach. */
export function today(access, plans, states, now) {
  const minute = now.getHours() * 60 + now.getMinutes();
  const day = now.getDay() === 0 || now.getDay() === 6 ? 'wochenende' : 'werktag';
  const heat = Object.entries(plans.heat.areas).map(([area, a]) => {
    const rooms = a.selected !== 'aus' && a.plans[a.selected];
    const points = rooms && Object.values(rooms)[0][day];
    if (!points || !points.length) return { area, temp: null, next: null };
    const past = points.filter((p) => minutesOf(p[0]) <= minute);
    return { area, temp: (past[past.length - 1] || points[points.length - 1])[1], next: points.find((p) => minutesOf(p[0]) > minute) || points[0] };
  });
  let timer = null;
  let best = Infinity;
  const weekday = (now.getDay() + 6) % 7;
  for (const p of plans.timers.plans) {
    for (let add = 0; add < 8; add += 1) {
      const wait = add * 1440 + minutesOf(p.start) - minute;
      if (wait <= 0 || !p.days.includes((weekday + add) % 7)) continue;
      if (wait < best) {
        best = wait;
        const device = plans.timers.devices.find((d) => d.entity === p.entity);
        const when = add === 0 ? 'heute' : add === 1 ? 'morgen' : 'in ' + add + ' Tagen';
        timer = { name: (device && device.name) || p.entity, when: when + ' um ' + p.start + ', ' + p.minutes + ' Minuten' };
      }
      break;
    }
  }
  const alarms = [];
  const open = [];
  for (const s of Object.values(states || {})) {
    const cls = s.attributes && s.attributes.device_class;
    const name = (s.attributes && s.attributes.friendly_name) || s.entity_id;
    if (s.entity_id.startsWith('binary_sensor.') && s.state === 'on') {
      if (ALARMS.includes(cls)) alarms.push(name);
      else if (OPENINGS.includes(cls)) open.push(name);
    } else if (s.entity_id.startsWith('alarm_control_panel.') && s.state === 'triggered') alarms.push('Einbruch');
  }
  return { log: access.log, guests: access.guests, heat, timer, alarms, open };
}

export async function api(hass, page, method, path, body) {
  if (page === 'today') {
    const [access, plans] = await Promise.allSettled([accessData(hass), plansData(hass)]);
    return today(access.value || { log: [], guests: [] }, plans.value, hass.states, new Date());
  }
  const read = () => (page === 'access' ? accessData(hass) : page === 'plans' ? plansData(hass) : get(hass, 'share'));
  if (method === 'GET') return read();
  // Die Systeme-Seite schickt {entity, systems}, die anderen {service, data, part}
  const service = page === 'share' ? 'set' : body.service;
  const data = page === 'share' ? { entity: body.entity, systems: body.systems } : body.data;
  const domain = page === 'plans' ? 'homeward_' + (body.part === 'heat' ? 'heatplans' : 'timers') : Object.keys(ALLOWED[page])[0];
  if (!(ALLOWED[page][domain] || []).includes(service)) throw new Error('In der Verwaltung wird nichts geschaltet.');
  const result = await call(hass, domain, service, data);
  const state = await read();
  if (page === 'access') state.result = result;
  return state;
}

const STYLE = 'body{font-family:Roboto,-apple-system,Segoe UI,sans-serif;margin:0;padding:16px;color:#1d232b;background:#f4f6f8}h4{margin:6px 0}';

if (globalThis.customElements) {
  class HomewardPanel extends HTMLElement {
    set hass(value) {
      this._hass = value;
      if (!this._built) this._build();
    }

    _build() {
      this._built = true;
      const root = this.attachShadow({ mode: 'open' });
      root.innerHTML = '<style>:host{display:flex;flex-direction:column;height:100%;background:#f4f6f8;color:#1d232b;font-family:Roboto,-apple-system,Segoe UI,sans-serif}'
        + 'header{display:flex;align-items:center;justify-content:space-between;background:#0f4c5c;color:#fff;padding:8px 16px;font-size:20px}header button{background:transparent;border:0;color:#fff;padding:8px}'
        + 'nav{display:flex;justify-content:center;gap:8px;padding:8px;background:#fff;border-top:1px solid #e3e7ea}button{font:inherit;cursor:pointer;display:flex;gap:6px;align-items:center;border:1px solid #d3d9df;background:#fff;color:inherit;border-radius:999px;padding:8px 14px}'
        + 'button.sel{background:#0f4c5c;border-color:#0f4c5c;color:#fff}button:focus-visible{outline:3px solid #e36414;outline-offset:1px}'
        + 'svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}'
        + 'iframe{flex:1;border:0;width:100%;min-height:0}</style>'
        + '<header><span>Homeward</span><button type="button" title="Smart-Home-Systeme" aria-label="Smart-Home-Systeme"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + GEAR + '"/></svg></button></header><iframe title="Homeward"></iframe><nav></nav>';
      root.querySelector('header button').addEventListener('click', () => this._open('share'));
      this._nav = root.querySelector('nav');
      this._frame = root.querySelector('iframe');
      this._frame.addEventListener('load', () => this._start());
      for (const [id, label, icon] of TABS) {
        const b = document.createElement('button');
        b.type = 'button';
        b.dataset.id = id;
        b.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + icon + '"/></svg><span>' + label + '</span>';
        b.addEventListener('click', () => this._open(id));
        this._nav.append(b);
      }
      this._open(TABS[0][0]);
    }

    _open(id) {
      this._page = id;
      for (const b of this._nav.children) b.classList.toggle('sel', b.dataset.id === id);
      this._frame.src = new URL(id + '/index.html', import.meta.url).href;
    }

    _start() {
      const win = this._frame.contentWindow;
      const page = this._page;
      if (!win || !win.onHomeyReady) return;
      if (page === 'share') {   // diese Seite ist dieselbe wie in Homey
        const style = win.document.createElement('style');
        style.textContent = STYLE;
        win.document.head.append(style);
      }
      win.onHomeyReady({
        api: (method, path, body) => api(this._hass, page, method, path, body),
        ready() {}, setHeight() {},
        open: (id) => this._open(id),
      });
    }
  }
  if (!customElements.get('homeward-panel')) customElements.define('homeward-panel', HomewardPanel);
}
