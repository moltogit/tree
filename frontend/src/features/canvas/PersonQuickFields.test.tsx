import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore, type Person } from '@/core/state/workspaceStore';

const api = vi.hoisted(() => ({
  createTree: vi.fn(),
  getSubgraph: vi.fn(),
  listTrees: vi.fn(),
  updatePerson: vi.fn(),
  quickCreatePerson: vi.fn(),
  deletePerson: vi.fn(),
  createLink: vi.fn(),
  deleteLink: vi.fn(),
  undoOperation: vi.fn(),
  getKinship: vi.fn(),
}));

vi.mock('@/shared/api/treeApi', () => api);

import { PersonQuickFields } from './PersonQuickFields';

const PERSON: Person = {
  id: 'person-1',
  tree_id: 'tree-1',
  display_name: 'Ana',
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

function QuickFieldsHarness() {
  const person = useWorkspaceStore((state) => state.persons[PERSON.id]);
  return person ? <PersonQuickFields person={person} /> : null;
}

describe('PersonQuickFields', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useWorkspaceStore.getState().resetWorkspace();
    useWorkspaceStore.getState().upsertPerson({ ...PERSON });
    api.updatePerson.mockImplementation(
      async (_id: string, changes: Partial<Person>) => {
        const current = useWorkspaceStore.getState().persons[PERSON.id] ?? PERSON;
        return {
          person: { ...current, ...changes },
          undo_token: 'tok',
        };
      },
    );
  });

  afterEach(() => {
    cleanup();
  });

  it('shows gender icons unselected by default and selects with one click', async () => {
    render(<QuickFieldsHarness />);

    const male = screen.getByTestId('gender-male-person-1');
    const female = screen.getByTestId('gender-female-person-1');
    expect(male).toHaveAttribute('aria-pressed', 'false');
    expect(female).toHaveAttribute('aria-pressed', 'false');

    fireEvent.click(female);

    await waitFor(() => {
      expect(api.updatePerson).toHaveBeenCalledWith('person-1', { gender: 'female' });
    });
    expect(useWorkspaceStore.getState().persons['person-1']?.gender).toBe('female');
    expect(screen.getByTestId('gender-female-person-1')).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    expect(screen.getByTestId('gender-male-person-1')).toHaveAttribute(
      'aria-pressed',
      'false',
    );

    fireEvent.click(male);
    await waitFor(() => {
      expect(api.updatePerson).toHaveBeenCalledWith('person-1', { gender: 'male' });
    });
    expect(screen.getByTestId('gender-male-person-1')).toHaveAttribute(
      'aria-pressed',
      'true',
    );
  });

  it('shows birth and death dates empty and allows editing them inline on click', async () => {
    render(<QuickFieldsHarness />);

    const birthButton = screen.getByTestId('birth-date-button-person-1');
    expect(birthButton).toHaveTextContent('Nacimiento');
    fireEvent.click(birthButton);

    const birthInput = screen.getByTestId('birth-date-input-person-1');
    fireEvent.change(birthInput, { target: { value: 'ABT 1905' } });
    fireEvent.keyDown(birthInput, { key: 'Enter' });

    await waitFor(() => {
      expect(api.updatePerson).toHaveBeenCalledWith('person-1', {
        birth_date: { raw: 'ABT 1905' },
      });
    });
    await waitFor(() => {
      expect(screen.queryByTestId('birth-date-input-person-1')).not.toBeInTheDocument();
    });
    expect(useWorkspaceStore.getState().persons['person-1']?.birth_date?.raw).toBe('ABT 1905');

    const deathButton = screen.getByTestId('death-date-button-person-1');
    expect(deathButton).toHaveTextContent('Fallecimiento');
    fireEvent.click(deathButton);
    const deathInput = screen.getByTestId('death-date-input-person-1');
    fireEvent.change(deathInput, { target: { value: '1980-05-12' } });
    fireEvent.keyDown(deathInput, { key: 'Enter' });

    await waitFor(() => {
      expect(api.updatePerson).toHaveBeenCalledWith('person-1', {
        death_date: { raw: '1980-05-12' },
      });
    });
    expect(useWorkspaceStore.getState().persons['person-1']?.death_date?.raw).toBe(
      '1980-05-12',
    );
  });

  it('rolls back the optimistic edit when the API rejects', async () => {
    api.updatePerson.mockRejectedValueOnce(new Error('network down'));
    render(<QuickFieldsHarness />);

    fireEvent.click(screen.getByTestId('gender-female-person-1'));

    await waitFor(() => {
      expect(api.updatePerson).toHaveBeenCalled();
    });
    await waitFor(() => {
      expect(useWorkspaceStore.getState().persons['person-1']?.gender).toBe('unknown');
    });
    expect(screen.getByTestId('gender-female-person-1')).toHaveAttribute(
      'aria-pressed',
      'false',
    );
  });
});
