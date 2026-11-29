import env from './config';
import { desktopEnv } from './desktopConfig';

/* One way to call xAI from the app.
   - Motiq Desktop: a loopback proxy in the Electron main process adds the key. The page sends the bridge key
     and the session token, never the xAI key.
   - Developer setup: EXPO_PUBLIC_XAI_API_KEY in groky-app/.env, called directly (the key is then in the page). */
export const hasXai = (): boolean => !!(env.xaiProxy || env.xaiKey);

export async function xaiFetch(path: string, body: unknown): Promise<Response> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  let url: string;
  if (env.xaiProxy) {
    url = `${env.xaiProxy}/v1${path}`;
    headers['X-Motiq-Key'] = env.bridgeKey;
    const session = desktopEnv('MOTIQ_SESSION_TOKEN');
    if (session) headers['X-Motiq-Session'] = session;
  } else if (env.xaiKey) {
    url = `https://api.x.ai/v1${path}`;
    headers.Authorization = `Bearer ${env.xaiKey}`;
  } else {
    throw new Error('No xAI key. Add one in MOTIQ Settings.');
  }
  return fetch(url, { method: 'POST', headers, body: JSON.stringify(body) });
}
