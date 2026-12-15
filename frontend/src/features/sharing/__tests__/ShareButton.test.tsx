import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { toast } from 'sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { createShareLink, type CreateShareLinkRequest, type ShareLink } from '@/shared/api/treeApi';
import { ShareButton } from '../ShareButton';

vi.mock('@/shared/api/treeApi', () => ({
  createShareLink: vi.fn(),
}));

vi.mock('sonner', () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

const createShareLinkMock = vi.mocked(createShareLink);
const toastSuccessMock = vi.mocked(toast.success);

const TREE = {
  id: 'tree-1',
  name: 'Mi árbol',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

function makeShare(body: CreateShareLinkRequest = {}): ShareLink {
  const role = body.role ?? 'viewer';
  const redact = body.redact_living ?? true;
  const suffix = `${role}-${redact ? 'redacted' : 'open'}`;
  return {
    id: `share-${suffix}`,
    tree_id: TREE.id,
    role,
    redact_living: redact,
    token: `token-${suffix}`,
    url: `http://localhost:5173/share/token-${suffix}`,
    created_at: '2026-01-01T00:00:00Z',
    expires_at: null,
    revoked_at: null,
  };
}

describe('ShareButton', () => {
  const writeText = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    useWorkspaceStore.getState().resetWorkspace();
    useWorkspaceStore.setState({ tree: TREE });
    writeText.mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    });
    createShareLinkMock.mockImplementation((_treeId, body = {}) =>
      Promise.resolve({ share: makeShare(body) }),
    );
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('creates a safe default link in one click, copies it and opens the compact popover', async () => {
    render(<ShareButton />);

    fireEvent.click(screen.getByTestId('share-button'));

    await waitFor(() => {
      expect(createShareLinkMock).toHaveBeenCalledWith(TREE.id, {
        role: 'viewer',
        redact_living: true,
      });
    });
    const popover = await screen.findByTestId('share-popover');
    expect(popover).toBeInTheDocument();
    expect(await screen.findByTestId('share-url-input')).toHaveValue(
      'http://localhost:5173/share/token-viewer-redacted',
    );
    expect(writeText).toHaveBeenCalledWith('http://localhost:5173/share/token-viewer-redacted');
    expect(toastSuccessMock).toHaveBeenCalledWith('Enlace copiado');
    expect(screen.getByTestId('share-redact-living')).toBeChecked();
    expect(screen.getByTestId('share-role-viewer')).toHaveAttribute('aria-pressed', 'true');
  });

  it('creates a new link automatically when toggling role and privacy', async () => {
    render(<ShareButton />);
    fireEvent.click(screen.getByTestId('share-button'));
    await waitFor(() => {
      expect(screen.getByTestId('share-url-input')).toHaveValue(
        'http://localhost:5173/share/token-viewer-redacted',
      );
    });

    fireEvent.click(screen.getByTestId('share-role-editor'));

    await waitFor(() => {
      expect(createShareLinkMock).toHaveBeenLastCalledWith(TREE.id, {
        role: 'editor',
        redact_living: true,
      });
    });
    await waitFor(() => {
      expect(screen.getByTestId('share-url-input')).toHaveValue(
        'http://localhost:5173/share/token-editor-redacted',
      );
    });

    fireEvent.click(screen.getByTestId('share-redact-living'));

    await waitFor(() => {
      expect(createShareLinkMock).toHaveBeenLastCalledWith(TREE.id, {
        role: 'editor',
        redact_living: false,
      });
    });
    await waitFor(() => {
      expect(screen.getByTestId('share-url-input')).toHaveValue(
        'http://localhost:5173/share/token-editor-open',
      );
    });
    expect(screen.getByTestId('share-redact-living')).not.toBeChecked();
  });

  it('closes with Escape and the close button, and stays disabled without a tree', async () => {
    render(<ShareButton />);
    fireEvent.click(screen.getByTestId('share-button'));
    expect(await screen.findByTestId('share-popover')).toBeInTheDocument();

    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByTestId('share-popover')).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId('share-button'));
    expect(await screen.findByTestId('share-popover')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('close-share-popover'));
    expect(screen.queryByTestId('share-popover')).not.toBeInTheDocument();

    cleanup();
    useWorkspaceStore.getState().resetWorkspace();
    render(<ShareButton />);
    expect(screen.getByTestId('share-button')).toBeDisabled();
  });
});
