import { describe, expect, it } from 'vitest';
import type { Link, Person } from '@/core/state/workspaceStore';
import { computeLayout, PERSON_NODE_HEIGHT, PERSON_NODE_WIDTH } from './layout';

function makePerson(id: string, name: string): Person {
  return {
    id,
    tree_id: 'tree-1',
    display_name: name,
    gender: 'unknown',
    birth_date: null,
    death_date: null,
    birth_place: null,
    death_place: null,
    notes: null,
    position: null,
    is_living: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  };
}

const persons = [
  makePerson('p1', 'Madre'),
  makePerson('p2', 'Padre'),
  makePerson('p3', 'Hija'),
  makePerson('p4', 'Nieto'),
];

const links: Link[] = [
  {
    id: 'l12',
    tree_id: 'tree-1',
    kind: 'partner',
    source_person_id: 'p1',
    target_person_id: 'p2',
    union_id: 'u1',
  },
  {
    id: 'l13',
    tree_id: 'tree-1',
    kind: 'parent_child',
    source_person_id: 'p1',
    target_person_id: 'p3',
    union_id: 'u1',
  },
  {
    id: 'l23',
    tree_id: 'tree-1',
    kind: 'parent_child',
    source_person_id: 'p2',
    target_person_id: 'p3',
    union_id: 'u1',
  },
  {
    id: 'l34',
    tree_id: 'tree-1',
    kind: 'parent_child',
    source_person_id: 'p3',
    target_person_id: 'p4',
    union_id: 'u2',
  },
];

describe('automatic layout modes', () => {
  it('computes vertical, horizontal and compact positions for every person', async () => {
    const vertical = await computeLayout(persons, links, 'vertical');
    const horizontal = await computeLayout(persons, links, 'horizontal');
    const compact = await computeLayout(persons, links, 'compact');

    for (const result of [vertical, horizontal, compact]) {
      expect(Object.keys(result).sort()).toEqual(['p1', 'p2', 'p3', 'p4']);
      for (const position of Object.values(result)) {
        expect(Number.isFinite(position.x)).toBe(true);
        expect(Number.isFinite(position.y)).toBe(true);
      }
    }

    // Vertical generations flow downwards.
    expect(vertical['p3']?.y ?? 0).toBeGreaterThan(vertical['p1']?.y ?? 0);
    expect(vertical['p4']?.y ?? 0).toBeGreaterThan(vertical['p3']?.y ?? 0);

    // Horizontal generations flow rightwards.
    expect(horizontal['p3']?.x ?? 0).toBeGreaterThan(horizontal['p1']?.x ?? 0);
    expect(horizontal['p4']?.x ?? 0).toBeGreaterThan(horizontal['p3']?.x ?? 0);

    // The compact layout is a distinct deterministic distribution.
    expect(compact).not.toEqual(vertical);
    const visible = Object.keys(vertical);
    for (let i = 0; i < visible.length; i += 1) {
      for (let j = i + 1; j < visible.length; j += 1) {
        const a = vertical[visible[i] ?? ''];
        const b = vertical[visible[j] ?? ''];
        if (!a || !b) continue;
        const overlaps =
          Math.abs(a.x - b.x) < PERSON_NODE_WIDTH && Math.abs(a.y - b.y) < PERSON_NODE_HEIGHT;
        expect(overlaps).toBe(false);
      }
    }
  });

  it('returns an empty map for an empty tree', async () => {
    expect(await computeLayout([], [], 'vertical')).toEqual({});
  });
});
