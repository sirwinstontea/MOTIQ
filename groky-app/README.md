# Motiq UI (`groky-app`)

Shared React Native UI used by the **Electron desktop** app (`../desktop/`). End users install Motiq from `desktop/` — they never run Expo, Metro, or Expo Go.

## Desktop (supported)

```bash
cd ../desktop
npm install
npm run build:web   # Vite aliases Expo packages → desktop/ui/shims
npm start
```

See [`../desktop/README.md`](../desktop/README.md).

## Optional: Expo Go (developers only)

Mobile/tablet Expo Go remains possible for experiments, but it is **not** the product path.

```bash
npm install
cp .env.example .env   # EXPO_PUBLIC_XAI_API_KEY, etc.
npx expo start
```

## Layout

Five tabs (Talk, Cameras, Robots, Skills, History) plus Settings. Voice session, skill editor, and teach flows live under `src/`. Desktop first-run is `src/components/FirstRunDesktop.tsx` (API key → camera → arm).
