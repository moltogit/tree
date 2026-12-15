import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { toast } from 'sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore, type Person } from '@/core/state/workspaceStore';
import {
  createSnapshot,
  getSubgraph,
  listSnapshots,
  restoreSnapshot,
  type Snapshot,
} from '@/shared/api/treeApi';
import { HistoryDrawer } from '../HistoryDrawer';

vi.mock('@/shared/api/treeApi', () => ({
  listSnapshots: vi.fn(),
  createSnapshot: vi.fn(),
  restoreSnapshot: vi.fn(),
  getSubgraph: vi.fn(),
  exportGedcom: vi.fn(),
}));

vi.mock('sonner', () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

const listSnapshotsMock = vi.mocked(listSnapshots);
const createSnapshotMock = vi.mocked(createSnapshot);
const restoreSnapshotMock = vi.mocked(restoreSnapshot);
const getSubgraphMock = vi.mocked(getSubgraph);
const toastSuccessMock = vi.mocked(toast.success);

const TREE = {
  id: 'tree-1',
  name: 'Mi árbol',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

const PERSON: Person = {
  id: 'person-1',
  tree_id: TREE.id,
  display_name: 'Ana',
  gender: 'female',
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

const SNAPSHOT_OLD: Snapshot = {
  id: 'snap-old',
  tree_id: TREE.id,
  label: 'Antes de importar',
  reason: 'gedcom_import',
  created_at: '2026-01-02T10:30:00Z',
  person_count: 4,
  union_count: 2,
};

const SNAPSHOT_MANUAL: Snapshot = {
  id: 'snap-manual',
  tree_id: TREE.id,
  label: 'Manual',
  reason: 'snapshot manual',
  created_at: '2026-01-03T12:00:00Z',
  person_count: 5,
  union_count: 2,
};

describe('HistoryDrawer', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useWorkspaceStore.getState().resetWorkspace();
    useWorkspaceStore.setState({ tree: TREE });
    listSnapshotsMock.mockResolvedValue({ snapshots: [SNAPSHOT_MANUAL, SNAPSHOT_OLD] });
    restoreSnapshotMock.mockResolvedValue({
      snapshot_id: SNAPSHOT_OLD.id,
      restored_at: '2026-01-04T00:00:00Z',
      backup_snapshot_id: null,
    });
    getSubgraphMock.mockResolvedValue({
      tree: TREE,
      persons: [PERSON],
      unions: [],
      links: [],
    });
    createSnapshotMock.mockResolvedValue(SNAPSHOT_MANUAL);
  });

  afterEach(() => {
    cleanup();
  });

  it('opens closed by default, lists snapshots and restores one with graph refresh', async () => {
    render(<HistoryDrawer />);

    expect(screen.queryByTestId('history-drawer')).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId('history-button'));

    const drawer = await screen.findByTestId('history-drawer');
    expect(drawer).toHaveAttribute('role', 'dialog');
    expect(drawer).toHaveAttribute('aria-label', 'Historial de versiones');

    const oldItem = await screen.findByTestId(`snapshot-item-${SNAPSHOT_OLD.id}`);
    expect(oldItem).toHaveTextContent('Antes de importar');
    expect(oldItem).toHaveTextContent('4 personas / 2 uniones');

    fireEvent.click(screen.getByTestId(`restore-snapshot-${SNAPSHOT_OLD.id}`));

    await waitFor(() => {
      expect(restoreSnapshotMock).toHaveBeenCalledWith(TREE.id, SNAPSHOT_OLD.id);
    });
    await waitFor(() => {
      expect(getSubgraphMock).toHaveBeenCalledWith(TREE.id);
    });
    await waitFor(() => {
      expect(useWorkspaceStore.getState().persons[PERSON.id]).toBeDefined();
    });
    expect(toastSuccessMock).toHaveBeenCalledWith('Snapshot restaurado');
    await waitFor(() => {
      expect(listSnapshotsMock).toHaveBeenCalledTimes(2);
    });

    fireEvent.click(screen.getByTestId('close-history'));
    expect(screen.queryByTestId('history-drawer')).not.toBeInTheDocument();
  });

  it('creates a manual snapshot and refreshes the list', async () => {
    render(<HistoryDrawer />);
    fireEvent.click(screen.getByTestId('history-button'));
    await screen.findByTestId(`snapshot-item-${SNAPSHOT_OLD.id}`);

    fireEvent.click(screen.getByTestId('create-snapshot-button'));

    await waitFor(() => {
      expect(createSnapshotMock).toHaveBeenCalledWith(TREE.id, {
        label: 'Manual',
        reason: 'snapshot manual',
      });
    });
    expect(toastSuccessMock).toHaveBeenCalledWith('Snapshot creado');
    await waitFor(() => {
      expect(listSnapshotsMock).toHaveBeenCalledTimes(2);
    });
  });

  it('shows an empty state when the tree has no snapshots', async () => {
    listSnapshotsMock.mockResolvedValue({ snapshots: [] });
    render(<HistoryDrawer />);
    fireEvent.click(screen.getByTestId('history-button'));

    expect(await screen.findByTestId('history-empty')).toBeInTheDocument();
    expect(screen.getByTestId('create-snapshot-button')).toBeInTheDocument();
  });
});
