/**
 * Persist the xAI API key with Electron safeStorage when available.
 * Falls back to electron-store only on machines without encryption (rare).
 */
const { safeStorage } = require('electron');

const KEY = 'xaiApiKeyEnc';
const LEGACY = 'xaiApiKey';

function canEncrypt() {
  try {
    return Boolean(safeStorage && safeStorage.isEncryptionAvailable());
  } catch {
    return false;
  }
}

function saveApiKey(store, plain) {
  const value = String(plain || '').trim();
  if (!value) {
    store.delete(KEY);
    store.delete(LEGACY);
    return;
  }
  if (canEncrypt()) {
    store.set(KEY, safeStorage.encryptString(value).toString('base64'));
    store.delete(LEGACY);
  } else {
    store.set(LEGACY, value);
  }
}

function loadApiKey(store) {
  const enc = store.get(KEY);
  if (enc && canEncrypt()) {
    try {
      return safeStorage.decryptString(Buffer.from(String(enc), 'base64'));
    } catch {
      // fall through
    }
  }
  return String(store.get(LEGACY, '') || '');
}

module.exports = { saveApiKey, loadApiKey, canEncrypt };
