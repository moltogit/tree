import ELK, { type ElkExtendedEdge, type ElkNode } from 'elkjs/lib/elk.bundled.js';
import type { Point } from '@/core/commands/relations';
import type { Link, Person } from '@/core/state/workspaceStore';

export const PERSON_NODE_WIDTH = 224;
export const PERSON_NODE_HEIGHT = 112;

export type LayoutMode = 'vertical' | 'horizontal' | 'compact';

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

const LAYOUT_OPTIONS: Record<LayoutMode, Record<string, string>> = {
  vertical: {
    'elk.algorithm': 'layered',
    'elk.direction': 'DOWN',
    'elk.layered.layering.strategy': 'NETWORK_SIMPLEX',
    'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP',
    'elk.layered.nodePlacement.strategy': 'BRANDES_KOEPF',
    'elk.layered.spacing.nodeNodeBetweenLayers': '110',
    'elk.spacing.nodeNode': '90',
    'elk.padding': '[top=40,left=40,bottom=40,right=40]',
  },
  horizontal: {
    'elk.algorithm': 'layered',
    'elk.direction': 'RIGHT',
    'elk.layered.layering.strategy': 'NETWORK_SIMPLEX',
    'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP',
    'elk.layered.nodePlacement.strategy': 'BRANDES_KOEPF',
    'elk.layered.spacing.nodeNodeBetweenLayers': '120',
    'elk.spacing.nodeNode': '80',
    'elk.padding': '[top=40,left=40,bottom=40,right=40]',
  },
  compact: {
    'elk.algorithm': 'mrtree',
    'elk.direction': 'DOWN',
    'elk.spacing.nodeNode': '34',
    'elk.spacing.edgeNode': '20',
    'elk.padding': '[top=32,left=32,bottom=32,right=32]',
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

/** Computes a full automatic layout for every person in the selected distribution. */
export async function computeLayout(
  persons: readonly Person[],
  links: readonly Link[],
  mode: LayoutMode,
): Promise<PositionMap> {
  if (persons.length === 0) return {};
  const raw = await runElkLayout(persons, links, LAYOUT_OPTIONS[mode]);
  const fallback = gridFallback(persons);
  const result: PositionMap = {};
  for (const person of persons) {
    result[person.id] = raw[person.id] ?? fallback[person.id] ?? { x: 0, y: 0 };
  }
  return result;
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
 * Computes positions for persons without a saved position using the default
 * vertical layered layout. Existing person.position values are always respected.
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

  const raw = await runElkLayout(persons, links, LAYOUT_OPTIONS.vertical);
  for (const person of persons) {
    const candidate = raw[person.id];
    if (!result[person.id] && candidate) {
      result[person.id] = candidate;
    }
  }

  // Any node ELK did not report still gets a deterministic fallback.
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
