import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore, type Person } from '@/core/state/workspaceStore';
import { resetCanvasHistory, canvasHistory } from '@/features/canvas/history';

const mocks = vi.hoisted(() => ({
  listResolutionCandidates: vi.fn(),
  mergePersons: vi.fn(),
  getSubgraph: vi.fn(),
  undoOperation: vi.fn(),
  toast: Object.assign(vi.fn(), {
    success: vi.fn(),
    error: vi.fn(),
    info: vi.fn(),
  }),
}));

vi.mock('@/shared/api/treeApi', () => ({
  listResolutionCandidates: mocks.listResolutionCandidates,
  mergePersons: mocks.mergePersons,
  getSubgraph: mocks.getSubgraph,
  undoOperation: mocks.undoOperation,
}));
vi.mock('sonner', () => ({ toast: mocks.toast }));

import type {
  MergeCandidate,
  MergePersonsResponse,
} from '@/shared/api/treeApi';
import { DedupBadge } from '../DedupBadge';
import { MergePersonsCommand } from '../commands';

const TREE = {
  id: 'tree-1',
  name: 'Mi árbol',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

function person(id: string, name: string, x = 0): Person {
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
    position: { x, y: 0 },
    is_living: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  };
}

const ANA_A = person('p1', 'Ana Pérez', 0);
const ANA_B = person('p2', 'Ana Perez', 280);
const ANA_MERGED = { ...ANA_A, display_name: 'Ana Pérez' };

const CANDIDATE: MergeCandidate = {
  id: 'cand-1',
  score: 0.87,
  reasons: ['name_similarity', 'unknown_reason'],
  confidence: 'high',
  person_a: ANA_A,
  person_b: ANA_B,
};

const MERGE_RESPONSE: MergePersonsResponse = {
  primary_person: ANA_MERGED,
  secondary_person_id: ANA_B.id,
  snapshot_id: 'snap-1',
  undo_token: 'tok-merge',
  moved_links: 2,
  dry_run: false,
};

function seedWorkspace(): void {
  useWorkspaceStore.getState().setGraph({
    tree: TREE,
    persons: [ANA_A, ANA_B],
    unions: [],
    links: [],
  });
}

function mergedGraph() {
  return {
    tree: TREE,
    persons: [ANA_MERGED],
    unions: [],
    links: [],
  };
}

function restoredGraph() {
  return {
    tree: TREE,
    persons: [ANA_A, ANA_B],
    unions: [],
    links: [],
  };
}

describe('DedupBadge', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useWorkspaceStore.getState().resetWorkspace();
    resetCanvasHistory();
    seedWorkspace();
    mocks.undoOperation.mockResolvedValue({
      undone: true,
      action: 'merge_persons',
      tree_id: TREE.id,
    });
  });

  afterEach(() => {
    cleanup();
  });

  it('shows the badge/panel with candidate details and closes with button and Escape', async () => {
    mocks.listResolutionCandidates.mockResolvedValue({
      candidates: [CANDIDATE],
    });

    render(<DedupBadge />);

    const badge = await screen.findByTestId('dedup-badge');
    expect(badge).toHaveTextContent('1 duplicado probable');
    expect(mocks.listResolutionCandidates).toHaveBeenCalledWith(TREE.id, {
      threshold: 0.75,
      limit: 20,
    });

    fireEvent.click(badge);
    expect(screen.getByTestId('dedup-panel')).toBeInTheDocument();
    const candidateCard = screen.getByTestId('dedup-candidate-cand-1');
    expect(candidateCard).toHaveTextContent('Ana Pérez');
    expect(candidateCard).toHaveTextContent('Ana Perez');
    expect(candidateCard).toHaveTextContent('87%');
    expect(candidateCard).toHaveTextContent('Confianza alta');
    expect(candidateCard).toHaveTextContent('Nombre similar');
    expect(candidateCard).toHaveTextContent('unknown reason');

    const mergeButton = screen.getByTestId('merge-candidate-cand-1');
    expect(mergeButton).toHaveTextContent('Fusionar en 1 clic');
    expect(mergeButton).toHaveAttribute(
      'aria-label',
      'Fusionar Ana Pérez con Ana Perez',
    );

    fireEvent.click(screen.getByTestId('close-dedup-panel'));
    expect(screen.queryByTestId('dedup-panel')).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId('dedup-badge'));
    expect(screen.getByTestId('dedup-panel')).toBeInTheDocument();
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByTestId('dedup-panel')).not.toBeInTheDocument();
  });

  it('is silently hidden when there are no candidates or the candidates call fails', async () => {
    mocks.listResolutionCandidates.mockResolvedValueOnce({ candidates: [] });
    render(<DedupBadge />);
    await waitFor(() => {
      expect(mocks.listResolutionCandidates).toHaveBeenCalledTimes(1);
    });
    expect(screen.queryByTestId('dedup-badge')).not.toBeInTheDocument();

    cleanup();
    mocks.listResolutionCandidates.mockRejectedValueOnce(new Error('backend down'));
    render(<DedupBadge />);
    await waitFor(() => {
      expect(mocks.listResolutionCandidates).toHaveBeenCalledTimes(2);
    });
    expect(screen.queryByTestId('dedup-badge')).not.toBeInTheDocument();
    expect(mocks.toast.error).not.toHaveBeenCalled();
  });

  it('merges in one click, refreshes the graph/candidates and supports toast Undo', async () => {
    mocks.listResolutionCandidates
      .mockResolvedValueOnce({ candidates: [CANDIDATE] })
      .mockResolvedValue({ candidates: [] });
    let resolveMerge!: (response: MergePersonsResponse) => void;
    mocks.mergePersons.mockReturnValueOnce(
      new Promise<MergePersonsResponse>((resolve) => {
        resolveMerge = resolve;
      }),
    );
    mocks.getSubgraph
      .mockResolvedValueOnce(mergedGraph())
      .mockResolvedValueOnce(restoredGraph());

    render(<DedupBadge />);
    fireEvent.click(await screen.findByTestId('dedup-badge'));

    const mergeButton = screen.getByTestId('merge-candidate-cand-1');
    fireEvent.click(mergeButton);
    await waitFor(() => {
      expect(mergeButton).toBeDisabled();
    });
    expect(mocks.mergePersons).toHaveBeenCalledWith(TREE.id, {
      primary_person_id: ANA_A.id,
      secondary_person_id: ANA_B.id,
    });

    await act(async () => {
      resolveMerge(MERGE_RESPONSE);
    });

    await waitFor(() => {
      expect(mocks.getSubgraph).toHaveBeenCalledWith(TREE.id);
    });
    await waitFor(() => {
      const state = useWorkspaceStore.getState();
      expect(state.persons[ANA_A.id]?.display_name).toBe('Ana Pérez');
      expect(state.persons[ANA_B.id]).toBeUndefined();
    });
    expect(canvasHistory.getSnapshot().canUndo).toBe(true);
    await waitFor(() => {
      expect(mocks.listResolutionCandidates.mock.calls.length).toBeGreaterThanOrEqual(2);
    });

    const mergeToastCall = mocks.toast.success.mock.calls.find(
      (call: unknown[]) => call[0] === 'Perfiles fusionados',
    );
    expect(mergeToastCall).toBeDefined();
    const toastOptions = mergeToastCall?.[1] as
      | { action?: { label: string; onClick: () => void } }
      | undefined;
    expect(toastOptions?.action?.label).toBe('Deshacer');

    await act(async () => {
      toastOptions?.action?.onClick();
    });
    await waitFor(() => {
      expect(mocks.undoOperation).toHaveBeenCalledWith(TREE.id, 'tok-merge');
    });
    await waitFor(() => {
      expect(mocks.getSubgraph).toHaveBeenCalledTimes(2);
    });
    await waitFor(() => {
      expect(useWorkspaceStore.getState().persons[ANA_B.id]).toBeDefined();
    });
    expect(mocks.toast.success).toHaveBeenCalledWith('Fusión deshecha');
    expect(canvasHistory.getSnapshot().canRedo).toBe(true);
  });
});

describe('MergePersonsCommand', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useWorkspaceStore.getState().resetWorkspace();
    resetCanvasHistory();
    seedWorkspace();
  });

  afterEach(() => {
    cleanup();
  });

  it('executes merge, undoes with undo_token and redoes updating the token', async () => {
    mocks.mergePersons.mockResolvedValueOnce(MERGE_RESPONSE);
    mocks.getSubgraph.mockResolvedValueOnce(mergedGraph());

    const command = await MergePersonsCommand.execute(
      TREE.id,
      ANA_A.id,
      ANA_B.id,
    );
    expect(mocks.mergePersons).toHaveBeenCalledWith(TREE.id, {
      primary_person_id: ANA_A.id,
      secondary_person_id: ANA_B.id,
    });
    expect(mocks.getSubgraph).toHaveBeenCalledWith(TREE.id);
    expect(command.undoToken).toBe('tok-merge');
    expect(useWorkspaceStore.getState().persons[ANA_B.id]).toBeUndefined();

    mocks.undoOperation.mockResolvedValueOnce({
      undone: true,
      action: 'merge_persons',
      tree_id: TREE.id,
    });
    mocks.getSubgraph.mockResolvedValueOnce(restoredGraph());
    await command.undo();
    expect(mocks.undoOperation).toHaveBeenCalledWith(TREE.id, 'tok-merge');
    expect(useWorkspaceStore.getState().persons[ANA_B.id]).toBeDefined();

    mocks.mergePersons.mockResolvedValueOnce({
      ...MERGE_RESPONSE,
      undo_token: 'tok-merge-2',
    });
    mocks.getSubgraph.mockResolvedValueOnce(mergedGraph());
    await command.redo();
    expect(mocks.mergePersons).toHaveBeenLastCalledWith(TREE.id, {
      primary_person_id: ANA_A.id,
      secondary_person_id: ANA_B.id,
    });
    expect(command.undoToken).toBe('tok-merge-2');
    expect(useWorkspaceStore.getState().persons[ANA_B.id]).toBeUndefined();
  });
});
