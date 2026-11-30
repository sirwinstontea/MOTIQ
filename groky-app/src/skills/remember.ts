// Show Motion saves a skill and starts it in the same turn. React has not re-rendered yet, so the
// list the runner reads has to include the skill now.
export function rememberSkill<T extends { skill: { id: string } }>(list: T[], doc: T): T[] {
  return list.some((s) => s.skill.id === doc.skill.id)
    ? list.map((s) => (s.skill.id === doc.skill.id ? doc : s))
    : [...list, doc];
}
