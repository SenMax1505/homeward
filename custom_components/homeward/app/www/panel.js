/* Homeward Verwaltung als Seite in Home Assistant. */
const TABS = [
  ['persons', 'Personen', 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0'],
  ['access_log', 'Zutritt', 'M8 7h12M8 12h12M8 17h12M4 7h.01M4 12h.01M4 17h.01'],
  ['heat_plans', 'Heizpläne', 'M10 14V5a2 2 0 0 1 4 0v9a4 4 0 1 1-4 0z'],
  ['timers', 'Zeitpläne', 'M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 8v4l3 2'],
  ['share', 'Systeme', 'M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM5 4v4M3 6h4M19 4v4M17 6h4M12 18v4M10 20h4'],
];

/* Was die Seiten dürfen: je Seite die erlaubten Aktionen. */
const ALLOWED = {
  heat_plans: ['homeward_heatplans', ['select', 'combine', 'set_room', 'new_plan', 'delete_plan']],
  timers: ['homeward_timers', ['save_plan', 'delete_plan']],
  share: ['homeward_share', ['set']],
  persons: ['homeward_access', ['create_person', 'update_person', 'set_pin', 'remove_person', 'create_guest', 'revoke_guest', 'set_doors']],
};
const ANSWERS = new Set(['get', 'history', 'list_persons', 'list_guests', 'list_doors', 'create_person', 'set_pin', 'create_guest']);

async function call(hass, domain, service, data) {
  try {
    const res = await hass.callWS({ type: 'call_service', domain, service, service_data: data || {}, return_response: ANSWERS.has(service) });
    return (res && res.response) || {};
  } catch (err) {
    throw new Error((err && err.message) || 'Home Assistant antwortet nicht. Ist dieser Teil eingerichtet?');
  }
}

export async function api(hass, page, method, path, body) {
  if (page === 'access_log') return (await call(hass, 'homeward_access', 'history', { days: 7 })).entries || [];
  const [domain, services] = ALLOWED[page];
  const read = async () => {
    if (page !== 'persons') return call(hass, domain, 'get');
    const [p, g, d] = await Promise.all([call(hass, domain, 'list_persons'), call(hass, domain, 'list_guests'), call(hass, domain, 'list_doors')]);
    return { persons: p.persons || [], guests: g.guests || [], doors: d.doors || [] };
  };
  if (method === 'GET') return read();
  // Die Systeme-Seite schickt {entity, systems}, die anderen {service, data}
  const service = page === 'share' ? 'set' : body.service;
  const data = page === 'share' ? { entity: body.entity, systems: body.systems } : body.data;
  if (!services.includes(service)) throw new Error('In der Verwaltung wird nichts geschaltet.');
  const result = await call(hass, domain, service, data);
  const state = await read();
  if (page === 'persons') state.result = result;
  return state;
}

const STYLE = 'body{font-family:Roboto,-apple-system,Segoe UI,sans-serif;margin:0;padding:16px;color:#1d232b;background:#fff}'
  + 'h4{margin:6px 0}ul{padding:0;list-style:none}li{display:flex;justify-content:space-between;gap:12px;padding:8px 0;border-bottom:1px solid #8883}'
  + '#devices{display:none}';   // Zeitpläne: kein Schalten von Hand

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
        + 'header{background:#0f4c5c;color:#fff;padding:14px 18px;font-size:20px}header small{display:block;font-size:12px;opacity:.8}'
        + 'nav{display:flex;flex-wrap:wrap;gap:6px;padding:10px}button{font:inherit;cursor:pointer;display:flex;gap:6px;align-items:center;border:1px solid #d3d9df;background:#fff;color:inherit;border-radius:999px;padding:8px 14px}'
        + 'button.sel{background:#0f4c5c;border-color:#0f4c5c;color:#fff}button:focus-visible{outline:3px solid #e36414;outline-offset:1px}'
        + 'svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}'
        + 'iframe{flex:1;border:0;margin:0 10px 10px;border-radius:14px;background:#fff;min-height:0}</style>'
        + '<header>Homeward<small>Verwaltung für euer Smart Home</small></header><nav></nav><iframe title="Homeward"></iframe>';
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
      const style = win.document.createElement('style');
      style.textContent = STYLE;
      win.document.head.append(style);
      win.onHomeyReady({
        api: (method, path, body) => api(this._hass, page, method, path, body),
        ready() {}, setHeight() {},
      });
    }
  }
  if (!customElements.get('homeward-panel')) customElements.define('homeward-panel', HomewardPanel);
}
