/* Gemeinsame Bausteine der Homeward-Seiten. */
const ICONS = { plus: 'M12 5v14M5 12h14', minus: 'M5 12h14', back: 'M15 5l-7 7 7 7', next: 'M9 5l7 7-7 7', check: 'M5 13l4 4 10-10',
  trash: 'M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3', key: 'M15 9a4 4 0 1 1-4-4 4 4 0 0 1 4 4zM11 13v8M11 17h3M11 20h3',
  door: 'M6 21V4h12v17M3 21h18M15 12h.01', heat: 'M10 14V5a2 2 0 0 1 4 0v9a4 4 0 1 1-4 0z', drop: 'M12 3s6 7 6 11a6 6 0 0 1-12 0c0-4 6-11 6-11z',
  shield: 'M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6zM9 12l2 2 4-4', bell: 'M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4', users: 'M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21a7 7 0 0 1 14 0M17 11a3 3 0 1 0-1-6M18 14a6 6 0 0 1 4 6' };
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
function icon(name) {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('aria-hidden', 'true');
  const p = document.createElementNS('http://www.w3.org/2000/svg', 'path'); p.setAttribute('d', ICONS[name]); s.append(p); return s;
}
function button(label, fn, cls, ic, title) {
  const b = el('button', cls || 'btn'); b.type = 'button';
  if (ic) b.append(icon(ic));
  if (label) b.append(el('span', '', label));
  if (title) { b.title = title; b.setAttribute('aria-label', title); }
  b.onclick = fn; return b;
}
function screen(title, opts, ...content) {
  $('msg').textContent = '';
  const top = el('div', 'top');
  if (opts.back) top.append(button('', opts.back, 'round', 'back', 'Zurück'));
  top.append(el('h2', '', title));
  if (opts.add) top.append(button('', opts.add.fn, 'round add', 'plus', opts.add.title));
  $('app').replaceChildren(top, ...content); window.scrollTo(0, 0);
}
function card(title, sub, opts) {
  const o = opts || {};
  const c = o.fn ? button('', o.fn, 'card ' + (o.cls || ''), null, title + ', ' + sub) : el('div', 'card ' + (o.cls || ''));
  if (o.avatar) c.append(o.avatar); else if (o.icon) c.append(icon(o.icon));
  const mid = el('div'); mid.append(el('b', '', title), el('small', '', sub)); c.append(mid);
  if (o.fn) c.append(icon('next'));
  return c;
}
function avatar(name) {
  const sum = [...name].reduce((n, ch) => n + ch.charCodeAt(0), 0);
  return el('span', 'avatar c' + (sum % 5), name.split(' ').map((w) => w.charAt(0)).join('').slice(0, 2).toUpperCase());
}
function field(label, value, type) {
  const l = el('label', '', label), i = el(type === 'select' ? 'select' : 'input');
  if (type !== 'select') { i.type = type || 'text'; i.value = value === undefined || value === null ? '' : value; }
  i.id = 'f' + label.replace(/\W/g, ''); l.htmlFor = i.id;
  return { nodes: [l, i], input: i };
}
function chips(all, chosen, label) {
  const box = el('div', 'chips');
  const draw = () => box.replaceChildren(...all.map((v) => {
    const on = chosen.has(v);
    const b = button(label ? label(v) : String(v), () => { if (on) chosen.delete(v); else chosen.add(v); draw(); }, on ? 'chip sel' : 'chip', on ? 'check' : 'plus');
    b.setAttribute('aria-pressed', String(on)); return b;
  }));
  draw(); return box;
}
/* Rückfrage vor jedem Löschen */
function sure(question, yes, fn) {
  const close = () => { $('veil').style.display = 'none'; };
  const no = button('Nein, behalten', close);
  $('dialog').replaceChildren(el('p', '', question), button(yes, () => { close(); fn(); }, 'btn red', 'trash'), no);
  $('veil').style.display = 'grid'; no.focus();
}
const WORDS = { kueche: 'Küche', buero: 'Büro', gaenge: 'Gänge', gemuetlich: 'Gemütlich', kuehl: 'Kühl' };
const nice = (s) => String(s).split('_').map((w) => WORDS[w] || w.charAt(0).toUpperCase() + w.slice(1)).join(' ');
const clock = (t) => new Date(t).toLocaleTimeString('de', { hour: '2-digit', minute: '2-digit' });
const dayName = (t) => { const d = new Date(t).toDateString(), n = new Date(); if (d === n.toDateString()) return 'Heute'; n.setDate(n.getDate() - 1); return d === n.toDateString() ? 'Gestern' : new Date(t).toLocaleDateString('de', { weekday: 'long', day: 'numeric', month: 'long' }); };
