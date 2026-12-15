import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore, type Link, type Person, type Union } from '@/core/state/workspaceStore';

const api = vi.hoisted(() => ({
  listTrees: vi.fn(),
  createTree: vi.fn(),
  getSubgraph: vi.fn(),
  quickCreatePerson: vi.fn(),
  updatePerson: vi.fn(),
  deletePerson: vi.fn(),
  createLink: vi.fn(),
  deleteLink: vi.fn(),
  undoOperation: vi.fn(),
}));

vi.mock('@/shared/api/treeApi', () => api);

import {
  CreateLinkCommand,
  DeletePersonCommand,
  QuickCreateCommand,
  RenamePersonCommand,
  UnlinkCommand,
} from './commands';

const TREE = {
  id: 'tree-1',
  name: 'Mi árbol',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

function person(id: string, name: string, x = 0, y = 0): Person {
  return {
    id,
    tree_id: TREE.id,
    display_name: name,
    gender: 'unknown',
    birth_date: null,
    death_date: null,
    birth_place: null,
    death_place: null,
    notes: null,
    position: { x, y },
    is_living: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  };
}

function link(partial: Partial<Link> & Pick<Link, 'id' | 'kind' | 'source_person_id' | 'target_person_id'>): Link {
  return {
    tree_id: TREE.id,
    union_id: null,
    ...partial,
  };
}

function union(id: string, partners: string[], children: string[]): Union {
  return {
    id,
    tree_id: TREE.id,
    partners,
    children,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  };
}

function seed(persons: Person[], links: Link[] = [], unions: Union[] = []): void {
  useWorkspaceStore.getState().setGraph({
    tree: TREE,
    persons,
    links,
    unions,
  });
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe('canvas commands (optimistic + undo/redo)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useWorkspaceStore.getState().resetWorkspace();
    api.undoOperation.mockResolvedValue({
      undone: true,
      action: 'quick_create',
      tree_id: TREE.id,
    });
  });

  it('QuickCreateCommand applies an optimistic node, commits server entities and undoes/redoes', async () => {
    const root = person('A', 'Ana');
    seed([root]);
    const pending = deferred<{
      person: Person;
      links: Link[];
      union: Union | null;
      undo_token: string;
    }>();
    api.quickCreatePerson.mockReturnValueOnce(pending.promise);

    const createdPerson = person('P2', 'Sin nombre', 0, -170);
    const createdLink = link({
      id: 'L1',
      kind: 'parent_child',
      source_person_id: 'P2',
      target_person_id: 'A',
    });
    const createdUnion = union('U1', [], ['A']);

    const commandPromise = QuickCreateCommand.execute(TREE.id, {
      display_name: 'Sin nombre',
      position: { x: 0, y: -170 },
      relative_to_person_id: 'A',
      relation_kind: 'parent',
    });

    // Optimistic local node/link exist while the API call is in flight.
    expect(Object.values(useWorkspaceStore.getState().persons)).toHaveLength(2);
    expect(Object.values(useWorkspaceStore.getState().links)).toHaveLength(1);

    pending.resolve({
      person: createdPerson,
      links: [createdLink],
      union: createdUnion,
      undo_token: 'tok-quick',
    });
    const command = await commandPromise;

    expect(api.quickCreatePerson).toHaveBeenCalledWith(TREE.id, {
      display_name: 'Sin nombre',
      position: { x: 0, y: -170 },
      relative_to_person_id: 'A',
      relation_kind: 'parent',
    });
    let state = useWorkspaceStore.getState();
    expect(Object.keys(state.persons)).toEqual(['A', 'P2']);
    expect(state.links['L1']?.source_person_id).toBe('P2');
    expect(state.unions['U1']).toBeDefined();
    expect(state.editingPersonId).toBe('P2');
    expect(state.selectedPersonId).toBe('P2');
    expect(state.focusRequest?.personId).toBe('P2');

    api.getSubgraph.mockResolvedValueOnce({
      tree: TREE,
      persons: [root],
      links: [],
      unions: [],
    });
    await command.undo();
    expect(api.undoOperation).toHaveBeenCalledWith(TREE.id, 'tok-quick');
    state = useWorkspaceStore.getState();
    expect(Object.keys(state.persons)).toEqual(['A']);
    expect(Object.keys(state.links)).toHaveLength(0);

    const redoPerson = person('P3', 'Sin nombre', 0, -170);
    const redoLink = link({
      id: 'L2',
      kind: 'parent_child',
      source_person_id: 'P3',
      target_person_id: 'A',
    });
    api.quickCreatePerson.mockResolvedValueOnce({
      person: redoPerson,
      links: [redoLink],
      union: null,
      undo_token: 'tok-redo',
    });
    await command.redo();
    expect(command.personId).toBe('P3');
    expect(command.undoToken).toBe('tok-redo');
    state = useWorkspaceStore.getState();
    expect(state.persons['P3']).toBeDefined();
    expect(state.links['L2']).toBeDefined();
  });

  it('QuickCreateCommand rolls back optimistic state when the API fails', async () => {
    const root = person('A', 'Ana');
    seed([root]);
    api.quickCreatePerson.mockRejectedValueOnce(new Error('boom'));

    await expect(
      QuickCreateCommand.execute(TREE.id, {
        display_name: 'Sin nombre',
        position: { x: 0, y: 170 },
        relative_to_person_id: 'A',
        relation_kind: 'child',
      }),
    ).rejects.toThrow('boom');

    const state = useWorkspaceStore.getState();
    expect(Object.keys(state.persons)).toEqual(['A']);
    expect(Object.keys(state.links)).toHaveLength(0);
  });

  it('CreateLinkCommand optimistically links two people, supports undo and redo', async () => {
    seed([person('A', 'Ana'), person('B', 'Beto', 280, 0)]);
    const pending = deferred<{
      link: Link;
      union: Union | null;
      undo_token: string;
    }>();
    api.createLink.mockReturnValueOnce(pending.promise);

    const commandPromise = CreateLinkCommand.execute(TREE.id, {
      kind: 'partner',
      personId: 'A',
      otherPersonId: 'B',
    });
    expect(Object.values(useWorkspaceStore.getState().links)).toHaveLength(1);

    const createdLink = link({
      id: 'L-partner',
      kind: 'partner',
      source_person_id: 'A',
      target_person_id: 'B',
    });
    const createdUnion = union('U-partner', ['A', 'B'], []);
    pending.resolve({ link: createdLink, union: createdUnion, undo_token: 'tok-link' });
    const command = await commandPromise;

    expect(api.createLink).toHaveBeenCalledWith(TREE.id, {
      kind: 'partner',
      person_id: 'A',
      other_person_id: 'B',
    });
    let state = useWorkspaceStore.getState();
    expect(Object.keys(state.links)).toEqual(['L-partner']);
    expect(state.unions['U-partner']).toBeDefined();

    api.getSubgraph.mockResolvedValueOnce({
      tree: TREE,
      persons: [person('A', 'Ana'), person('B', 'Beto', 280, 0)],
      links: [],
      unions: [],
    });
    await command.undo();
    expect(api.undoOperation).toHaveBeenCalledWith(TREE.id, 'tok-link');
    expect(Object.keys(useWorkspaceStore.getState().links)).toHaveLength(0);

    const redoLink = link({
      id: 'L-partner-2',
      kind: 'partner',
      source_person_id: 'A',
      target_person_id: 'B',
    });
    api.createLink.mockResolvedValueOnce({
      link: redoLink,
      union: createdUnion,
      undo_token: 'tok-link-2',
    });
    await command.redo();
    state = useWorkspaceStore.getState();
    expect(state.links['L-partner-2']).toBeDefined();
    expect(command.undoToken).toBe('tok-link-2');
  });

  it('CreateLinkCommand rolls back the optimistic link on API error', async () => {
    seed([person('A', 'Ana'), person('B', 'Beto', 280, 0)]);
    api.createLink.mockRejectedValueOnce(new Error('Ciclo ancestral'));

    await expect(
      CreateLinkCommand.execute(TREE.id, {
        kind: 'parent_child',
        personId: 'A',
        otherPersonId: 'B',
      }),
    ).rejects.toThrow('Ciclo ancestral');
    expect(Object.keys(useWorkspaceStore.getState().links)).toHaveLength(0);
  });

  it('UnlinkCommand removes the link optimistically and restores it on undo', async () => {
    const originalLink = link({
      id: 'L-ab',
      kind: 'parent_child',
      source_person_id: 'A',
      target_person_id: 'B',
      union_id: 'U-ab',
    });
    const originalUnion = union('U-ab', [], ['B']);
    seed([person('A', 'Ana'), person('B', 'Beto', 0, 170)], [originalLink], [originalUnion]);
    api.deleteLink.mockResolvedValueOnce({ deleted_link_id: 'L-ab', undo_token: 'tok-unlink' });
    const unlinkedGraph = {
      tree: TREE,
      persons: [person('A', 'Ana'), person('B', 'Beto', 0, 170)],
      links: [],
      unions: [],
    };
    const restoredGraph = {
      tree: TREE,
      persons: [person('A', 'Ana'), person('B', 'Beto', 0, 170)],
      links: [originalLink],
      unions: [originalUnion],
    };
    api.getSubgraph
      .mockResolvedValueOnce(unlinkedGraph)
      .mockResolvedValueOnce(restoredGraph)
      .mockResolvedValue(unlinkedGraph);

    const commandPromise = UnlinkCommand.execute(TREE.id, 'L-ab');
    expect(Object.keys(useWorkspaceStore.getState().links)).toHaveLength(0);
    const command = await commandPromise;
    expect(api.deleteLink).toHaveBeenCalledWith(TREE.id, 'L-ab');
    expect(Object.keys(useWorkspaceStore.getState().links)).toHaveLength(0);

    await command.undo();
    expect(api.undoOperation).toHaveBeenCalledWith(TREE.id, 'tok-unlink');
    let state = useWorkspaceStore.getState();
    expect(state.links['L-ab']).toBeDefined();
    expect(state.unions['U-ab']).toBeDefined();

    api.deleteLink.mockResolvedValueOnce({ deleted_link_id: 'L-ab', undo_token: 'tok-unlink-2' });
    await command.redo();
    expect(api.deleteLink).toHaveBeenLastCalledWith(TREE.id, 'L-ab');
    state = useWorkspaceStore.getState();
    expect(Object.keys(state.links)).toHaveLength(0);
    expect(command.undoToken).toBe('tok-unlink-2');
  });

  it('DeletePersonCommand removes the person + links optimistically and restores on undo', async () => {
    const a = person('A', 'Ana');
    const b = person('B', 'Beto', 0, 170);
    const ab = link({
      id: 'L-ab',
      kind: 'parent_child',
      source_person_id: 'A',
      target_person_id: 'B',
    });
    seed([a, b], [ab]);
    api.deletePerson.mockResolvedValueOnce({ deleted_person_id: 'A', undo_token: 'tok-del' });
    const deletedGraph = { tree: TREE, persons: [b], links: [], unions: [] };
    const restoredGraph = { tree: TREE, persons: [a, b], links: [ab], unions: [] };
    api.getSubgraph
      .mockResolvedValueOnce(deletedGraph)
      .mockResolvedValueOnce(restoredGraph)
      .mockResolvedValue(deletedGraph);

    const commandPromise = DeletePersonCommand.execute('A');
    expect(useWorkspaceStore.getState().persons['A']).toBeUndefined();
    expect(Object.keys(useWorkspaceStore.getState().links)).toHaveLength(0);
    const command = await commandPromise;
    expect(api.deletePerson).toHaveBeenCalledWith('A');

    await command.undo();
    expect(api.undoOperation).toHaveBeenCalledWith(TREE.id, 'tok-del');
    let state = useWorkspaceStore.getState();
    expect(state.persons['A']).toBeDefined();
    expect(state.links['L-ab']).toBeDefined();

    api.deletePerson.mockResolvedValueOnce({ deleted_person_id: 'A', undo_token: 'tok-del-2' });
    await command.redo();
    expect(api.deletePerson).toHaveBeenLastCalledWith('A');
    state = useWorkspaceStore.getState();
    expect(state.persons['A']).toBeUndefined();
    expect(command.undoToken).toBe('tok-del-2');
  });

  it('RenamePersonCommand commits optimistically, rolls back on error, and supports undo/redo', async () => {
    const a = person('A', 'Ana');
    seed([a]);
    api.updatePerson.mockResolvedValueOnce({
      person: { ...a, display_name: 'Elena' },
      undo_token: 'tok-rename',
    });

    const command = await RenamePersonCommand.execute('A', 'Elena');
    expect(command).not.toBeNull();
    expect(useWorkspaceStore.getState().persons['A']?.display_name).toBe('Elena');

    await command?.undo();
    expect(api.undoOperation).toHaveBeenCalledWith(TREE.id, 'tok-rename');
    expect(useWorkspaceStore.getState().persons['A']?.display_name).toBe('Ana');

    api.updatePerson.mockResolvedValueOnce({
      person: { ...a, display_name: 'Elena' },
      undo_token: 'tok-rename-2',
    });
    await command?.redo();
    expect(useWorkspaceStore.getState().persons['A']?.display_name).toBe('Elena');
    expect(command?.undoToken).toBe('tok-rename-2');

    api.updatePerson.mockRejectedValueOnce(new Error('offline'));
    await expect(RenamePersonCommand.execute('A', 'Otra')).rejects.toThrow('offline');
    expect(useWorkspaceStore.getState().persons['A']?.display_name).toBe('Elena');

    const unchanged = await RenamePersonCommand.execute('A', 'Elena');
    expect(unchanged).toBeNull();
  });
});
