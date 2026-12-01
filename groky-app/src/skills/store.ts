// Learned skills (a typed or spoken task, a demonstration video, or the camera) are also kept on this computer
// by the teach server (computer-vision-to-app/teach_server.py -> computer-vision/data/skills/learned/<id>.json).
// The app keeps its own copy; the file is the one that survives a reinstall.
// goal_text is a clear sentence drafted on this computer. grok_prompt is a sentence the model turned into steps.
import env from '../lib/config';
import { sessionHeaders } from '../lib/desktopConfig';
import type { SkillDoc } from './schema';

const LEARNED_SOURCES = ['voice', 'video', 'vision', 'goal_text', 'grok_prompt'];

export const isLearned = (doc: SkillDoc) => LEARNED_SOURCES.includes(String(doc.skill.source?.type ?? ''));

async function call(path: string, init?: RequestInit, timeout = 5000): Promise<any> {
  if (!env.teachServer) return null;
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), timeout);
  try {
    const headers = { ...sessionHeaders(), ...((init?.headers as Record<string, string>) ?? {}) };
    const r = await fetch(`${env.teachServer}${path}`, { ...init, headers, signal: ctl.signal });
    return r.ok ? await r.json().catch(() => null) : null;
  } catch {
    return null; // the PC copy is a backup: never fail the app over it
  } finally {
    clearTimeout(t);
  }
}

export async function fetchLearned(): Promise<SkillDoc[]> {
  const j = await call('/skills');
  return Array.isArray(j?.skills) ? (j.skills as SkillDoc[]) : [];
}

export const storeLearned = (doc: SkillDoc) =>
  call('/skills', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(doc) });

export const deleteLearned = (id: string) => call(`/skills/${encodeURIComponent(id)}`, { method: 'DELETE' });
