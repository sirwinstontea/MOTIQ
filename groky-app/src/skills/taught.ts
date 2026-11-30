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
