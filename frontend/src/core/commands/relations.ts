import type { components } from '@/core/api-types';
import type { Link } from '@/core/state/workspaceStore';

export type Point = components['schemas']['Point'];
export type XYPosition = Point;

export type RelationKind = 'parent' | 'child' | 'partner';
export type LinkKind = 'parent_child' | 'partner';
export type DropSide = 'above' | 'below' | 'left' | 'right';

export interface ProposedLink {
  kind: LinkKind;
  /** For parent_child this is the parent/mother; for partner either endpoint. */
  personId: string;
  otherPersonId: string;
}

export interface ValidationResult {
  valid: boolean;
  reason?: string;
}

export const REASON_CYCLE = 'Ciclo ancestral';
export const REASON_SELF = 'No se puede vincular consigo mismo';
export const REASON_DUPLICATE = 'Esa relación ya existe';
export const REASON_PARTNER_DUPLICATE = 'Esa pareja ya está vinculada';

function isParentChildLink(link: Link): boolean {
  return link.kind === 'parent_child';
}

/**
 * True when `ancestorId` is a proper ancestor of `descendantId` following
 * parent_child links (source = parent, target = child).
 */
export function isAncestor(
  links: Readonly<Record<string, Link>>,
  ancestorId: string,
  descendantId: string,
): boolean {
  if (ancestorId === descendantId) return false;
  const childrenByParent = new Map<string, string[]>();
  for (const link of Object.values(links)) {
    if (!isParentChildLink(link)) continue;
    const children = childrenByParent.get(link.source_person_id) ?? [];
    children.push(link.target_person_id);
    childrenByParent.set(link.source_person_id, children);
  }

  const visited = new Set<string>();
  const queue: string[] = [ancestorId];
  while (queue.length > 0) {
    const current = queue.shift();
    if (current === undefined) break;
    if (visited.has(current)) continue;
    visited.add(current);
    const children = childrenByParent.get(current) ?? [];
    for (const childId of children) {
      if (childId === descendantId) return true;
      if (!visited.has(childId)) queue.push(childId);
    }
  }
  return false;
}

export function validateProposedLink(
  links: Readonly<Record<string, Link>>,
  proposal: ProposedLink,
): ValidationResult {
  const { kind, personId, otherPersonId } = proposal;
  if (personId === otherPersonId) {
    return { valid: false, reason: REASON_SELF };
  }

  const existing = Object.values(links);

  if (kind === 'parent_child') {
    // source = parent, target = child
    const duplicate = existing.some(
      (link) =>
        link.kind === 'parent_child' &&
        link.source_person_id === personId &&
        link.target_person_id === otherPersonId,
    );
    if (duplicate) {
      return { valid: false, reason: REASON_DUPLICATE };
    }
    // Adding parentId -> childId creates a cycle when childId is already an
    // ancestor of parentId.
    if (isAncestor(links, otherPersonId, personId)) {
      return { valid: false, reason: REASON_CYCLE };
    }
    return { valid: true };
  }

  const duplicatePartner = existing.some(
    (link) =>
      link.kind === 'partner' &&
      ((link.source_person_id === personId && link.target_person_id === otherPersonId) ||
        (link.source_person_id === otherPersonId && link.target_person_id === personId)),
  );
  if (duplicatePartner) {
    return { valid: false, reason: REASON_PARTNER_DUPLICATE };
  }
  return { valid: true };
}

export function normalizeHandleId(handleId: string | null | undefined): string | null {
  if (!handleId) return null;
  if (handleId === 'top' || handleId === 'bottom' || handleId === 'left' || handleId === 'right') {
    return handleId;
  }
  return null;
}

export function relationKindFromHandle(
  handleId: string | null | undefined,
  fallback: RelationKind = 'child',
): RelationKind {
  switch (normalizeHandleId(handleId)) {
    case 'top':
      return 'parent';
    case 'bottom':
      return 'child';
    case 'left':
    case 'right':
      return 'partner';
    default:
      return fallback;
  }
}

/** Infers the side of the target node where the pointer was released. */
export function inferDropSide(point: XYPosition, targetCenter: XYPosition): DropSide {
  const dx = point.x - targetCenter.x;
  const dy = point.y - targetCenter.y;
  if (Math.abs(dx) > Math.abs(dy)) {
    return dx < 0 ? 'left' : 'right';
  }
  return dy < 0 ? 'above' : 'below';
}

/**
 * Resolves a normalized parent_child/partner proposal from a drag between two
 * existing people. The origin (source) handle has priority:
 *   top    -> target is parent of source
 *   bottom -> source is parent of target
 *   sides  -> partner
 * When the origin handle is unavailable, the drop side relative to the target
 * is used (above => target is parent, below => source is parent, sides => partner).
 */
export function proposalFromDrop(params: {
  sourceId: string;
  sourceHandle?: string | null;
  targetId: string;
  targetHandle?: string | null;
  dropSide?: DropSide | null;
}): ProposedLink {
  const { sourceId, sourceHandle, targetId, targetHandle, dropSide } = params;
  const origin = normalizeHandleId(sourceHandle);

  // A directional drop on the target body (outside the center dead-zone) wins.
  if (dropSide === 'above') {
    return { kind: 'parent_child', personId: targetId, otherPersonId: sourceId };
  }
  if (dropSide === 'below') {
    return { kind: 'parent_child', personId: sourceId, otherPersonId: targetId };
  }
  if (dropSide === 'left' || dropSide === 'right') {
    return { kind: 'partner', personId: sourceId, otherPersonId: targetId };
  }

  if (origin === 'top') {
    return { kind: 'parent_child', personId: targetId, otherPersonId: sourceId };
  }
  if (origin === 'bottom') {
    return { kind: 'parent_child', personId: sourceId, otherPersonId: targetId };
  }
  if (origin === 'left' || origin === 'right') {
    return { kind: 'partner', personId: sourceId, otherPersonId: targetId };
  }

  // Last resort: infer from the target handle orientation.
  if (targetHandle === 'top') {
    return { kind: 'parent_child', personId: targetId, otherPersonId: sourceId };
  }
  if (targetHandle === 'bottom') {
    return { kind: 'parent_child', personId: sourceId, otherPersonId: targetId };
  }
  return { kind: 'partner', personId: sourceId, otherPersonId: targetId };
}

export function validateDrop(
  links: Readonly<Record<string, Link>>,
  params: {
    sourceId: string;
    sourceHandle?: string | null;
    targetId: string;
    targetHandle?: string | null;
    dropSide?: DropSide | null;
  },
): { proposal: ProposedLink; valid: boolean; reason?: string } {
  const proposal = proposalFromDrop(params);
  const result = validateProposedLink(links, proposal);
  return {
    proposal,
    valid: result.valid,
    ...(result.reason ? { reason: result.reason } : {}),
  };
}

const CARD_WIDTH = 224;
const CARD_HEIGHT = 84;
const GAP_X = 28;
const GAP_Y = 28;
function overlaps(a: Point, b: Point): boolean {
  return (
    Math.abs(a.x - b.x) < CARD_WIDTH + GAP_X - 44 &&
    Math.abs(a.y - b.y) < CARD_HEIGHT + GAP_Y - 32
  );
}

/**
 * Picks a visible, non-overlapping position near the anchor node for toolbar
 * and keyboard quick-create actions.
 */
export function findFreePosition(
  anchor: Point,
  relationKind: RelationKind,
  occupied: readonly Point[],
): Point {
  const candidates: Point[] = [];
  const xShifts = [0, 260, -260, 520, -520];
  for (let ring = 0; ring < 6; ring += 1) {
    for (const dx of xShifts) {
      if (relationKind === 'parent') {
        candidates.push({ x: anchor.x + dx, y: anchor.y - (170 + ring * (CARD_HEIGHT + GAP_Y)) });
      } else if (relationKind === 'child') {
        candidates.push({ x: anchor.x + dx, y: anchor.y + (170 + ring * (CARD_HEIGHT + GAP_Y)) });
      } else {
        const sideOffset = dx === 0 ? CARD_WIDTH + GAP_X + 16 : dx + Math.sign(dx) * (CARD_WIDTH + GAP_X);
        candidates.push({
          x: anchor.x + sideOffset,
          y: anchor.y + (dx === 0 ? 0 : ring * 20),
        });
      }
    }
  }

  for (const candidate of candidates) {
    if (!occupied.some((point) => overlaps(candidate, point))) {
      return candidate;
    }
  }
  return candidates[candidates.length - 1] ?? { x: anchor.x, y: anchor.y + CARD_HEIGHT + GAP_Y };
}

export function relationKindFromDropPosition(
  sourcePosition: Point,
  dropPosition: XYPosition,
  sourceHandle?: string | null,
): RelationKind {
  const handleKind = normalizeHandleId(sourceHandle);
  if (handleKind) {
    return relationKindFromHandle(handleKind, 'child');
  }
  const dx = dropPosition.x - sourcePosition.x;
  const dy = dropPosition.y - sourcePosition.y;
  if (Math.abs(dy) >= Math.abs(dx)) {
    return dy < 0 ? 'parent' : 'child';
  }
  return 'partner';
}

