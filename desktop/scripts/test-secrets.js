const assert = require('assert');

require('module')._cache[require.resolve('electron')] = {
  exports: {
    safeStorage: {
      isEncryptionAvailable: () => false,
    },
  },
};

const { saveApiKey, loadApiKey } = require('../src/secrets');

function memoryStore() {
  const data = {};
  return {
    get: (k, fallback) => (k in data ? data[k] : fallback),
    set: (k, v) => {
      data[k] = v;
    },
    delete: (k) => {
      delete data[k];
    },
  };
}

const store = memoryStore();
saveApiKey(store, '  xai-test-key  ');
assert.equal(loadApiKey(store), 'xai-test-key');
saveApiKey(store, '   ');
assert.equal(loadApiKey(store), '');
console.log('secrets ok');
