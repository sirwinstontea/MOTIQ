import Module from 'node:module';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const dir = path.dirname(fileURLToPath(import.meta.url));
const stubs = {
  'react-native': path.join(dir, 'react-native-stub.cjs'),
  'expo-file-system/legacy': path.join(dir, 'expo-fs-stub.cjs'),
};

const orig = Module._resolveFilename;
Module._resolveFilename = function (request, parent, isMain, options) {
  if (stubs[request]) return stubs[request];
  return orig.call(this, request, parent, isMain, options);
};
