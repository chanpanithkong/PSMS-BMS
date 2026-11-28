/** Storage location hierarchy helpers (FR-ITM-008). */
export interface LocNode { id: string; code: string; name: string; parent_id?: string | null; is_active: boolean; item_count?: number; capacity?: number | null; type?: string }

export interface TreeRow<T extends LocNode> { loc: T; depth: number; path: string; hasChildren: boolean; subtreeItems: number; ancestors: string[] }

/** Depth-first order (siblings by code), with each location's full path and the items held in it and below it. */
export function locationTree<T extends LocNode>(locs: T[]): TreeRow<T>[] {
  const ids = new Set(locs.map((l) => l.id));
  const children = new Map<string | null, T[]>();
  for (const l of locs) {
    const p = l.parent_id && ids.has(l.parent_id) ? l.parent_id : null;
    children.set(p, [...(children.get(p) ?? []), l]);
  }
  for (const list of children.values()) list.sort((a, b) => a.code.localeCompare(b.code));
  const out: TreeRow<T>[] = [];
  const seen = new Set<string>();
  const walk = (parent: string | null, depth: number, path: string[], ancestors: string[]): number => {
    let total = 0;
    for (const l of children.get(parent) ?? []) {
      if (seen.has(l.id)) continue;              // defensive: never loop on bad data
      seen.add(l.id);
      const row: TreeRow<T> = { loc: l, depth, path: [...path, l.code].join(" › "), hasChildren: (children.get(l.id) ?? []).length > 0, subtreeItems: 0, ancestors };
      out.push(row);
      row.subtreeItems = (l.item_count ?? 0) + walk(l.id, depth + 1, [...path, l.code], [...ancestors, l.id]);
      total += row.subtreeItems;
    }
    return total;
  };
  walk(null, 0, [], []);
  return out;
}

/** A location and everything below it — none of these may become its parent. */
export function subtreeIds(locs: LocNode[], id: string): Set<string> {
  const out = new Set([id]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const l of locs) if (l.parent_id && out.has(l.parent_id) && !out.has(l.id)) { out.add(l.id); grew = true; }
  }
  return out;
}

/** Options for a location picker: active locations in tree order, labelled with their full path. */
export function locationOptions<T extends LocNode>(locs: T[] | null | undefined): { id: string; label: string }[] {
  return locationTree(locs ?? []).filter((r) => r.loc.is_active).map((r) => ({ id: r.loc.id, label: `${r.path} · ${r.loc.name}` }));
}
