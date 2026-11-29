// The arm selected in the catalog. A new skill is named for that arm.
// Until a catalog reply arrives, skills keep the template arm.

let current: string | null = null;

export function armLabel(arm: { brand?: string; model?: string } | null | undefined): string | null {
  if (!arm) return null;
  const brand = arm.brand?.trim() ?? '';
  const model = arm.model?.trim() ?? '';
  if (brand && model && model.toLowerCase().startsWith(brand.toLowerCase())) return model;
  const text = [brand, model].filter(Boolean).join(' ');
  return text || null;
}

export function rememberActiveArm(model: string | null | undefined) {
  const next = (model ?? '').trim();
  current = next || null;
}

export function activeArmModel(): string | null {
  return current;
}
