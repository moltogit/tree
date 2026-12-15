import ELK, { type ElkExtendedEdge, type ElkNode } from 'elkjs/lib/elk.bundled.js';
import type { Point } from '@/core/commands/relations';
import type { Link, Person } from '@/core/state/workspaceStore';

export const PERSON_NODE_WIDTH = 224;
export const PERSON_NODE_HEIGHT = 84;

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

/**
 * Computes positions for persons without a saved position using ELK's layered
 * algorithm (parent -> child downward, crossing minimization). Existing
 * person.position values are always respected.
 */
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

  const personIds = new Set(persons.map((person) => person.id));
  const graphLinks = links.filter(
    (link) => personIds.has(link.source_person_id) && personIds.has(link.target_person_id),
  );
  const graph: ElkNode = {
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': 'DOWN',
      'elk.layered.layering.strategy': 'NETWORK_SIMPLEX',
      'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP',
      'elk.layered.nodePlacement.strategy': 'BRANDES_KOEPF',
      'elk.layered.spacing.nodeNodeBetweenLayers': '110',
      'elk.spacing.nodeNode': '90',
      'elk.padding': '[top=40,left=40,bottom=40,right=40]',
    },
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

  try {
    const laidOut = await getElk().layout(graph);
    for (const child of laidOut.children ?? []) {
      if (!result[child.id]) {
        result[child.id] = { x: child.x ?? 0, y: child.y ?? 0 };
      }
    }
  } catch {
    // Fallback to a simple vertical grid if ELK fails.
    missing.forEach((person, index) => {
      if (!result[person.id]) {
        result[person.id] = {
          x: (index % 3) * (PERSON_NODE_WIDTH + 60),
          y: Math.floor(index / 3) * (PERSON_NODE_HEIGHT + 80),
        };
      }
    });
  }

  // Any node ELK did not report still gets a deterministic fallback.
  missing.forEach((person, index) => {
    if (!result[person.id]) {
      result[person.id] = {
        x: (index % 3) * (PERSON_NODE_WIDTH + 60),
        y: Math.floor(index / 3) * (PERSON_NODE_HEIGHT + 80),
      };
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
