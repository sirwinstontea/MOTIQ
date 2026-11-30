import { robotCatalog, robotCatalogReady } from '../lib/robotCatalog';

/** Objects the user named in Settings. The cell's demo pieces stay available without this list. */

export type TaughtObject = {
  id: string;
  name: string;
  aliases?: string[];
  role?: string;
  spot?: string;
  grasp_m?: number[];
};

let taught: TaughtObject[] = [];

export function rememberTaughtObjects(objects: TaughtObject[] | null | undefined) {
  taught = (objects ?? []).filter((o) => o.id && o.name);
}

export function taughtObjects(): TaughtObject[] {
  return taught;
}

export function taughtPickIds(): string[] {
  return taught.filter((o) => o.role !== 'container').map((o) => o.id);
}

export function taughtPlaceIds(): string[] {
  return taught.filter((o) => o.role === 'container').map((o) => o.id);
}

function labelWords(label: string): string[] {
  return label.toLowerCase().replace(/_/g, ' ').split(/\s+/).filter(Boolean);
}

/** Longest saved name or alias contained in the phrase. A container is only a destination. */
export function matchTaught(query: string, kind: 'object' | 'dest'): TaughtObject | undefined {
  const q = query.toLowerCase().trim();
  if (!q) return undefined;
  let best: { score: number; obj: TaughtObject } | undefined;
  for (const obj of taught) {
    if (kind === 'dest' ? obj.role !== 'container' : obj.role === 'container') continue;
    const labels = [obj.name, obj.id.replace(/_/g, ' '), ...(obj.aliases ?? [])]
      .map((label) => label.toLowerCase().trim())
      .filter((label) => label.length > 2);
    for (const label of labels) {
      if (q !== label && !q.includes(label)) continue;
      if (!best || label.length > best.score) best = { score: label.length, obj };
    }
  }
  return best?.obj;
}

const GENERIC_NOUN = new Set(['object', 'thing', 'item', 'oggetto', 'cosa']);
// Italian color stems the camera uses, and the English word stored on a saved name.
const COLOR_EN: [string, string][] = [
  ['arancion', 'orange'],
  ['giall', 'yellow'],
  ['ross', 'red'],
  ['blu', 'blue'],
  ['verd', 'green'],
  ['bianc', 'white'],
  ['ner', 'black'],
  ['viola', 'purple'],
  ['grigi', 'grey'],
  ['marron', 'brown'],
];

function colorKey(word: string): string {
  const hit = COLOR_EN.find(([stem]) => word.startsWith(stem));
  return hit?.[1] ?? word;
}

/**
 * "red object" or "oggetto rosso" is the one saved pickable of that color.
 * Two of that color stay unmatched, and a place name is left for the cell's containers.
 */
export function matchTaughtColor(query: string, kind: 'object' | 'dest'): TaughtObject | undefined {
  if (kind !== 'object') return undefined;
  const parts = labelWords(query);
  if (parts.length !== 2) return undefined;
  const color = GENERIC_NOUN.has(parts[1]) ? parts[0] : GENERIC_NOUN.has(parts[0]) ? parts[1] : '';
  if (color.length < 3) return undefined;
  const want = colorKey(color);
  const found: TaughtObject[] = [];
  for (const obj of taught) {
    if (obj.role === 'container') continue;
    const words = [obj.name, obj.id, ...(obj.aliases ?? [])].flatMap((label) => labelWords(String(label ?? '')));
    if (!words.some((word) => word === color || colorKey(word) === want) || found.some((row) => row.id === obj.id)) continue;
    found.push(obj);
  }
  return found.length === 1 ? found[0] : undefined;
}

/** Read Settings again so a skill drafted at startup uses objects saved a moment ago. */
export async function loadTaughtFromCatalog(): Promise<void> {
  if (!robotCatalogReady()) return;
  const listed = await robotCatalog.listObjects();
  if (listed.ok) rememberTaughtObjects(listed.objects);
}
