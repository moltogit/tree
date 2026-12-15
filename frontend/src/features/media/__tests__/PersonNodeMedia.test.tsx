import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { MediaObject, SourceCitation } from '@/core/state/mediaStore';
import { useMediaStore } from '@/core/state/mediaStore';
import { useWorkspaceStore } from '@/core/state/workspaceStore';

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
  createMediaUpload: vi.fn(),
  completeMediaUpload: vi.fn(),
  createSourceCitation: vi.fn(),
  mediaContentUrl: (mediaId: string) => `/api/v1/media/${mediaId}/content`,
}));

vi.mock('@/shared/api/treeApi', () => api);

vi.mock('sonner', () => ({
  toast: { success: vi.fn(), error: vi.fn(), message: vi.fn() },
}));

import { CanvasPage } from '@/features/canvas';

const TREE = {
  id: 'tree-1',
  name: 'Mi árbol',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

const PERSON = {
  id: 'person-1',
  tree_id: TREE.id,
  display_name: 'Ana Pérez',
  gender: 'female' as const,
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
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}

describe('PersonNode media indicators', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useWorkspaceStore.getState().resetWorkspace();
    useMediaStore.getState().reset();
    if (typeof globalThis.ResizeObserver === 'undefined') {
      vi.stubGlobal('ResizeObserver', ResizeObserverMock);
    }
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it('renders the avatar from media store and a document indicator when sources exist', async () => {
    const avatar: MediaObject = {
      id: 'media-1',
      tree_id: TREE.id,
      person_id: PERSON.id,
      role: 'avatar',
      filename: 'foto.png',
      content_type: 'image/png',
      size_bytes: 4,
      created_at: '2026-01-01T00:00:00Z',
      content_url: '/api/v1/media/media-1/content',
    };
    const source: SourceCitation = {
      id: 'source-1',
      tree_id: TREE.id,
      person_id: PERSON.id,
      media_object_id: 'media-doc',
      title: 'acta.pdf',
      url: null,
      citation_text: null,
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    };
    useMediaStore.getState().upsertMedia(avatar);
    useMediaStore.getState().upsertSource(source);

    api.listTrees.mockResolvedValue({ trees: [TREE] });
    api.getSubgraph.mockResolvedValue({
      tree: TREE,
      persons: [PERSON],
      unions: [],
      links: [],
    });

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <CanvasPage />
      </QueryClientProvider>,
    );

    expect(await screen.findByTestId(`person-node-${PERSON.id}`)).toBeInTheDocument();
    const avatarImg = screen.getByTestId(`person-avatar-${PERSON.id}`);
    expect(avatarImg).toHaveAttribute('src', '/api/v1/media/media-1/content');
    expect(avatarImg).toHaveAttribute('alt', `Foto de ${PERSON.display_name}`);
    expect(screen.getByTestId(`person-doc-${PERSON.id}`)).toBeInTheDocument();
  });
});
