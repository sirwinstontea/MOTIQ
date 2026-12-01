// Expo inlines EXPO_PUBLIC_* at build time, so these must be read with literal keys.
// On Motiq Desktop (Electron), window.__MOTIQ_DESKTOP__ overrides loopback URLs at runtime.
// Fields are getters so a late inject (did-finish-load / first-run save) is visible to callers.
import { desktopEnv } from './desktopConfig';

const d = (key: Parameters<typeof desktopEnv>[0], fallback: string) => {
  const v = desktopEnv(key);
  return v || fallback;
};

const env = {
  get tokenUrl() {
    return process.env.EXPO_PUBLIC_TOKEN_URL ?? '';
  },
  get xaiKey() {
    // The desktop window must not use a key, even one baked in at build time.
    if (desktopEnv('MOTIQ_DESKTOP') === '1') return '';
    return d('EXPO_PUBLIC_XAI_API_KEY', process.env.EXPO_PUBLIC_XAI_API_KEY ?? '');
  },
  // Desktop: loopback proxy in the Electron main process. Dev: EXPO_PUBLIC_XAI_PROXY, if set.
  get xaiProxy() {
    if (desktopEnv('MOTIQ_DESKTOP') === '1') return desktopEnv('EXPO_PUBLIC_XAI_PROXY').replace(/\/$/, '');
    return (process.env.EXPO_PUBLIC_XAI_PROXY ?? '').replace(/\/$/, '');
  },
  get voiceModel() {
    return process.env.EXPO_PUBLIC_GROK_VOICE_MODEL || 'grok-voice-latest';
  },
  get voice() {
    return process.env.EXPO_PUBLIC_GROK_VOICE || 'eve';
  },
  // Optional BCP-47 hint for ASR (e.g. "it", "ja", "es-MX"). Empty = auto-detect all Grok Voice languages.
  // Spanish/Portuguese need a regional tag; bare "es" / "pt" are ignored by the API.
  get languageHint() {
    return (process.env.EXPO_PUBLIC_GROK_LANGUAGE_HINT ?? '').trim();
  },
  get dogUrl() {
    return (process.env.EXPO_PUBLIC_DOG_URL ?? '').replace(/\/$/, '');
  },
  get armUrl() {
    return d('EXPO_PUBLIC_ARM_URL', process.env.EXPO_PUBLIC_ARM_URL ?? '').replace(/\/$/, '');
  },
  get bridgeKey() {
    return d('EXPO_PUBLIC_BRIDGE_KEY', process.env.EXPO_PUBLIC_BRIDGE_KEY ?? '');
  },
  get visionModel() {
    return process.env.EXPO_PUBLIC_GROK_VISION_MODEL || 'grok-4.20-0309-non-reasoning';
  },
  get visionUrl() {
    return process.env.EXPO_PUBLIC_VISION_URL ?? '';
  },
  get visionServer() {
    return d('EXPO_PUBLIC_VISION_SERVER', process.env.EXPO_PUBLIC_VISION_SERVER ?? '').replace(/\/$/, '');
  },
  get visionSources() {
    return (d('EXPO_PUBLIC_VISION_SOURCES', process.env.EXPO_PUBLIC_VISION_SOURCES || 'arm,webcam') ||
      'arm,webcam') as string;
  },
  get teachServer() {
    return d('EXPO_PUBLIC_TEACH_SERVER', process.env.EXPO_PUBLIC_TEACH_SERVER ?? '').replace(/\/$/, '');
  },
  get chooserUrl() {
    return d('EXPO_PUBLIC_CHOOSER_URL', process.env.EXPO_PUBLIC_CHOOSER_URL ?? '').replace(/\/$/, '');
  },
  get cameras() {
    return process.env.EXPO_PUBLIC_CAMERAS ?? '';
  },
  // MOTIQ launcher (../launcher): setup wizard + settings on the robot PC, always 127.0.0.1 (it holds the keys)
  get launcherUrl() {
    return (process.env.EXPO_PUBLIC_LAUNCHER_URL ?? '').replace(/\/$/, '');
  },
};

export default env;

export const SAMPLE_RATE = 24000;
