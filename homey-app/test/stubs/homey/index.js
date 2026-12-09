'use strict';

/*
 * Minimaler Ersatz für das echte "homey"-Modul, nur damit die Tests laufen.
 * Das echte Modul gibt es nur auf dem Homey selbst.
 */

class App {
  constructor(homey) { this.homey = homey; }
  log() {}
  error() {}
}

class Driver {
  constructor(homey, manifest) { this.homey = homey; this.manifest = manifest || {}; }
  log() {}
  error() {}
}

class Device {
  constructor({ homey, data, capabilities, store, settings }) {
    this.homey = homey;
    this._data = data;
    this._store = store || {};
    this._settings = settings || {};
    this._caps = [...capabilities];
    this.values = {};
    this.listeners = {};
    this.available = true;
    this.unavailableMessage = null;
    this.history = [];
  }
  getData() { return this._data; }
  getStore() { return this._store; }
  getSetting(k) { return this._settings[k]; }
  getName() { return this._data.id; }
  async setCameraImage(id, title, image) { this.cameraImages = this.cameraImages || {}; this.cameraImages[id] = { title, image }; }
  getCapabilities() { return this._caps; }
  hasCapability(c) { return this._caps.includes(c); }
  registerCapabilityListener(c, fn) { this.listeners[c] = fn; }
  async setCapabilityValue(c, v) { this.values[c] = v; this.history.push([c, v]); }
  async setUnavailable(msg) { this.available = false; this.unavailableMessage = msg; }
  async setAvailable() { this.available = true; this.unavailableMessage = null; }
  log() {}
  error() {}
  // nur für Tests: Eingabe in Homey nachspielen
  async trigger(c, v) { return this.listeners[c](v); }
}

module.exports = { App, Driver, Device };
