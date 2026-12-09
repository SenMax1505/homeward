'use strict';

/*
 * Fronius Wechselrichter über die lokale "Fronius Solar API V1" (HTTP, nur lesen).
 * Adresse: /solar_api/v1/GetPowerFlowRealtimeData.fcgi, ohne Anmeldung, im Heimnetz.
 * Die Solar API muss im Wechselrichter freigegeben sein (Einstellungen > Kommunikation > Solar API).
 *
 * Vorzeichen (nach den offenen Projekten, die diese Schnittstelle nutzen; das Hersteller-Dokument war nicht abrufbar):
 *   P_Grid  plus = Bezug aus dem Netz, minus = Einspeisung
 *   P_Akku  plus = Batterie entlädt, minus = Batterie lädt
 *   P_Load  minus = Verbrauch des Hauses
 *   P_PV    Erzeugung (null, wenn der Wechselrichter schläft)
 */

class FroniusError extends Error {}

function normalizeHost(host) {
  const h = String(host || '').trim();
  if (!/^[A-Za-z0-9.\-]+(:\d+)?$/.test(h)) throw new FroniusError('Adresse ungültig.');
  return h;
}

function decode(json) {
  const data = json && json.Body && json.Body.Data;
  if (!data || !data.Site) throw new FroniusError('Antwort des Wechselrichters unerwartet.');
  const site = data.Site;
  const inv = data.Inverters ? Object.values(data.Inverters)[0] || {} : {};
  const num = v => (typeof v === 'number' && Number.isFinite(v) ? v : null);
  const out = {};
  const pv = num(site.P_PV);
  const grid = num(site.P_Grid);
  const load = num(site.P_Load);
  const akku = num(site.P_Akku);
  out.measure_power = pv === null ? 0 : Math.max(0, pv);                 // PV-Erzeugung in W
  if (grid !== null) out['measure_power.grid'] = grid;                  // plus = Bezug
  if (load !== null) out['measure_power.load'] = Math.abs(load);        // Hausverbrauch in W
  if (akku !== null) out['measure_power.battery'] = akku;               // plus = Entladen
  const soc = num(inv.SOC);
  if (soc !== null) out.soc = soc;
  const total = num(site.E_Total);
  if (total !== null) out.meter_power = Math.round(total / 10) / 100;    // Wh in kWh
  const day = num(site.E_Day);
  if (day !== null) out.energy_day = Math.round(day / 10) / 100;
  return out;
}

async function poll({ host, timeoutMs = 8000, fetchImpl }) {
  const f = fetchImpl || globalThis.fetch;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await f('http://' + normalizeHost(host) + '/solar_api/v1/GetPowerFlowRealtimeData.fcgi', { signal: controller.signal });
    if (!res.ok) throw new FroniusError('Wechselrichter meldet Fehler ' + res.status + '. Ist die Solar API freigegeben?');
    return decode(await res.json());
  } catch (err) {
    if (err instanceof FroniusError) throw err;
    if (err && err.name === 'AbortError') throw new FroniusError('Wechselrichter antwortet nicht (Zeitüberschreitung).');
    throw new FroniusError('Wechselrichter nicht erreichbar: ' + ((err && err.cause && err.cause.code) || (err && err.message) || 'unbekannt'));
  } finally {
    clearTimeout(timer);
  }
}

module.exports = { poll, decode, normalizeHost, FroniusError };
