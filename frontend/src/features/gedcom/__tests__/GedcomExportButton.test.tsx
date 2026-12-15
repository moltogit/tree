import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { toast } from 'sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { exportGedcom } from '@/shared/api/treeApi';
import { downloadGedcomFile } from '@/features/history';
import { GedcomExportButton } from '../GedcomExportButton';

vi.mock('@/shared/api/treeApi', () => ({
  exportGedcom: vi.fn(),
}));

vi.mock('@/features/history', () => ({
  downloadGedcomFile: vi.fn(),
}));

vi.mock('sonner', () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

const exportGedcomMock = vi.mocked(exportGedcom);
const downloadGedcomFileMock = vi.mocked(downloadGedcomFile);
const toastSuccessMock = vi.mocked(toast.success);

const TREE = {
  id: 'tree-1',
  name: 'Mi árbol',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

describe('GedcomExportButton', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useWorkspaceStore.getState().resetWorkspace();
    useWorkspaceStore.setState({ tree: TREE });
  });

  afterEach(() => {
    cleanup();
  });

  it('exports the tree directly from the header button and downloads the GEDCOM', async () => {
    const response = {
      filename: 'mi-arbol.ged',
      gedcom: '0 HEAD\n0 TRLR\n',
      version: '5.5.1' as const,
    };
    exportGedcomMock.mockResolvedValue(response);

    render(<GedcomExportButton />);
    const button = screen.getByTestId('export-gedcom-button');
    expect(button).toHaveTextContent('Exportar');

    fireEvent.click(button);

    await waitFor(() => {
      expect(exportGedcomMock).toHaveBeenCalledWith(TREE.id);
    });
    expect(downloadGedcomFileMock).toHaveBeenCalledWith(response);
    expect(toastSuccessMock).toHaveBeenCalledWith('GEDCOM exportado');
  });

  it('shows a retryable error when export fails', async () => {
    exportGedcomMock.mockRejectedValue(new Error('sin conexión'));

    render(<GedcomExportButton />);
    fireEvent.click(screen.getByTestId('export-gedcom-button'));

    await waitFor(() => {
      expect(toast.error).toHaveBeenCalledWith(
        'sin conexión',
        expect.objectContaining({ id: 'gedcom-export-button-error' }),
      );
    });
    expect(downloadGedcomFileMock).not.toHaveBeenCalled();
  });
});
