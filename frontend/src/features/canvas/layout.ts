import ELK, { type ElkExtendedEdge, type ElkNode } from 'elkjs/lib/elk.bundled.js';
import type { Point } from '@/core/commands/relations';
import type { Link, Person } from '@/core/state/workspaceStore';

export const PERSON_NODE_WIDTH = 224;
export const PERSON_NODE_HEIGHT = 112;

export type LayoutMode = 'hierarchical' | 'vertical' | 'horizontal' | 'compact';

let elkInstance: InstanceType<typeof ELK> | null = null;

function getElk(): InstanceType<typeof ELK> {
  if (!elkInstance) {
    elkInstance = new ELK();
  }
  return elkInstance;
}

export type PositionMap = Record<string, Point>;

let renderedPositions: PositionMap = {};

export function setRenderedPositions(positions: PositionMap): void {
  renderedPositions = positions;
}

export function getRenderedPosition(personId: string): Point | undefined {
  return renderedPositions[personId];
}

export function clearRenderedPositions(): void {
  renderedPositions = {};
}

const COMPACT_LAYOUT_OPTIONS: Record<string, string> = {
  'elk.algorithm': 'mrtree',
  'elk.direction': 'DOWN',
  'elk.spacing.nodeNode': '34',
  'elk.spacing.edgeNode': '20',
  'elk.padding': '[top=32,left=32,bottom=32,right=32]',
};

interface GenerationalLayoutOptions {
  direction: 'vertical' | 'horizontal';
  layerGap: number;
  partnerGap: number;
  unitGap: number;
  groupGap: number;
  padding: number;
}

/**
 * Generational layouts are intentionally wide: each generation gets its own
 * row/column, couples stay together, sibling families are centered beneath
 * their parents and blocks never collide. This keeps abuelos → padres → hijos
 * → nietos lines visually separated.
 */
const GENERATIONAL_LAYOUT_OPTIONS: Record<
  Exclude<LayoutMode, 'compact'>,
  GenerationalLayoutOptions
> = {
  hierarchical: {
    direction: 'vertical',
    layerGap: 230,
    partnerGap: 32,
    unitGap: 110,
    groupGap: 190,
    padding: 48,
  },
  vertical: {
    direction: 'vertical',
    layerGap: 175,
    partnerGap: 28,
    unitGap: 76,
    groupGap: 132,
    padding: 40,
  },
  horizontal: {
    direction: 'horizontal',
    layerGap: 220,
    partnerGap: 28,
    unitGap: 72,
    groupGap: 128,
    padding: 40,
  },
};

function buildGraph(
  persons: readonly Person[],
  links: readonly Link[],
  layoutOptions: Record<string, string>,
): ElkNode {
  const personIds = new Set(persons.map((person) => person.id));
  const graphLinks = links.filter(
    (link) => personIds.has(link.source_person_id) && personIds.has(link.target_person_id),
  );
  return {
    id: 'root',
    layoutOptions,
    children: persons.map((person) => ({
      id: person.id,
      width: PERSON_NODE_WIDTH,
      height: PERSON_NODE_HEIGHT,
    })),
    edges: graphLinks.map<ElkExtendedEdge>((link) => ({
      id: link.id,
      sources: [link.source_person_id],
      targets: [link.target_person_id],
    })),
  };
}

async function runElkLayout(
  persons: readonly Person[],
  links: readonly Link[],
  layoutOptions: Record<string, string>,
): Promise<PositionMap> {
  const result: PositionMap = {};
  try {
    const laidOut = await getElk().layout(buildGraph(persons, links, layoutOptions));
    for (const child of laidOut.children ?? []) {
      result[child.id] = { x: child.x ?? 0, y: child.y ?? 0 };
    }
  } catch {
    // Caller applies deterministic fallback.
  }
  return result;
}

function gridFallback(persons: readonly Person[]): PositionMap {
  const result: PositionMap = {};
  persons.forEach((person, index) => {
    result[person.id] = {
      x: (index % 3) * (PERSON_NODE_WIDTH + 60),
      y: Math.floor(index / 3) * (PERSON_NODE_HEIGHT + 80),
    };
  });
  return result;
}

interface UnitPlacement {
  id: string;
  members: Person[];
  stableIndex: number;
  crossSize: number;
  width: number;
  desiredCenter: number | null;
  parentKey: string;
}

function computeGenerationalLayout(
  persons: readonly Person[],
  links: readonly Link[],
  options: GenerationalLayoutOptions,
): PositionMap {
  const ids = persons.map((person) => person.id);
  const personIds = new Set(ids);
  const indexById = new Map(ids.map((id, index) => [id, index]));

  // Union-find groups partners so each couple shares one generation and one block.
  const parent = new Map<string, string>(ids.map((id) => [id, id]));
  const find = (id: string): string => {
    let root = id;
    while (parent.get(root) !== root) {
      root = parent.get(root) ?? root;
    }
    let current = id;
    while (parent.get(current) !== root) {
      const next = parent.get(current) ?? root;
      parent.set(current, root);
      current = next;
    }
    return root;
  };
  const union = (a: string, b: string): void => {
    const rootA = find(a);
    const rootB = find(b);
    if (rootA === rootB) return;
    const indexA = indexById.get(rootA) ?? 0;
    const indexB = indexById.get(rootB) ?? 0;
    if (indexA <= indexB) {
      parent.set(rootB, rootA);
    } else {
      parent.set(rootA, rootB);
    }
  };

  const graphLinks = links.filter(
    (link) => personIds.has(link.source_person_id) && personIds.has(link.target_person_id),
  );
  for (const link of graphLinks) {
    if (link.kind === 'partner') {
      union(link.source_person_id, link.target_person_id);
    }
  }

  const units = new Map<string, Person[]>();
  for (const person of persons) {
    const root = find(person.id);
    const members = units.get(root);
    if (members) {
      members.push(person);
    } else {
      units.set(root, [person]);
    }
  }
  for (const members of units.values()) {
    members.sort((a, b) => (indexById.get(a.id) ?? 0) - (indexById.get(b.id) ?? 0));
  }

  // Generation levels: parents always sit strictly above their children and
  // partners share a level. Relaxation is bounded so malformed cycles still
  // produce a finite deterministic layout.
  const levels = new Map<string, number>([...units.keys()].map((id) => [id, 0]));
  const parentEdges = new Map<string, Set<string>>();
  for (const link of graphLinks) {
    if (link.kind !== 'parent_child') continue;
    const parentUnit = find(link.source_person_id);
    const childUnit = find(link.target_person_id);
    if (parentUnit === childUnit) continue;
    const existing = parentEdges.get(childUnit);
    if (existing) {
      existing.add(parentUnit);
    } else {
      parentEdges.set(childUnit, new Set([parentUnit]));
    }
  }
  const edgeList: Array<[string, string]> = [];
  for (const [childUnit, parents] of parentEdges) {
    for (const parentUnit of parents) {
      edgeList.push([parentUnit, childUnit]);
    }
  }
  const maxIterations = Math.max(units.size, 1);
  for (let iteration = 0; iteration < maxIterations; iteration += 1) {
    let changed = false;
    for (const [parentUnit, childUnit] of edgeList) {
      const next = (levels.get(parentUnit) ?? 0) + 1;
      if ((levels.get(childUnit) ?? 0) < next) {
        levels.set(childUnit, next);
        changed = true;
      }
    }
    if (!changed) break;
  }
  const minLevel = Math.min(...levels.values(), 0);
  for (const [unitId, level] of levels) {
    levels.set(unitId, level - minLevel);
  }
  const maxLevel = Math.max(...levels.values(), 0);

  const unitsByLevel = new Map<number, string[]>();
  for (const unitId of units.keys()) {
    const level = levels.get(unitId) ?? 0;
    const bucket = unitsByLevel.get(level);
    if (bucket) {
      bucket.push(unitId);
    } else {
      unitsByLevel.set(level, [unitId]);
    }
  }
  for (const bucket of unitsByLevel.values()) {
    bucket.sort((a, b) => {
      const indexA = indexById.get(units.get(a)?.[0]?.id ?? '') ?? 0;
      const indexB = indexById.get(units.get(b)?.[0]?.id ?? '') ?? 0;
      return indexA - indexB;
    });
  }

  const isVertical = options.direction === 'vertical';
  const crossSize = isVertical ? PERSON_NODE_WIDTH : PERSON_NODE_HEIGHT;
  const mainSize = isVertical ? PERSON_NODE_HEIGHT : PERSON_NODE_WIDTH;
  const result: PositionMap = {};
  const centers = new Map<string, number>();

  for (let level = 0; level <= maxLevel; level += 1) {
    const unitIds = unitsByLevel.get(level) ?? [];
    if (unitIds.length === 0) continue;
    const mainCoordinate = options.padding + level * (mainSize + options.layerGap);
    const placements: UnitPlacement[] = unitIds.map((unitId) => {
      const members = units.get(unitId) ?? [];
      const parents = [...(parentEdges.get(unitId) ?? [])]
        .filter((parentUnit) => centers.has(parentUnit))
        .sort();
      const desiredCenter =
        parents.length > 0
          ? parents.reduce((sum, parentUnit) => sum + (centers.get(parentUnit) ?? 0), 0) /
            parents.length
          : null;
      const width =
        members.length * crossSize + Math.max(0, members.length - 1) * options.partnerGap;
      return {
        id: unitId,
        members,
        stableIndex: indexById.get(members[0]?.id ?? '') ?? 0,
        crossSize,
        width,
        desiredCenter,
        // Siblings with the same parents form one group centered beneath that
        // couple; unparented people in the same generation share a row block.
        parentKey: parents.length > 0 ? parents.join('|') : `root:${level}`,
      };
    });

    const grouped = new Map<string, UnitPlacement[]>();
    for (const placement of placements) {
      const group = grouped.get(placement.parentKey);
      if (group) {
        group.push(placement);
      } else {
        grouped.set(placement.parentKey, [placement]);
      }
    }
    const groups = [...grouped.values()].map((items) => {
      items.sort((a, b) => a.stableIndex - b.stableIndex);
      const width =
        items.reduce((sum, item) => sum + item.width, 0) +
        Math.max(0, items.length - 1) * options.unitGap;
      const desiredCenters = items
        .map((item) => item.desiredCenter)
        .filter((value): value is number => value !== null);
      const desiredCenter =
        desiredCenters.length > 0
          ? desiredCenters.reduce((sum, value) => sum + value, 0) / desiredCenters.length
          : null;
      const stableIndex = Math.min(...items.map((item) => item.stableIndex));
      return { items, width, desiredCenter, stableIndex };
    });
    groups.sort((a, b) => {
      if (a.desiredCenter !== null && b.desiredCenter !== null) {
        return a.desiredCenter - b.desiredCenter || a.stableIndex - b.stableIndex;
      }
      if (a.desiredCenter !== null) return -1;
      if (b.desiredCenter !== null) return 1;
      return a.stableIndex - b.stableIndex;
    });

    let cursor = Number.NEGATIVE_INFINITY;
    for (const group of groups) {
      const desiredLeft =
        group.desiredCenter !== null ? group.desiredCenter - group.width / 2 : Number.NEGATIVE_INFINITY;
      let left = Math.max(desiredLeft, cursor);
      if (!Number.isFinite(left)) left = options.padding;
      let unitCursor = left;
      for (const item of group.items) {
        centers.set(item.id, unitCursor + item.width / 2);
        item.members.forEach((member, memberIndex) => {
          const cross =
            unitCursor + memberIndex * (item.crossSize + options.partnerGap);
          const roundedCross = Math.round(cross);
          const roundedMain = Math.round(mainCoordinate);
          result[member.id] = isVertical
            ? { x: roundedCross, y: roundedMain }
            : { x: roundedMain, y: roundedCross };
        });
        unitCursor += item.width + options.unitGap;
      }
      cursor = unitCursor - options.unitGap + options.groupGap;
    }
  }

  // Normalize so the bounding box starts at a predictable padding offset.
  return result;
}

/** Computes a full automatic layout for every person in the selected distribution. */
export async function computeLayout(
  persons: readonly Person[],
  links: readonly Link[],
  mode: LayoutMode,
): Promise<PositionMap> {
  if (persons.length === 0) return {};
  if (mode === 'compact') {
    const raw = await runElkLayout(persons, links, COMPACT_LAYOUT_OPTIONS);
    const fallback = gridFallback(persons);
    const result: PositionMap = {};
    for (const person of persons) {
      result[person.id] = raw[person.id] ?? fallback[person.id] ?? { x: 0, y: 0 };
    }
    return result;
  }
  const result = computeGenerationalLayout(
    persons,
    links,
    GENERATIONAL_LAYOUT_OPTIONS[mode],
  );
  const fallback = gridFallback(persons);
  const normalized = normalizePositions(result, persons, GENERATIONAL_LAYOUT_OPTIONS[mode].padding);
  for (const person of persons) {
    if (!normalized[person.id]) {
      normalized[person.id] = fallback[person.id] ?? { x: 0, y: 0 };
    }
  }
  return normalized;
}

function normalizePositions(
  positions: PositionMap,
  persons: readonly Person[],
  padding: number,
): PositionMap {
  if (persons.length === 0) return positions;
  let minX = Number.POSITIVE_INFINITY;
  let minY = Number.POSITIVE_INFINITY;
  for (const person of persons) {
    const position = positions[person.id];
    if (!position) continue;
    if (position.x < minX) minX = position.x;
    if (position.y < minY) minY = position.y;
  }
  if (!Number.isFinite(minX) || !Number.isFinite(minY)) return positions;
  const normalized: PositionMap = {};
  for (const person of persons) {
    const position = positions[person.id];
    if (!position) continue;
    normalized[person.id] = {
      x: Math.round(position.x - minX + padding),
      y: Math.round(position.y - minY + padding),
    };
  }
  return normalized;
}

function collides(a: Point, b: Point): boolean {
  const gapX = 32;
  const gapY = 32;
  return (
    Math.abs(a.x - b.x) < PERSON_NODE_WIDTH + gapX &&
    Math.abs(a.y - b.y) < PERSON_NODE_HEIGHT + gapY
  );
}

function findFreeSlot(candidate: Point, occupied: readonly Point[]): Point {
  if (!occupied.some((point) => collides(candidate, point))) {
    return candidate;
  }
  const stepX = PERSON_NODE_WIDTH + 32;
  const stepY = PERSON_NODE_HEIGHT + 32;
  for (let radius = 1; radius <= 8; radius += 1) {
    for (let dy = -radius; dy <= radius; dy += 1) {
      for (let dx = -radius; dx <= radius; dx += 1) {
        if (Math.max(Math.abs(dx), Math.abs(dy)) !== radius) continue;
        const slot = {
          x: candidate.x + dx * stepX,
          y: candidate.y + dy * stepY,
        };
        if (!occupied.some((point) => collides(slot, point))) {
          return slot;
        }
      }
    }
  }
  return candidate;
}

/**
 * Computes positions for persons without a saved position using the broad
 * generation layout. Existing person.position values are always respected.
 */
export async function layoutPersons(
  persons: readonly Person[],
  links: readonly Link[],
): Promise<PositionMap> {
  const result: PositionMap = {};
  const missing = persons.filter((person) => !person.position);
  const occupied: Point[] = [];
  for (const person of persons) {
    if (person.position) {
      result[person.id] = { x: person.position.x, y: person.position.y };
      occupied.push({ x: person.position.x, y: person.position.y });
    }
  }
  if (missing.length === 0) return result;

  const raw = computeGenerationalLayout(
    persons,
    links,
    GENERATIONAL_LAYOUT_OPTIONS.hierarchical,
  );
  const normalized = normalizePositions(
    raw,
    persons,
    GENERATIONAL_LAYOUT_OPTIONS.hierarchical.padding,
  );
  for (const person of missing) {
    const position = normalized[person.id];
    if (position) {
      result[person.id] = position;
    }
  }

  // Any node not reported still gets a deterministic fallback.
  const fallback = gridFallback(persons);
  missing.forEach((person) => {
    if (!result[person.id]) {
      result[person.id] = fallback[person.id] ?? { x: 0, y: 0 };
    }
  });

  // Existing positions are respected; shift missing nodes that would overlap them.
  missing.forEach((person) => {
    const candidate = result[person.id];
    if (!candidate) return;
    const slot = findFreeSlot(candidate, occupied);
    result[person.id] = slot;
    occupied.push(slot);
  });

  return result;
}
