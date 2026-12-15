import { describe, expect, it } from 'vitest';
import type { Link } from '@/core/state/workspaceStore';
import {
  REASON_CYCLE,
  REASON_DUPLICATE,
  REASON_PARTNER_DUPLICATE,
  REASON_SELF,
  findFreePosition,
  inferDropSide,
  isAncestor,
  proposalFromDrop,
  relationKindFromDropPosition,
  relationKindFromHandle,
  validateDrop,
  validateProposedLink,
} from './relations';

function link(partial: Partial<Link> & Pick<Link, 'id' | 'kind' | 'source_person_id' | 'target_person_id'>): Link {
  return {
    tree_id: 'tree-1',
    union_id: null,
    ...partial,
  };
}

const LINKS: Record<string, Link> = {
  ab: link({ id: 'ab', kind: 'parent_child', source_person_id: 'A', target_person_id: 'B' }),
  bc: link({ id: 'bc', kind: 'parent_child', source_person_id: 'B', target_person_id: 'C' }),
  partner: link({ id: 'partner', kind: 'partner', source_person_id: 'B', target_person_id: 'D' }),
};

describe('relation validation (anti-cycle)', () => {
  it('detects ancestors following parent_child links', () => {
    expect(isAncestor(LINKS, 'A', 'B')).toBe(true);
    expect(isAncestor(LINKS, 'A', 'C')).toBe(true);
    expect(isAncestor(LINKS, 'C', 'A')).toBe(false);
    expect(isAncestor(LINKS, 'A', 'A')).toBe(false);
    expect(isAncestor(LINKS, 'D', 'B')).toBe(false);
  });

  it('rejects self relations', () => {
    expect(
      validateProposedLink(LINKS, { kind: 'parent_child', personId: 'A', otherPersonId: 'A' }),
    ).toEqual({ valid: false, reason: REASON_SELF });
    expect(
      validateProposedLink(LINKS, { kind: 'partner', personId: 'A', otherPersonId: 'A' }),
    ).toEqual({ valid: false, reason: REASON_SELF });
  });

  it('rejects ancestry cycles in both directions', () => {
    // C is a descendant of A, so making C a parent of A creates a cycle.
    expect(
      validateProposedLink(LINKS, { kind: 'parent_child', personId: 'C', otherPersonId: 'A' }),
    ).toEqual({ valid: false, reason: REASON_CYCLE });
    // B is ancestor of C, making C parent of B is also a cycle.
    expect(
      validateProposedLink(LINKS, { kind: 'parent_child', personId: 'C', otherPersonId: 'B' }),
    ).toEqual({ valid: false, reason: REASON_CYCLE });
  });

  it('allows valid new parent/child links', () => {
    expect(
      validateProposedLink(LINKS, { kind: 'parent_child', personId: 'D', otherPersonId: 'C' }),
    ).toEqual({ valid: true });
    expect(
      validateProposedLink(LINKS, { kind: 'parent_child', personId: 'A', otherPersonId: 'D' }),
    ).toEqual({ valid: true });
  });

  it('rejects duplicate parent_child and partner links', () => {
    expect(
      validateProposedLink(LINKS, { kind: 'parent_child', personId: 'A', otherPersonId: 'B' }),
    ).toEqual({ valid: false, reason: REASON_DUPLICATE });
    expect(
      validateProposedLink(LINKS, { kind: 'partner', personId: 'D', otherPersonId: 'B' }),
    ).toEqual({ valid: false, reason: REASON_PARTNER_DUPLICATE });
  });

  it('allows partners when no exact pair exists yet', () => {
    expect(
      validateProposedLink(LINKS, { kind: 'partner', personId: 'A', otherPersonId: 'C' }),
    ).toEqual({ valid: true });
  });
});

describe('drag & drop proposal inference', () => {
  it('uses the origin handle semantics for handle drops', () => {
    expect(
      proposalFromDrop({ sourceId: 'A', sourceHandle: 'top', targetId: 'B' }),
    ).toEqual({ kind: 'parent_child', personId: 'B', otherPersonId: 'A' });
    expect(
      proposalFromDrop({ sourceId: 'A', sourceHandle: 'bottom', targetId: 'B' }),
    ).toEqual({ kind: 'parent_child', personId: 'A', otherPersonId: 'B' });
    expect(
      proposalFromDrop({ sourceId: 'A', sourceHandle: 'right', targetId: 'B' }),
    ).toEqual({ kind: 'partner', personId: 'A', otherPersonId: 'B' });
    expect(
      proposalFromDrop({ sourceId: 'A', sourceHandle: 'left', targetId: 'B' }),
    ).toEqual({ kind: 'partner', personId: 'A', otherPersonId: 'B' });
  });

  it('infers body drops from the vertical/horizontal direction', () => {
    expect(
      proposalFromDrop({ sourceId: 'A', targetId: 'B', dropSide: 'above' }),
    ).toEqual({ kind: 'parent_child', personId: 'B', otherPersonId: 'A' });
    expect(
      proposalFromDrop({ sourceId: 'A', targetId: 'B', dropSide: 'below' }),
    ).toEqual({ kind: 'parent_child', personId: 'A', otherPersonId: 'B' });
    expect(
      proposalFromDrop({ sourceId: 'A', targetId: 'B', dropSide: 'right' }),
    ).toEqual({ kind: 'partner', personId: 'A', otherPersonId: 'B' });
  });

  it('validates drags against existing links (green/red feedback)', () => {
    const invalid = validateDrop(LINKS, {
      sourceId: 'C',
      sourceHandle: 'bottom',
      targetId: 'A',
    });
    expect(invalid.valid).toBe(false);
    expect(invalid.reason).toBe(REASON_CYCLE);
    expect(invalid.proposal).toEqual({
      kind: 'parent_child',
      personId: 'C',
      otherPersonId: 'A',
    });

    const valid = validateDrop(LINKS, {
      sourceId: 'D',
      sourceHandle: 'bottom',
      targetId: 'A',
    });
    expect(valid.valid).toBe(true);
  });

  it('maps handles and empty-pane drop direction to quick relation kinds', () => {
    expect(relationKindFromHandle('top')).toBe('parent');
    expect(relationKindFromHandle('bottom')).toBe('child');
    expect(relationKindFromHandle('left')).toBe('partner');
    expect(relationKindFromHandle('right')).toBe('partner');
    expect(relationKindFromHandle('unknown', 'child')).toBe('child');

    expect(
      relationKindFromDropPosition({ x: 0, y: 0 }, { x: 0, y: -150 }, 'top'),
    ).toBe('parent');
    expect(
      relationKindFromDropPosition({ x: 0, y: 0 }, { x: 0, y: 150 }, 'bottom'),
    ).toBe('child');
    expect(
      relationKindFromDropPosition({ x: 0, y: 0 }, { x: 200, y: 0 }, 'right'),
    ).toBe('partner');
    expect(
      relationKindFromDropPosition({ x: 0, y: 0 }, { x: 0, y: -150 }, null),
    ).toBe('parent');
  });

  it('infers the drop side from the pointer relative to the target center', () => {
    const center = { x: 100, y: 100 };
    expect(inferDropSide({ x: 100, y: 20 }, center)).toBe('above');
    expect(inferDropSide({ x: 100, y: 180 }, center)).toBe('below');
    expect(inferDropSide({ x: 20, y: 100 }, center)).toBe('left');
    expect(inferDropSide({ x: 180, y: 100 }, center)).toBe('right');
  });

  it('places quick-created relatives without overlapping existing nodes', () => {
    const occupied = [{ x: 0, y: 0 }];
    const parentPos = findFreePosition({ x: 0, y: 0 }, 'parent', occupied);
    expect(parentPos.y).toBeLessThan(-50);
    const childPos = findFreePosition({ x: 0, y: 0 }, 'child', occupied);
    expect(childPos.y).toBeGreaterThan(50);
    const partnerPos = findFreePosition({ x: 0, y: 0 }, 'partner', occupied);
    expect(Math.abs(partnerPos.x)).toBeGreaterThan(150);
    expect(
      occupied.some(
        (point) =>
          Math.abs(point.x - partnerPos.x) < 100 && Math.abs(point.y - partnerPos.y) < 40,
      ),
    ).toBe(false);
  });
});
