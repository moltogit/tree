import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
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
    if (url === '/api/v1/trees/tree-1/analytics/timeline') {
      return Promise.resolve(
        jsonResponse({
          events: [
            {
              id: 'evt-1',
              person_id: ROOT_PERSON.id,
              person_name: 'Sin nombre',
              type: 'birth',
              date_raw: '1900',
              year: 1900,
              place: 'Rosario',
              label: 'Nacimiento de Sin nombre',
            },
          ],
        }),
      );
    }
    if (url === '/api/v1/trees/tree-1/analytics/origins') {
      return Promise.resolve(
        jsonResponse({
          origins: [{ place: 'Rosario', count: 2, person_ids: [ROOT_PERSON.id] }],
          total_persons_with_place: 2,
        }),
      );
    }
    if (url.startsWith('/api/v1/trees/tree-1/connectors/external/search')) {
      return Promise.resolve(
        jsonResponse({
          provider: 'sandbox',
          query: 'Ana',
          results: [
            {
              external_id: 'ext-1',
              provider: 'sandbox',
              display_name: 'Ana Externa',
              gender: 'female',
              birth_date: { raw: '1900' },
              death_date: null,
              birth_place: 'Rosario',
              death_place: null,
              score: 0.9,
              source_url: null,
            },
          ],
          warnings: [],
        }),
      );
    }
    if (url.startsWith('/api/v1/trees/tree-1/analytics/kinship')) {
      return Promise.resolve(
        jsonResponse({
          person_a_id: ROOT_PERSON.id,
          person_b_id: ROOT_PERSON.id,
          related: false,
          relationship: 'Sin parentesco',
          description: 'No hay vínculo.',
          degree: null,
          path_person_ids: [],
          path_link_ids: [],
        }),
      );
    }
    return Promise.reject(new Error(`Unexpected request: ${url}`));
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

describe('App', () => {
  beforeEach(() => {
    useWorkspaceStore.getState().resetWorkspace();
  });

  afterEach(() => {
    useWorkspaceStore.getState().resetWorkspace();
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

  it('switches between canvas, timeline and origins with one click and restores the canvas with fresh data', async () => {
    if (typeof globalThis.ResizeObserver === 'undefined') {
      vi.stubGlobal('ResizeObserver', ResizeObserverMock);
    }
    const fetchMock = stubFetchWithBackend();
    render(<App />);

    expect(await screen.findByTestId('root-card')).toBeInTheDocument();
    expect(screen.getByTestId('view-switcher')).toBeInTheDocument();
    expect(screen.getByTestId('view-canvas')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByTestId('view-timeline')).toHaveAttribute('aria-pressed', 'false');
    expect(screen.getByTestId('view-origins')).toHaveAttribute('aria-pressed', 'false');

    fireEvent.click(screen.getByTestId('view-timeline'));
    expect(screen.queryByTestId('canvas-page')).not.toBeInTheDocument();
    expect(await screen.findByTestId('timeline-view')).toBeInTheDocument();
    expect(screen.getByTestId('view-timeline')).toHaveAttribute('aria-pressed', 'true');
    const timelineEvent = await screen.findByTestId('timeline-event');
    expect(timelineEvent).toHaveAttribute('data-event-type', 'birth');
    expect(timelineEvent).toHaveTextContent('Nacimiento de Sin nombre');

    fireEvent.click(screen.getByTestId('view-origins'));
    expect(await screen.findByTestId('origins-view')).toBeInTheDocument();
    expect(screen.queryByTestId('timeline-view')).not.toBeInTheDocument();
    expect(await screen.findByTestId('origins-total')).toHaveTextContent('2');
    expect(screen.getByTestId('origin-item')).toHaveAttribute('data-place', 'Rosario');

    fireEvent.change(screen.getByTestId('external-search-input'), {
      target: { value: 'Ana' },
    });
    fireEvent.click(screen.getByTestId('external-search-button'));
    const externalResult = await screen.findByTestId('external-result');
    expect(externalResult).toHaveTextContent('Ana Externa');

    fireEvent.click(screen.getByTestId('view-canvas'));
    expect(screen.getByTestId('view-canvas')).toHaveAttribute('aria-pressed', 'true');
    expect(await screen.findByTestId('root-card')).toBeInTheDocument();
    expect(screen.getByTestId('canvas-page')).toBeInTheDocument();
    expect(screen.queryByTestId('timeline-view')).not.toBeInTheDocument();
    expect(screen.queryByTestId('origins-view')).not.toBeInTheDocument();

    const subgraphCalls = fetchMock.mock.calls.filter(([input]) =>
      String(input).endsWith('/api/v1/trees/tree-1/subgraph'),
    );
    expect(subgraphCalls.length).toBeGreaterThanOrEqual(2);
  });

  it('keeps people added on the canvas after switching to Timeline and back', async () => {
    if (typeof globalThis.ResizeObserver === 'undefined') {
      vi.stubGlobal('ResizeObserver', ResizeObserverMock);
    }
    const extraPerson = {
      ...ROOT_PERSON,
      id: 'person-extra',
      display_name: 'Carlos',
      gender: 'male' as const,
      position: { x: 280, y: 0 },
    };
    let subgraphCalls = 0;
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/v1/health') {
        return Promise.resolve(
          jsonResponse({ status: 'ok', service: 'tree-api', version: '1.0.0' }),
        );
      }
      if (url === '/api/v1/trees') {
        return Promise.resolve(jsonResponse({ trees: [TREE] }));
      }
      if (url === '/api/v1/trees/tree-1/subgraph') {
        subgraphCalls += 1;
        const persons = subgraphCalls === 1 ? [ROOT_PERSON] : [ROOT_PERSON, extraPerson];
        return Promise.resolve(jsonResponse({ tree: TREE, persons, unions: [], links: [] }));
      }
      if (url === '/api/v1/trees/tree-1/media') {
        return Promise.resolve(jsonResponse({ media: [] }));
      }
      if (url === '/api/v1/trees/tree-1/sources') {
        return Promise.resolve(jsonResponse({ sources: [] }));
      }
      if (url.startsWith('/api/v1/trees/tree-1/resolution/candidates')) {
        return Promise.resolve(jsonResponse({ candidates: [] }));
      }
      if (url === '/api/v1/trees/tree-1/analytics/timeline') {
        return Promise.resolve(jsonResponse({ events: [] }));
      }
      return Promise.resolve(jsonResponse({}));
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<App />);
    await screen.findByTestId('root-card');
    act(() => {
      useWorkspaceStore.getState().upsertPerson(extraPerson);
    });
    expect(await screen.findByText('Carlos')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('view-timeline'));
    expect(await screen.findByTestId('timeline-view')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('view-canvas'));

    await screen.findByTestId('root-card');
    expect(await screen.findByText('Carlos')).toBeInTheDocument();
    expect(subgraphCalls).toBeGreaterThanOrEqual(2);
  });
});
