// Desktop (Electron) injects loopback URLs + bridge key at runtime via window.__MOTIQ_DESKTOP__.
// Expo Go / web without Electron ignore this and keep EXPO_PUBLIC_* build-time values.

type DesktopCfg = Partial<{
  EXPO_PUBLIC_ARM_URL: string;
  EXPO_PUBLIC_BRIDGE_KEY: string;
  EXPO_PUBLIC_VISION_SERVER: string;
  EXPO_PUBLIC_TEACH_SERVER: string;
  EXPO_PUBLIC_CHOOSER_URL: string;
  EXPO_PUBLIC_XAI_API_KEY: string;
  EXPO_PUBLIC_XAI_PROXY: string;
  EXPO_PUBLIC_VISION_SOURCES: string;
  MOTIQ_DESKTOP: string;
  MOTIQ_BACKEND: string;
  MOTIQ_HAS_XAI_KEY: string;
  MOTIQ_SESSION_TOKEN: string;
  MOTIQ_ARM_MODEL: string;
}>;

declare global {
  // eslint-disable-next-line no-var
  var __MOTIQ_DESKTOP__: DesktopCfg | undefined;
  interface Window {
    __MOTIQ_DESKTOP__?: DesktopCfg;
    motiqDesktop?: {
      getConfig: () => Promise<DesktopCfg & { firstRunComplete?: boolean; backend?: string; visionMode?: string; robodkHint?: string }>;
      saveFirstRun: (p: { xaiApiKey?: string; backend?: string; visionMode?: string }) => Promise<DesktopCfg>;
      pickRobotFile: () => Promise<string | null>;
      openExternal: (url: string) => Promise<void>;
      exportDiagnostics?: () => Promise<string | null>;
      trainingPackStatus?: () => Promise<{ installed: boolean }>;
      ensureTrainingPack?: () => Promise<{ ok: boolean; already?: boolean; error?: string }>;
      onStatus?: (fn: (text: string) => void) => () => void;
      getStatus?: () => Promise<string>;
      restartServices?: () => Promise<{ ok: boolean; status?: string }>;
      setBackend?: (backend: 'mock' | 'robodk_sim') => Promise<{ ok: boolean; backend?: string; error?: string; status?: string }>;
      setApiKey?: (value: string) => Promise<{ ok: boolean; hasKey?: boolean; error?: string; cfg?: DesktopCfg }>;
    };
  }
}

/** Whether the Talk camera should open a device. A stored choice wins.
 *  The desktop default (synthetic) stays off so a normal PC is not asked for a webcam
 *  until the user turns the camera on or picks a live source. */
export function cameraStartsOn(desktop: boolean, stored: string | null, visionMode: string): boolean {
  if (stored === 'on') return true;
  if (stored === 'off') return false;
  if (!desktop) return true;
  return visionMode === 'webcam' || visionMode === 'realsense';
}

export function isMotiqDesktop(): boolean {
  try {
    if (typeof window !== 'undefined' && window.__MOTIQ_DESKTOP__?.MOTIQ_DESKTOP === '1') return true;
    if (typeof window !== 'undefined' && window.motiqDesktop) return true;
  } catch {
    /* ignore */
  }
  return false;
}

export function desktopBackend(): string {
  return desktopEnv('MOTIQ_BACKEND');
}

export function voiceKeyStatus(hasKey: boolean): string {
  return hasKey ? 'Voice key saved' : 'No voice key';
}

/** Desktop reports that a key is saved. The key itself is not on the page. */
export function desktopHasVoiceKey(): boolean {
  return desktopEnv('MOTIQ_HAS_XAI_KEY') === '1';
}

/** Settings copy when the arm list has not answered. Never a shell command or a port. */
export function chooserMissingHint(desktop: boolean): string {
  return desktop ? 'Arm list is still starting.' : 'The arm list is not running.';
}

export function hardwareHint(desktop: boolean): string {
  return desktop ? 'Pick the arm. Mock runs here. RoboDK checks the move.' : 'Pick the arm and the simulation.';
}

/** Shown when Show Motion cannot reach teach. No shell command, port, or env var. */
export function teachMissingHint(desktop: boolean): string {
  return desktop ? 'Teach is still starting.' : 'Teach is not running.';
}

export function teachMissingTitle(desktop: boolean): string {
  return desktop ? 'Show Motion is not ready yet' : 'Show Motion needs teach';
}

/** True when the picture had no tracked move, even if a task line is wrapped around that sentence. */
export function cameraMissedMove(summary: string): boolean {
  return summary.includes('The camera did not see a clear move.');
}

export function cameraMissingHint(desktop: boolean): string {
  return desktop ? 'The camera is still starting.' : 'The camera is not running.';
}

export function voiceKeyMissingHint(desktop: boolean): string {
  return desktop ? 'Add a voice key in Settings.' : 'No voice key is set.';
}

export function armMissingHint(desktop: boolean): string {
  return desktop ? 'The arm is still starting.' : 'The arm is not connected.';
}

export function armOfflineHint(desktop: boolean): string {
  return desktop ? 'The arm is not answering.' : 'The arm is offline.';
}

export type StackRestart = 'ready' | 'starting' | 'unavailable';

// The desktop app owns the local stack. A browser with no Electron shell cannot restart it.
export async function restartDesktopServices(): Promise<{ outcome: StackRestart; status: string }> {
  try {
    const desk = typeof window !== 'undefined' ? window.motiqDesktop : undefined;
    if (!desk?.restartServices) return { outcome: 'unavailable', status: '' };
    const result = await desk.restartServices();
    const status = typeof result?.status === 'string' ? result.status : '';
    if (status === 'Ready' || (result?.ok === true && !status)) return { outcome: 'ready', status: status || 'Ready' };
    return { outcome: 'starting', status };
  } catch {
    return { outcome: 'unavailable', status: '' };
  }
}

export function armSelectNotice(model: string, outcome: StackRestart, status = ''): string {
  if (outcome === 'ready') return `${model} is the active arm.`;
  if (outcome === 'unavailable') return `${model} saved. Restart Motiq to apply.`;
  if (status && status !== 'Ready') return `${model} saved. ${status}`;
  return `${model} saved. The arm is still starting.`;
}

/** Sent with teach and skill requests when the desktop shell minted a session. */
export function sessionHeaders(): Record<string, string> {
  const session = desktopEnv('MOTIQ_SESSION_TOKEN');
  return session ? { 'X-Motiq-Session': session } : {};
}

export function desktopEnv(key: keyof DesktopCfg): string {
  try {
    const cfg = (typeof window !== 'undefined' && (window.__MOTIQ_DESKTOP__ || globalThis.__MOTIQ_DESKTOP__)) || {};
    const v = cfg[key];
    return typeof v === 'string' ? v : '';
  } catch {
    return '';
  }
}
