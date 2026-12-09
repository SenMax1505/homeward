'use strict';

/* Test-Gerät: spricht Modbus TCP (Funktion 03, 04, 06). */

const net = require('node:net');

function startModbus(regs = {}, opts = {}) {
  const writes = [];
  const server = net.createServer(socket => {
    let buf = Buffer.alloc(0);
    socket.on('error', () => {});
    socket.on('data', chunk => {
      buf = Buffer.concat([buf, chunk]);
      while (buf.length >= 7) {
        const len = buf.readUInt16BE(4);
        if (buf.length < 6 + len) return;
        const frame = buf.subarray(0, 6 + len); buf = buf.subarray(6 + len);
        if (opts.silent) return;
        const tid = frame.readUInt16BE(0), unit = frame.readUInt8(6), fc = frame.readUInt8(7);
        const reply = pdu => { const h = Buffer.alloc(7); h.writeUInt16BE(opts.badTid ? tid + 1 : tid, 0); h.writeUInt16BE(pdu.length + 1, 4); h.writeUInt8(unit, 6); socket.write(Buffer.concat([h, pdu])); };
        const addr = frame.readUInt16BE(8), arg = frame.readUInt16BE(10);
        if (fc === 3 || fc === 4) {
          for (let i = 0; i < arg; i += 1) if (!(addr + i in regs) && opts.strict) return reply(Buffer.from([fc | 0x80, 2]));
          const out = Buffer.alloc(2 + arg * 2); out.writeUInt8(fc, 0); out.writeUInt8(arg * 2, 1);
          for (let i = 0; i < arg; i += 1) out.writeUInt16BE((regs[addr + i] || 0) & 0xffff, 2 + i * 2);
          reply(out);
        } else if (fc === 6) {
          regs[addr] = arg; writes.push([addr, arg]); reply(frame.subarray(7, 12));
        } else reply(Buffer.from([fc | 0x80, 1]));
      }
    });
  });
  return new Promise(res => server.listen(0, '127.0.0.1', () => res({ port: server.address().port, regs, writes, close: () => new Promise(r => { server.close(r); server.closeAllConnections && server.closeAllConnections(); }) })));
}

module.exports = { startModbus };
