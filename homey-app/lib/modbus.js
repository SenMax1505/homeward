'use strict';

/*
 * Minimaler Modbus-TCP-Client ohne Fremdpakete.
 * Je Abfrage wird neu verbunden und wieder getrennt (so empfiehlt es sich bei einfachen Geräten,
 * die nur wenige gleichzeitige Verbindungen zulassen). Unterstützt: Funktion 03, 04 (lesen), 06 (ein Register schreiben).
 */

const net = require('node:net');

class ModbusError extends Error {
  constructor(message, code) {
    super(message);
    this.name = 'ModbusError';
    this.code = code || 0;
  }
}

let nextTid = 1;

function request({ host, port = 502, unit = 1, timeoutMs = 10000 }, fc, payload) {
  return new Promise((resolve, reject) => {
    const tid = (nextTid = (nextTid % 65535) + 1);
    const pdu = Buffer.concat([Buffer.from([fc]), payload]);
    const header = Buffer.alloc(7);
    header.writeUInt16BE(tid, 0);
    header.writeUInt16BE(0, 2);
    header.writeUInt16BE(pdu.length + 1, 4);
    header.writeUInt8(unit, 6);
    const frame = Buffer.concat([header, pdu]);

    const socket = new net.Socket();
    let buf = Buffer.alloc(0);
    let done = false;
    const finish = (err, value) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      socket.destroy();
      if (err) reject(err); else resolve(value);
    };
    const timer = setTimeout(() => finish(new ModbusError('Keine Antwort vom Gerät (Zeitüberschreitung).')), timeoutMs);
    socket.on('error', err => finish(new ModbusError('Verbindung fehlgeschlagen: ' + (err.code || err.message))));
    socket.on('close', () => finish(new ModbusError('Verbindung vom Gerät beendet.')));
    socket.on('data', chunk => {
      buf = Buffer.concat([buf, chunk]);
      if (buf.length < 8) return;
      const len = buf.readUInt16BE(4);
      if (buf.length < 6 + len) return;
      if (buf.readUInt16BE(0) !== tid) return finish(new ModbusError('Antwort passt nicht zur Anfrage.'));
      const rfc = buf.readUInt8(7);
      if (rfc === (fc | 0x80)) return finish(new ModbusError('Gerät meldet Fehler ' + buf.readUInt8(8), buf.readUInt8(8)));
      if (rfc !== fc) return finish(new ModbusError('Unerwartete Funktion in der Antwort.'));
      finish(null, buf.subarray(8, 6 + len));
    });
    socket.connect(port, host, () => socket.write(frame));
  });
}

/** Liest Register. input=true: Funktion 04, sonst 03. Rückgabe: Array von 16-Bit-Werten ohne Vorzeichen. */
async function readRegisters(conn, address, count, input = true) {
  if (count < 1 || count > 125) throw new ModbusError('Anzahl der Register ungültig.');
  const p = Buffer.alloc(4);
  p.writeUInt16BE(address, 0);
  p.writeUInt16BE(count, 2);
  const data = await request(conn, input ? 4 : 3, p);
  const bytes = data.readUInt8(0);
  if (bytes !== count * 2 || data.length < 1 + bytes) throw new ModbusError('Antwort hat falsche Länge.');
  const out = [];
  for (let i = 0; i < count; i += 1) out.push(data.readUInt16BE(1 + i * 2));
  return out;
}

async function writeRegister(conn, address, value) {
  const p = Buffer.alloc(4);
  p.writeUInt16BE(address, 0);
  p.writeUInt16BE(value & 0xffff, 2);
  await request(conn, 6, p);
}

const toInt16 = v => (v > 0x7fff ? v - 0x10000 : v);
const toUint32 = (hi, lo) => hi * 65536 + lo;

module.exports = { ModbusError, request, readRegisters, writeRegister, toInt16, toUint32 };
