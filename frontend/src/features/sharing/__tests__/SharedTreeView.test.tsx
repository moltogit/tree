import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/shared/api/http';
import { getSharedTree, type SharedTreeResponse } from '@/shared/api/treeApi';
import { SharedTreeView } from '../SharedTreeView';

vi.mock('@/shared/api/treeApi', () => ({
  getSharedTree: vi.fn(),
}));

const getSharedTreeMock = vi.mocked(getSharedTree);

const TREE = {
  id: 'tree-1',
  name: 'Familia García',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

const BASE_PERSON = {
  tree_id: TREE.id,
  gender: 'unknown' as const,
  death_date: null,
  birth_place: null,
  death_place: null,
  notes: null,
  position: null,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

function makeSharedTree(): SharedTreeResponse {
  return {
    tree: TREE,
    role: 'viewer',
    policy: { redact_living: true },
    redacted_person_ids: ['p-living'],
    unions: [],
    links: [
      {
        id: 'link-1',
        tree_id: TREE.id,
        kind: 'parent_child',
        source_person_id: 'p-dead',
        target_person_id: 'p-living',
        union_id: null,
      },
    ],
    persons: [
      {
        ...BASE_PERSON,
        id: 'p-living',
        display_name: 'Ana Viva',
        is_living: true,
        // Even if the backend accidentally included fields, redaction must hide them.
        birth_date: { raw: '1985' },
        notes: 'Nota privada que no debe verse',
      },
      {
        ...BASE_PERSON,
        id: 'p-dead',
        display_name: 'Carlos Fallecido',
        is_living: false,
        birth_date: { raw: '1900' },
        death_date: { raw: '1970' },
        birth_place: 'Rosario',
        notes: 'Fue carpintero',
      },
    ],
  };
}

describe('SharedTreeView', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it('renders a clean read-only tree, hides redacted data and shows deceased details', async () => {
    getSharedTreeMock.mockResolvedValue(makeSharedTree());

    render(<SharedTreeView token="token-123" />);

    const livingCard = await screen.findByTestId('shared-person-p-living');
    expect(livingCard).toHaveAttribute('data-person-name', 'Ana Viva');
    expect(screen.getByText('Ana Viva')).toBeInTheDocument();
    expect(livingCard).toHaveTextContent('Viva');
    expect(livingCard).toHaveTextContent('Datos privados');
    expect(screen.queryByText(/1985/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Nota privada/)).not.toBeInTheDocument();

    const deadCard = screen.getByTestId('shared-person-p-dead');
    expect(deadCard).toHaveTextContent('Carlos Fallecido');
    expect(deadCard).toHaveTextContent('Fallecida');
    expect(deadCard).toHaveTextContent('1900');
    expect(deadCard).toHaveTextContent('1970');
    expect(deadCard).toHaveTextContent('Rosario');
    expect(deadCard).toHaveTextContent('Fue carpintero');

    expect(screen.getByTestId('shared-role-badge')).toHaveTextContent('Solo lectura');
    expect(screen.getByTestId('shared-redaction-badge')).toHaveTextContent(
      'Datos de personas vivas ocultos',
    );
    expect(screen.queryByRole('button', { name: /eliminar/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /editar/i })).not.toBeInTheDocument();
    expect(screen.queryByTestId('inspector-drawer')).not.toBeInTheDocument();
  });

  it('shows a clear error state for an invalid or revoked token', async () => {
    getSharedTreeMock.mockRejectedValueOnce(
      new ApiError(404, 'Not found', { detail: 'Share link not found' }),
    );

    render(<SharedTreeView token="bad-token" />);

    const error = await screen.findByTestId('shared-tree-error');
    expect(error).toHaveAttribute('role', 'alert');
    expect(error).toHaveTextContent(/no es válido, expiró o fue revocado/i);
  });
});
