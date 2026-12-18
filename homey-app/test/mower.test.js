'use strict';

const test = require('node:test');
const assert = require('node:assert');
const mapping = require('../lib/mapping');
const { ALLOWED_ACTIONS } = require('../lib/ha-client');

test('Mähroboter erscheint in Homey und lässt sich steuern', () => {
  const [dev] = mapping.listDevices([{ entity_id: 'lawn_mower.luba', state: 'mowing', attributes: { friendly_name: 'Luba' } }], 'vacuum');
  assert.ok(dev);
  assert.ok(JSON.stringify(dev).includes('lawn_mower.luba'));
  for (const a of ['start_mowing', 'pause', 'dock']) assert.ok(ALLOWED_ACTIONS.has('lawn_mower.' + a));
});
