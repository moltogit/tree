import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore, type Person } from '@/core/state/workspaceStore';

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
  getKinship: vi.fn(),
}));

vi.mock('@/shared/api/treeApi', () => api);

vi.mock('@xyflow/react', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@xyflow/react')>();
  return { ...actual, MiniMap: () => null };
});

import { bootstrapWorkspace } from './actions';
import { resetCanvasHistory } from './history';
import { clearRenderedPositions } from './layout';
import { CanvasPage } from './CanvasPage';

const TREE = {
  id: 'tree-1',
  name: 'Mi árbol',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

const ROOT: Person = {
  id: 'person-root',
  tree_id: TREE.id,
  display_name: 'Sin nombre',
  gender: 'unknown',
  birth_date: null,
  death_date: null,
  birth_place: null,
  death_place: null,
  notes: null,
  position: { x: 0, y: 0 },
  is_living: true,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

class ResizeObserverMock {
  observe(): void {
    // no-op in jsdom
  }
  unobserve(): void {
    // no-op in jsdom
  }
  disconnect(): void {
    // no-op in jsdom
  }
}

function renderCanvas() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <CanvasPage />
    </QueryClientProvider>,
  );
}

describe('CanvasPage bootstrap + onboarding', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useWorkspaceStore.getState().resetWorkspace();
    resetCanvasHistory();
    clearRenderedPositions();
    if (typeof globalThis.ResizeObserver === 'undefined') {
      vi.stubGlobal('ResizeObserver', ResizeObserverMock);
    }
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it('reuses the first tree when one exists', async () => {
    api.listTrees.mockResolvedValue({ trees: [TREE] });
    api.getSubgraph.mockResolvedValue({
      tree: TREE,
      persons: [ROOT],
      links: [],
      unions: [],
    });

    const result = await bootstrapWorkspace();
    expect(api.listTrees).toHaveBeenCalledTimes(1);
    expect(api.createTree).not.toHaveBeenCalled();
    expect(api.getSubgraph).toHaveBeenCalledWith(TREE.id);
    expect(result.tree.id).toBe(TREE.id);
  });

  it('creates a default tree when none exist and loads its subgraph', async () => {
    api.listTrees.mockResolvedValue({ trees: [] });
    api.createTree.mockResolvedValue({ tree: TREE, root_person: ROOT });
    api.getSubgraph.mockResolvedValue({
      tree: TREE,
      persons: [ROOT],
      links: [],
      unions: [],
    });

    const result = await bootstrapWorkspace();
    expect(api.createTree).toHaveBeenCalledWith();
    expect(api.getSubgraph).toHaveBeenCalledWith(TREE.id);
    expect(result.persons).toHaveLength(1);
  });

  it('mounts the canvas with zero-config onboarding and focuses the root name input', async () => {
    api.listTrees.mockResolvedValue({ trees: [] });
    api.createTree.mockResolvedValue({ tree: TREE, root_person: ROOT });
    api.getSubgraph.mockResolvedValue({
      tree: TREE,
      persons: [ROOT],
      links: [],
      unions: [],
    });

    renderCanvas();

    expect(screen.getByTestId('canvas-page')).toBeInTheDocument();

    const rootCard = await screen.findByTestId('root-card');
    expect(rootCard).toBeInTheDocument();
    expect(screen.getByTestId(`person-node-${ROOT.id}`)).toHaveAttribute(
      'data-person-name',
      'Sin nombre',
    );

    await waitFor(() => {
      expect(screen.getByPlaceholderText('Empezá acá — escribí un nombre')).toHaveFocus();
    });

    expect(useWorkspaceStore.getState().persons[ROOT.id]).toBeDefined();
    expect(useWorkspaceStore.getState().editingPersonId).toBe(ROOT.id);
    expect(screen.getByTestId(`handle-top-${ROOT.id}`)).toBeInTheDocument();
    expect(screen.getByTestId(`handle-bottom-${ROOT.id}`)).toBeInTheDocument();
    expect(screen.getByTestId(`handle-left-${ROOT.id}`)).toBeInTheDocument();
    expect(screen.getByTestId(`handle-right-${ROOT.id}`)).toBeInTheDocument();
  });

  it('renames the root inline with Enter and persists via PATCH updatePerson', async () => {
    api.listTrees.mockResolvedValue({ trees: [TREE] });
    api.getSubgraph.mockResolvedValue({
      tree: TREE,
      persons: [ROOT],
      links: [],
      unions: [],
    });
    api.updatePerson.mockResolvedValue({
      person: { ...ROOT, display_name: 'María' },
      undo_token: 'tok-rename',
    });

    renderCanvas();

    const input = await screen.findByPlaceholderText('Empezá acá — escribí un nombre');
    await waitFor(() => expect(input).toHaveFocus());
    fireEvent.change(input, { target: { value: 'María' } });
    fireEvent.keyDown(input, { key: 'Enter' });

    await waitFor(() => {
      expect(api.updatePerson).toHaveBeenCalledWith(ROOT.id, { display_name: 'María' });
    });
    expect(useWorkspaceStore.getState().persons[ROOT.id]?.display_name).toBe('María');
    expect(useWorkspaceStore.getState().editingPersonId).toBeNull();
  });

  it('creates a child from the contextual toolbar and starts editing it', async () => {
    api.listTrees.mockResolvedValue({ trees: [TREE] });
    api.getSubgraph.mockResolvedValue({
      tree: TREE,
      persons: [ROOT],
      links: [],
      unions: [],
    });
    const child = {
      ...ROOT,
      id: 'person-child',
      position: { x: 0, y: 170 },
    };
    api.quickCreatePerson.mockResolvedValue({
      person: child,
      links: [
        {
          id: 'link-child',
          tree_id: TREE.id,
          kind: 'parent_child',
          source_person_id: ROOT.id,
          target_person_id: child.id,
          union_id: null,
        },
      ],
      union: null,
      undo_token: 'tok-child',
    });

    renderCanvas();
    await screen.findByTestId('root-card');

    fireEvent.click(screen.getByTestId(`person-node-${ROOT.id}`));
    const addChild = await screen.findByTestId('add-child');
    fireEvent.click(addChild);

    await waitFor(() => {
      expect(api.quickCreatePerson).toHaveBeenCalledWith(
        TREE.id,
        expect.objectContaining({
          display_name: 'Sin nombre',
          relative_to_person_id: ROOT.id,
          relation_kind: 'child',
        }),
      );
    });
    expect(await screen.findByTestId(`person-node-${child.id}`)).toBeInTheDocument();
    expect(useWorkspaceStore.getState().editingPersonId).toBe(child.id);
  });

  it('maps the Tab shortcut to creating a partner and prevents default focus movement', async () => {
    api.listTrees.mockResolvedValue({ trees: [TREE] });
    api.getSubgraph.mockResolvedValue({
      tree: TREE,
      persons: [ROOT],
      links: [],
      unions: [],
    });
    const partner = { ...ROOT, id: 'person-partner', position: { x: 280, y: 0 } };
    api.quickCreatePerson.mockResolvedValue({
      person: partner,
      links: [
        {
          id: 'link-partner',
          tree_id: TREE.id,
          kind: 'partner',
          source_person_id: ROOT.id,
          target_person_id: partner.id,
          union_id: 'union-1',
        },
      ],
      union: {
        id: 'union-1',
        tree_id: TREE.id,
        partners: [ROOT.id, partner.id],
        children: [],
        created_at: '2026-01-01T00:00:00Z',
        updated_at: '2026-01-01T00:00:00Z',
      },
      undo_token: 'tok-partner',
    });

    renderCanvas();
    await screen.findByTestId('root-card');
    fireEvent.keyDown(window, { key: 'Escape' });
    fireEvent.click(screen.getByTestId(`person-node-${ROOT.id}`));

    const tabEvent = new KeyboardEvent('keydown', {
      key: 'Tab',
      bubbles: true,
      cancelable: true,
    });
    window.dispatchEvent(tabEvent);

    await waitFor(() => {
      expect(api.quickCreatePerson).toHaveBeenCalledWith(
        TREE.id,
        expect.objectContaining({
          relative_to_person_id: ROOT.id,
          relation_kind: 'partner',
        }),
      );
    });
    expect(tabEvent.defaultPrevented).toBe(true);
    expect(await screen.findByTestId(`person-node-${partner.id}`)).toBeInTheDocument();
  });

  it('highlights the exact kinship path on Shift+Click and clears it with Escape/close', async () => {
    const persons: Person[] = [
      { ...ROOT, id: 'person-a', display_name: 'Ana', position: { x: 0, y: 0 } },
      { ...ROOT, id: 'person-b', display_name: 'Beto', position: { x: 0, y: 180 } },
      { ...ROOT, id: 'person-c', display_name: 'Carla', position: { x: 0, y: 360 } },
      { ...ROOT, id: 'person-d', display_name: 'Dora', position: { x: 240, y: 0 } },
    ];
    const links = [
      {
        id: 'link-ab',
        tree_id: TREE.id,
        kind: 'parent_child' as const,
        source_person_id: 'person-a',
        target_person_id: 'person-b',
        union_id: null,
      },
      {
        id: 'link-bc',
        tree_id: TREE.id,
        kind: 'parent_child' as const,
        source_person_id: 'person-b',
        target_person_id: 'person-c',
        union_id: null,
      },
    ];
    api.listTrees.mockResolvedValue({ trees: [TREE] });
    api.getSubgraph.mockResolvedValue({
      tree: TREE,
      persons,
      links,
      unions: [],
    });
    api.getKinship.mockResolvedValue({
      person_a_id: 'person-a',
      person_b_id: 'person-c',
      related: true,
      relationship: 'Nieta',
      description: 'Carla es nieta de Ana por vía de Beto.',
      degree: 2,
      path_person_ids: ['person-a', 'person-b', 'person-c'],
      path_link_ids: ['link-ab', 'link-bc'],
    });

    renderCanvas();
    const ana = await screen.findByTestId('person-node-person-a');
    const carla = screen.getByTestId('person-node-person-c');

    fireEvent.click(ana, { shiftKey: true });
    await waitFor(() => {
      expect(useWorkspaceStore.getState().kinshipStartPersonId).toBe('person-a');
    });
    expect(ana).toHaveAttribute('data-kinship-start', 'true');
    expect(useWorkspaceStore.getState().selectedPersonId).toBeNull();
    expect(api.getKinship).not.toHaveBeenCalled();

    fireEvent.click(carla, { shiftKey: true });
    await waitFor(() => {
      expect(api.getKinship).toHaveBeenCalledWith(
        TREE.id,
        'person-a',
        'person-c',
        expect.any(AbortSignal),
      );
    });

    const pill = await screen.findByTestId('kinship-pill');
    expect(pill).toHaveAttribute('role', 'status');
    expect(screen.getByTestId('kinship-relationship')).toHaveTextContent('Nieta');
    expect(screen.getByTestId('kinship-description')).toHaveTextContent(
      'Carla es nieta de Ana por vía de Beto.',
    );
    expect(screen.getByTestId('kinship-degree')).toHaveTextContent('Grado 2');
    expect(useWorkspaceStore.getState().kinshipStartPersonId).toBeNull();
    expect(screen.getByTestId('person-node-person-a')).toHaveAttribute(
      'data-kinship-highlight',
      'true',
    );
    expect(screen.getByTestId('person-node-person-b')).toHaveAttribute(
      'data-kinship-highlight',
      'true',
    );
    expect(screen.getByTestId('person-node-person-c')).toHaveAttribute(
      'data-kinship-highlight',
      'true',
    );
    expect(screen.getByTestId('person-node-person-d')).not.toHaveAttribute(
      'data-kinship-highlight',
    );

    fireEvent.keyDown(window, { key: 'Escape' });
    await waitFor(() => {
      expect(screen.queryByTestId('kinship-pill')).not.toBeInTheDocument();
    });
    expect(useWorkspaceStore.getState().kinshipHighlight).toBeNull();
    expect(screen.getByTestId('person-node-person-a')).not.toHaveAttribute(
      'data-kinship-highlight',
    );

    fireEvent.click(ana, { shiftKey: true });
    fireEvent.click(carla, { shiftKey: true });
    await screen.findByTestId('kinship-pill');
    fireEvent.click(screen.getByTestId('close-kinship-pill'));
    await waitFor(() => {
      expect(screen.queryByTestId('kinship-pill')).not.toBeInTheDocument();
    });
    expect(useWorkspaceStore.getState().kinshipHighlight).toBeNull();
  });

  it('clears the armed kinship start when Shift+Clicking the same person again', async () => {
    api.listTrees.mockResolvedValue({ trees: [TREE] });
    api.getSubgraph.mockResolvedValue({
      tree: TREE,
      persons: [ROOT],
      links: [],
      unions: [],
    });

    renderCanvas();
    const rootNode = await screen.findByTestId(`person-node-${ROOT.id}`);
    fireEvent.click(rootNode, { shiftKey: true });
    await waitFor(() => {
      expect(useWorkspaceStore.getState().kinshipStartPersonId).toBe(ROOT.id);
    });
    expect(rootNode).toHaveAttribute('data-kinship-start', 'true');

    fireEvent.click(rootNode, { shiftKey: true });
    await waitFor(() => {
      expect(useWorkspaceStore.getState().kinshipStartPersonId).toBeNull();
    });
    expect(rootNode).not.toHaveAttribute('data-kinship-start');
    expect(screen.queryByTestId('kinship-pill')).not.toBeInTheDocument();
    expect(api.getKinship).not.toHaveBeenCalled();
  });
});
