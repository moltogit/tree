import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore, type Person } from '@/core/state/workspaceStore';
import type { TimelineEvent } from '@/shared/api/treeApi';

const mocks = vi.hoisted(() => ({
  getTimeline: vi.fn(),
  getOrigins: vi.fn(),
  searchExternalConnector: vi.fn(),
  getKinship: vi.fn(),
  toast: Object.assign(vi.fn(), {
    error: vi.fn(),
    success: vi.fn(),
    info: vi.fn(),
  }),
}));

vi.mock('@/shared/api/treeApi', () => ({
  getTimeline: mocks.getTimeline,
  getOrigins: mocks.getOrigins,
  searchExternalConnector: mocks.searchExternalConnector,
  getKinship: mocks.getKinship,
}));

vi.mock('sonner', () => ({ toast: mocks.toast }));

import { ExternalSearchPanel } from '../ExternalSearchPanel';
import { KinshipPill } from '../KinshipPill';
import { OriginsView } from '../OriginsView';
import { TimelineView } from '../TimelineView';

const TREE = {
  id: 'tree-1',
  name: 'Mi árbol',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

function makePerson(id: string, name: string): Person {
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
    position: { x: 0, y: 0 },
    is_living: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  };
}

function seedWorkspace(persons: Person[] = []): void {
  useWorkspaceStore.getState().setGraph({
    tree: TREE,
    persons,
    unions: [],
    links: [],
  });
}

const EVENTS: TimelineEvent[] = [
  {
    id: 'evt-birth-ana',
    person_id: 'p-ana',
    person_name: 'Ana Pérez',
    type: 'birth',
    date_raw: '1930-05-04',
    year: 1930,
    place: 'Rosario',
    label: 'Nacimiento de Ana Pérez',
  },
  {
    id: 'evt-death-ana',
    person_id: 'p-ana',
    person_name: 'Ana Pérez',
    type: 'death',
    date_raw: '2001',
    year: 2001,
    place: null,
    label: 'Fallecimiento de Ana Pérez',
  },
];

describe('KinshipPill', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useWorkspaceStore.getState().resetWorkspace();
  });

  afterEach(() => {
    cleanup();
  });

  it('renders nothing without a highlight and shows relationship/description with close and Escape', async () => {
    const { rerender } = render(<KinshipPill />);
    expect(screen.queryByTestId('kinship-pill')).not.toBeInTheDocument();

    act(() => {
      useWorkspaceStore.getState().setKinshipHighlight({
        personAId: 'p1',
        personBId: 'p2',
        relationship: 'Prima hermana',
        description: 'Ana y Beto son primos hermanos.',
        degree: 4,
        pathPersonIds: ['p1', 'p2'],
        pathLinkIds: ['l1'],
      });
    });
    rerender(<KinshipPill />);

    const pill = screen.getByTestId('kinship-pill');
    expect(pill).toHaveAttribute('role', 'status');
    expect(screen.getByTestId('kinship-relationship')).toHaveTextContent('Prima hermana');
    expect(screen.getByTestId('kinship-description')).toHaveTextContent(
      'Ana y Beto son primos hermanos.',
    );
    expect(screen.getByTestId('kinship-degree')).toHaveTextContent('Grado 4');

    fireEvent.click(screen.getByTestId('close-kinship-pill'));
    await waitFor(() => {
      expect(screen.queryByTestId('kinship-pill')).not.toBeInTheDocument();
    });
    expect(useWorkspaceStore.getState().kinshipHighlight).toBeNull();

    act(() => {
      useWorkspaceStore.getState().setKinshipHighlight({
        personAId: 'p1',
        personBId: 'p2',
        relationship: 'Sin parentesco',
        description: 'No se encontró un vínculo entre ambas personas.',
        degree: null,
        pathPersonIds: [],
        pathLinkIds: [],
      });
    });
    expect(screen.getByTestId('kinship-pill')).toHaveTextContent('Sin parentesco');
    expect(screen.queryByTestId('kinship-degree')).not.toBeInTheDocument();

    fireEvent.keyDown(window, { key: 'Escape' });
    await waitFor(() => {
      expect(screen.queryByTestId('kinship-pill')).not.toBeInTheDocument();
    });
    expect(useWorkspaceStore.getState().kinshipHighlight).toBeNull();
  });
});

describe('TimelineView', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useWorkspaceStore.getState().resetWorkspace();
    seedWorkspace([makePerson('p-ana', 'Ana Pérez')]);
  });

  afterEach(() => {
    cleanup();
  });

  it('shows loading state while timeline is pending and calls getTimeline with signal', () => {
    mocks.getTimeline.mockReturnValue(new Promise(() => {}));
    render(<TimelineView />);

    expect(screen.getByTestId('timeline-loading')).toBeInTheDocument();
    expect(mocks.getTimeline).toHaveBeenCalledWith(TREE.id, expect.any(AbortSignal));
  });

  it('renders events in backend order with type markers and focuses a person in canvas', async () => {
    mocks.getTimeline.mockResolvedValue({ events: EVENTS });
    render(<TimelineView />);

    const items = await screen.findAllByTestId('timeline-event');
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveAttribute('data-event-type', 'birth');
    expect(items[1]).toHaveAttribute('data-event-type', 'death');
    expect(items[0]).toHaveTextContent('Nacimiento de Ana Pérez');
    expect(items[0]).toHaveTextContent('1930-05-04');
    expect(items[0]).toHaveTextContent('Rosario');
    expect(items[1]).toHaveTextContent('Fallecimiento de Ana Pérez');
    expect(screen.getByTestId('timeline-view')).toHaveTextContent('Línea de tiempo');

    fireEvent.click(screen.getByTestId('timeline-person-evt-birth-ana'));
    const state = useWorkspaceStore.getState();
    expect(state.activeView).toBe('canvas');
    expect(state.selectedPersonId).toBe('p-ana');
    expect(state.focusRequest?.personId).toBe('p-ana');
  });

  it('shows empty state when there are no events', async () => {
    mocks.getTimeline.mockResolvedValue({ events: [] });
    render(<TimelineView />);

    expect(await screen.findByTestId('timeline-empty')).toBeInTheDocument();
    expect(screen.queryByTestId('timeline-event')).not.toBeInTheDocument();
  });

  it('shows an error state and retries', async () => {
    mocks.getTimeline
      .mockRejectedValueOnce(new Error('Servicio caído'))
      .mockResolvedValueOnce({ events: [] });
    render(<TimelineView />);

    const error = await screen.findByTestId('timeline-error');
    expect(error).toHaveTextContent('Servicio caído');
    fireEvent.click(screen.getByTestId('timeline-retry'));

    expect(await screen.findByTestId('timeline-empty')).toBeInTheDocument();
    expect(mocks.getTimeline).toHaveBeenCalledTimes(2);
  });
});

describe('OriginsView', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useWorkspaceStore.getState().resetWorkspace();
    seedWorkspace([makePerson('p1', 'Ana Pérez'), makePerson('p2', 'Beto Pérez')]);
  });

  afterEach(() => {
    cleanup();
  });

  it('shows total, origin cards with proportional bars and person chips', async () => {
    mocks.getOrigins.mockResolvedValue({
      origins: [
        { place: 'Rosario', count: 3, person_ids: ['p1', 'p2'] },
        { place: 'Córdoba', count: 1, person_ids: ['p3'] },
      ],
      total_persons_with_place: 4,
    });
    render(<OriginsView />);

    const total = await screen.findByTestId('origins-total');
    expect(total).toHaveTextContent('4');
    const items = screen.getAllByTestId('origin-item');
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveAttribute('data-place', 'Rosario');
    expect(items[1]).toHaveAttribute('data-place', 'Córdoba');

    const bars = screen.getAllByTestId('origin-bar');
    expect(bars[0]).toHaveAttribute('data-width', '100');
    expect(bars[1]).toHaveAttribute('data-width', '33');
    expect(bars[0]?.style.width).toBe('100%');
    expect(bars[1]?.style.width).toBe('33%');

    expect(screen.getByTestId('origin-person-p1')).toHaveTextContent('Ana Pérez');
    fireEvent.click(screen.getByTestId('origin-person-p1'));
    const state = useWorkspaceStore.getState();
    expect(state.activeView).toBe('canvas');
    expect(state.focusRequest?.personId).toBe('p1');
  });

  it('shows loading and empty states', async () => {
    mocks.getOrigins.mockReturnValue(new Promise(() => {}));
    const { unmount } = render(<OriginsView />);
    expect(screen.getByTestId('origins-loading')).toBeInTheDocument();
    expect(mocks.getOrigins).toHaveBeenCalledWith(TREE.id, expect.any(AbortSignal));
    unmount();

    mocks.getOrigins.mockResolvedValue({ origins: [], total_persons_with_place: 0 });
    render(<OriginsView />);
    expect(await screen.findByTestId('origins-empty')).toBeInTheDocument();
    expect(screen.getByTestId('origins-total')).toHaveTextContent('0');
  });

  it('shows error state and retries', async () => {
    mocks.getOrigins
      .mockRejectedValueOnce(new Error('Sin datos'))
      .mockResolvedValueOnce({ origins: [], total_persons_with_place: 0 });
    render(<OriginsView />);

    const error = await screen.findByTestId('origins-error');
    expect(error).toHaveTextContent('Sin datos');
    fireEvent.click(screen.getByTestId('origins-retry'));
    expect(await screen.findByTestId('origins-empty')).toBeInTheDocument();
    expect(mocks.getOrigins).toHaveBeenCalledTimes(2);
  });
});

describe('ExternalSearchPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useWorkspaceStore.getState().resetWorkspace();
    seedWorkspace();
  });

  afterEach(() => {
    cleanup();
  });

  it('searches external connector on demand and renders results, warnings and score', async () => {
    mocks.searchExternalConnector.mockResolvedValue({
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
          score: 0.92,
          source_url: 'https://example.test/ana',
        },
      ],
      warnings: ['Registro parcial'],
    });
    render(<ExternalSearchPanel />);

    expect(mocks.searchExternalConnector).not.toHaveBeenCalled();
    fireEvent.change(screen.getByTestId('external-search-input'), {
      target: { value: 'Ana' },
    });
    fireEvent.click(screen.getByTestId('external-search-button'));

    const result = await screen.findByTestId('external-result');
    expect(result).toHaveAttribute('data-external-id', 'ext-1');
    expect(result).toHaveTextContent('Ana Externa');
    expect(result).toHaveTextContent('Nac. 1900');
    expect(result).toHaveTextContent('sandbox');
    expect(result).toHaveTextContent('92%');
    expect(screen.getByTestId('external-search-warnings')).toHaveTextContent('Registro parcial');
    expect(mocks.searchExternalConnector).toHaveBeenCalledWith(
      TREE.id,
      { query: 'Ana', provider: 'sandbox' },
      expect.any(AbortSignal),
    );
  });

  it('shows empty and error states for external search', async () => {
    mocks.searchExternalConnector.mockResolvedValueOnce({
      provider: 'sandbox',
      query: 'Nadie',
      results: [],
      warnings: [],
    });
    render(<ExternalSearchPanel />);
    fireEvent.change(screen.getByTestId('external-search-input'), {
      target: { value: 'Nadie' },
    });
    fireEvent.click(screen.getByTestId('external-search-button'));
    expect(await screen.findByTestId('external-search-empty')).toBeInTheDocument();

    mocks.searchExternalConnector.mockRejectedValueOnce(new Error('Proveedor caído'));
    fireEvent.change(screen.getByTestId('external-search-input'), {
      target: { value: 'Error' },
    });
    fireEvent.click(screen.getByTestId('external-search-button'));
    const error = await screen.findByTestId('external-search-error');
    expect(error).toHaveTextContent('Proveedor caído');
    expect(mocks.toast.error).toHaveBeenCalled();
  });
});
