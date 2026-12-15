import { toast } from 'sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { getSubgraph, importGedcom } from '@/shared/api/treeApi';
import { handleGedcomDropFiles, importGedcomFile, isGedcomFile } from '../actions';

vi.mock('@/shared/api/treeApi', () => ({
  importGedcom: vi.fn(),
  getSubgraph: vi.fn(),
}));

vi.mock('sonner', () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

const importGedcomMock = vi.mocked(importGedcom);
const getSubgraphMock = vi.mocked(getSubgraph);
const toastSuccessMock = vi.mocked(toast.success);

const TREE = {
  id: 'tree-1',
  name: 'Mi árbol',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

const IMPORTED_PERSON = {
  id: 'person-imported',
  tree_id: TREE.id,
  display_name: 'Persona importada',
  gender: 'unknown' as const,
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

describe('GEDCOM import handlers', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useWorkspaceStore.getState().resetWorkspace();
    useWorkspaceStore.setState({ tree: TREE });
    importGedcomMock.mockResolvedValue({
      tree_id: TREE.id,
      imported_persons: 3,
      imported_unions: 1,
      snapshot_id: 'snap-before-import',
      warnings: [],
    });
    getSubgraphMock.mockResolvedValue({
      tree: TREE,
      persons: [IMPORTED_PERSON],
      unions: [],
      links: [],
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('detects .ged files by extension or mime type', () => {
    expect(isGedcomFile(new File(['0 HEAD'], 'familia.ged'))).toBe(true);
    expect(
      isGedcomFile(new File(['0 HEAD'], 'sin-extension', { type: 'text/x-gedcom' })),
    ).toBe(true);
    expect(isGedcomFile(new File(['x'], 'foto.png', { type: 'image/png' }))).toBe(false);
  });

  it('imports a .ged file with merge mode, toasts counts and refreshes the graph', async () => {
    const file = new File(['0 HEAD\n0 TRLR'], 'familia.ged', { type: 'text/x-gedcom' });

    const result = await importGedcomFile(file);

    expect(result).toBe(true);
    expect(importGedcomMock).toHaveBeenCalledWith(TREE.id, {
      gedcom: '0 HEAD\n0 TRLR',
      filename: 'familia.ged',
      mode: 'merge',
    });
    expect(toastSuccessMock).toHaveBeenCalledWith('Árbol importado: 3 personas, 1 uniones');
    expect(getSubgraphMock).toHaveBeenCalledWith(TREE.id);
    expect(useWorkspaceStore.getState().persons[IMPORTED_PERSON.id]).toBeDefined();
  });

  it('ignores non-GEDCOM files', async () => {
    const pdf = new File(['%PDF'], 'acta.pdf', { type: 'application/pdf' });

    expect(await importGedcomFile(pdf)).toBe(false);
    expect(handleGedcomDropFiles([pdf])).toBeNull();
    expect(importGedcomMock).not.toHaveBeenCalled();
  });

  it('handles dropped file lists through the shared helper', async () => {
    const file = new File(['0 HEAD\n0 TRLR'], 'drop.ged');
    const promise = handleGedcomDropFiles([file]);

    expect(promise).not.toBeNull();
    await promise;
    expect(importGedcomMock).toHaveBeenCalledWith(TREE.id, {
      gedcom: '0 HEAD\n0 TRLR',
      filename: 'drop.ged',
      mode: 'merge',
    });
  });
});
