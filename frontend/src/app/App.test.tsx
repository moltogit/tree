import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from './App';

const TREE = {
  id: 'tree-1',
  name: 'Mi árbol',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

const ROOT_PERSON = {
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

function jsonResponse(body: unknown): Response {
  return {
    ok: true,
    status: 200,
    json: async () => body,
  } as Response;
}

function stubFetchWithBackend() {
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const url = typeof input === 'string' ? input : input.toString();
    if (url === '/api/v1/health') {
      return Promise.resolve(
        jsonResponse({ status: 'ok', service: 'tree-api', version: '0.1.0' }),
      );
    }
    if (url === '/api/v1/trees') {
      return Promise.resolve(jsonResponse({ trees: [TREE] }));
    }
    if (url === '/api/v1/trees/tree-1/subgraph') {
      return Promise.resolve(
        jsonResponse({ tree: TREE, persons: [ROOT_PERSON], unions: [], links: [] }),
      );
    }
    if (url === '/api/v1/trees/tree-1/media') {
      return Promise.resolve(jsonResponse({ media: [] }));
    }
    if (url === '/api/v1/trees/tree-1/sources') {
      return Promise.resolve(jsonResponse({ sources: [] }));
    }
    if (url === '/api/v1/trees/tree-1/snapshots') {
      return Promise.resolve(jsonResponse({ snapshots: [] }));
    }
    if (url.startsWith('/api/v1/trees/tree-1/resolution/candidates')) {
      return Promise.resolve(jsonResponse({ candidates: [] }));
    }
    return Promise.reject(new Error(`Unexpected request: ${url}`));
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

describe('App', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('renders the shell with the focused root card and API health ok', async () => {
    if (typeof globalThis.ResizeObserver === 'undefined') {
      vi.stubGlobal('ResizeObserver', ResizeObserverMock);
    }
    const fetchMock = stubFetchWithBackend();

    render(<App />);

    expect(screen.getByTestId('app-shell')).toBeInTheDocument();
    expect(await screen.findByTestId('root-card')).toBeInTheDocument();
    expect(
      await screen.findByPlaceholderText('Empezá acá — escribí un nombre'),
    ).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByTestId('api-health')).toHaveTextContent('ok');
    });

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/health',
      expect.objectContaining({ method: 'GET' }),
    );
    expect(screen.queryByRole('button', { name: /guardar/i })).not.toBeInTheDocument();
    expect(screen.queryByTestId('inspector-drawer')).not.toBeInTheDocument();
  });

  it('shows a discreet offline state when the health check fails', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('network down')));

    render(<App />);

    expect(screen.getByTestId('app-shell')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByTestId('api-health')).toHaveTextContent('offline');
    });
    await waitFor(() => {
      expect(screen.getByTestId('canvas-error')).toBeInTheDocument();
    });
  });

  it('keeps the canvas loading while health is pending', () => {
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => {})));

    render(<App />);

    expect(screen.getByTestId('app-shell')).toBeInTheDocument();
    expect(screen.getByTestId('canvas-loading')).toBeInTheDocument();
    expect(screen.getByTestId('api-health')).toHaveTextContent('...');
  });
});
