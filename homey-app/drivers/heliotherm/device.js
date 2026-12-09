'use strict';

const Homey = require('homey');
const { poll } = require('../../lib/heliotherm');

class HeliothermDevice extends Homey.Device {
  async onInit() {
    this._failures = 0;
    this._timer = null;
    await this._poll();
    this._schedule();
  }

  _intervalMs() {
    const s = Number(this.getSetting('poll_seconds'));
    return (Number.isFinite(s) && s >= 10 ? Math.min(600, s) : 30) * 1000;
  }

  _schedule() {
    this._timer = this.homey.setTimeout(async () => {
      await this._poll();
      this._schedule();
    }, this._intervalMs());
  }

  async _poll() {
    const store = this.getStore();
    try {
      const values = await poll({ host: store.host, port: store.port, unit: store.unit, timeoutMs: 10000 }, Number(this.getSetting('address_offset')) || 0);
      this._failures = 0;
      await this.setAvailable();
      for (const [cap, value] of Object.entries(values)) {
        if (this.hasCapability(cap)) await this.setCapabilityValue(cap, value).catch(e => this.error('Wert setzen fehlgeschlagen', cap, e.message));
      }
    } catch (err) {
      this._failures += 1;
      this.error('Abfrage fehlgeschlagen', err.message);
      if (this._failures >= 3) await this.setUnavailable(err.message).catch(() => {});
    }
  }

  async onSettings() {
    this.homey.clearTimeout(this._timer);
    this._schedule();
  }

  async onDeleted() {
    this.homey.clearTimeout(this._timer);
  }

  async onUninit() {
    this.homey.clearTimeout(this._timer);
  }
}

module.exports = HeliothermDevice;
