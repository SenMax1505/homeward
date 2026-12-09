'use strict';

const { EntityDriver } = require('../../lib/entity-driver');

module.exports = class extends EntityDriver {
  driverId() {
    return 'climate';
  }
};
