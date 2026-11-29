import path from 'node:path';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const root = path.resolve(__dirname);
const shims = path.resolve(root, 'ui/shims');

export default defineConfig({
  root: path.resolve(root, 'ui'),
  base: './',
  plugins: [react()],
  resolve: {
    // Prefer .web.* so Metro-style platform files win (player.web.ts, etc.)
    extensions: ['.web.tsx', '.web.ts', '.tsx', '.ts', '.web.jsx', '.web.js', '.jsx', '.js', '.json'],
    // Force a single React copy (groky-app/node_modules/react must not win over desktop/).
    dedupe: ['react', 'react-dom', 'react-native-web'],
    alias: [
      { find: 'react-native', replacement: path.join(root, 'node_modules/react-native-web') },
      {
        find: 'react-native-safe-area-context',
        replacement: path.join(root, 'node_modules/react-native-safe-area-context'),
      },
      { find: /^react$/, replacement: path.join(root, 'node_modules/react') },
      { find: /^react-dom$/, replacement: path.join(root, 'node_modules/react-dom') },
      { find: '@react-native-async-storage/async-storage', replacement: path.join(shims, 'async-storage.ts') },
      { find: 'expo-haptics', replacement: path.join(shims, 'expo-haptics.ts') },
      { find: 'expo-status-bar', replacement: path.join(shims, 'expo-status-bar.tsx') },
      { find: 'expo-document-picker', replacement: path.join(shims, 'expo-document-picker.ts') },
      { find: 'expo-camera', replacement: path.join(shims, 'expo-camera.tsx') },
      { find: 'expo-audio', replacement: path.join(shims, 'expo-audio.ts') },
      { find: 'expo-file-system/legacy', replacement: path.join(shims, 'expo-file-system-legacy.ts') },
      { find: 'expo-file-system', replacement: path.join(shims, 'expo-file-system.ts') },
      { find: 'expo-speech', replacement: path.join(shims, 'expo-speech.ts') },
      { find: 'expo-font', replacement: path.join(shims, 'expo-font.ts') },
      { find: 'expo-asset', replacement: path.join(shims, 'expo-asset.ts') },
      { find: '@expo/vector-icons', replacement: path.join(shims, 'vector-icons.tsx') },
      { find: '@expo-google-fonts/inter', replacement: path.join(shims, 'google-fonts-inter.ts') },
      { find: '@expo-google-fonts/jetbrains-mono', replacement: path.join(shims, 'google-fonts-jetbrains.ts') },
      { find: 'expo', replacement: path.join(shims, 'expo.ts') },
    ],
  },
  define: {
    __DEV__: JSON.stringify(process.env.NODE_ENV !== 'production'),
    global: 'globalThis',
    'process.env.NODE_ENV': JSON.stringify(process.env.NODE_ENV || 'development'),
  },
  server: {
    port: 5173,
    strictPort: true,
  },
  build: {
    outDir: path.resolve(root, 'renderer'),
    emptyOutDir: true,
    sourcemap: true,
    target: 'es2022',
  },
  optimizeDeps: {
    include: ['react-native-web', 'react-native-safe-area-context'],
    esbuildOptions: {
      resolveExtensions: ['.web.tsx', '.web.ts', '.tsx', '.ts', '.web.jsx', '.web.js', '.jsx', '.js'],
      loader: { '.js': 'jsx' },
    },
  },
});
