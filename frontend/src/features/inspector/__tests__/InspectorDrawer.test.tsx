import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { toast } from 'sonner';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Person } from '@/core/state/workspaceStore';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { ApiError } from '@/shared/api/http';
import { updatePerson } from '@/shared/api/treeApi';
import { InspectorDrawer } from '../InspectorDrawer';

vi.mock('@/shared/api/treeApi', () => ({
  updatePerson: vi.fn(),
}));

vi.mock('sonner', () => ({
  toast: { error: vi.fn() },
}));

const updatePersonMock = vi.mocked(updatePerson);

function makePerson(overrides: Partial<Person> = {}): Person {
  return {
    id: 'p1',
    tree_id: 't1',
    display_name: 'Ana Pérez',
    gender: 'female',
    birth_date: null,
    death_date: null,
    birth_place: null,
    death_place: null,
    notes: null,
    position: null,
    is_living: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    ...overrides,
  };
}

function openWith(person: Person) {
  useWorkspaceStore.setState({ persons: { [person.id]: person } });
  act(() => {
    useWorkspaceStore.getState().openInspector(person.id);
  });
}

describe('InspectorDrawer', () => {
  beforeEach(() => {
    useWorkspaceStore.getState().resetWorkspace();
    vi.clearAllMocks();
    updatePersonMock.mockImplementation((_personId, body) =>
      Promise.resolve({
        person: { ...makePerson(), ...body } as Person,
        undo_token: null,
      }),
    );
  });

  it('is closed by default and renders nothing without an inspected person', () => {
    render(<InspectorDrawer />);

    expect(useWorkspaceStore.getState().inspectorPersonId).toBeNull();
    expect(screen.queryByTestId('inspector-drawer')).not.toBeInTheDocument();
  });

  it('shows person details when opened and exposes optional fields with one click', () => {
    render(<InspectorDrawer />);
    openWith(makePerson());

    const drawer = screen.getByTestId('inspector-drawer');
    expect(drawer).toHaveAttribute('role', 'dialog');
    expect(drawer).toHaveAttribute('aria-label', 'Detalles de la persona');
    expect(screen.getByTestId('inspector-name')).toHaveValue('Ana Pérez');
    expect(screen.getByTestId('living-badge')).toHaveTextContent('Viva');
    expect(screen.getByLabelText('Género')).toHaveValue('female');

    expect(screen.getByTestId('toggle-more-details')).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(screen.getByTestId('toggle-more-details'));
    expect(screen.getByLabelText('Lugar de nacimiento')).toBeInTheDocument();
    expect(screen.getByLabelText('Lugar de fallecimiento')).toBeInTheDocument();
    expect(screen.getByLabelText('Notas')).toBeInTheDocument();

    expect(screen.queryByRole('button', { name: /guardar/i })).not.toBeInTheDocument();
  });

  it('autosaves the edited name after a debounce with a partial payload', async () => {
    render(<InspectorDrawer />);
    openWith(makePerson());

    fireEvent.change(screen.getByTestId('inspector-name'), {
      target: { value: 'Ana María' },
    });

    expect(useWorkspaceStore.getState().persons['p1']?.display_name).toBe('Ana María');
    expect(screen.getByTestId('autosave-status')).toHaveTextContent('Guardando…');
    expect(screen.getByTestId('autosave-status')).toHaveAttribute('data-state', 'saving');
    expect(updatePersonMock).not.toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: /guardar/i })).not.toBeInTheDocument();

    await waitFor(
      () => {
        expect(updatePersonMock).toHaveBeenCalledWith('p1', { display_name: 'Ana María' });
      },
      { timeout: 1500 },
    );

    await waitFor(() => {
      expect(screen.getByTestId('autosave-status')).toHaveTextContent('Guardado');
      expect(screen.getByTestId('autosave-status')).toHaveAttribute('data-state', 'saved');
    });
  });

  it('converts date text to FuzzyDate raw objects and empty text to null', async () => {
    render(<InspectorDrawer />);
    openWith(makePerson());

    fireEvent.change(screen.getByTestId('inspector-birth-date'), {
      target: { value: 'ABT 1905' },
    });

    expect(useWorkspaceStore.getState().persons['p1']?.birth_date).toEqual({ raw: 'ABT 1905' });

    await waitFor(
      () => {
        expect(updatePersonMock).toHaveBeenCalledWith('p1', {
          birth_date: { raw: 'ABT 1905' },
        });
      },
      { timeout: 1500 },
    );

    fireEvent.change(screen.getByTestId('inspector-birth-date'), {
      target: { value: '' },
    });

    await waitFor(
      () => {
        expect(updatePersonMock).toHaveBeenLastCalledWith('p1', { birth_date: null });
      },
      { timeout: 1500 },
    );
  });

  it('flushes pending changes when closed with the X button', () => {
    render(<InspectorDrawer />);
    openWith(makePerson());

    fireEvent.change(screen.getByTestId('inspector-name'), {
      target: { value: 'Ana Inmediata' },
    });
    fireEvent.click(screen.getByTestId('close-inspector'));

    expect(updatePersonMock).toHaveBeenCalledWith('p1', { display_name: 'Ana Inmediata' });
    expect(useWorkspaceStore.getState().inspectorPersonId).toBeNull();
    expect(screen.queryByTestId('inspector-drawer')).not.toBeInTheDocument();
  });

  it('closes with Escape and flushes pending changes on unmount', () => {
    const { unmount } = render(<InspectorDrawer />);
    openWith(makePerson());

    fireEvent.change(screen.getByTestId('inspector-name'), {
      target: { value: 'Ana Escape' },
    });
    fireEvent.keyDown(window, { key: 'Escape' });

    expect(updatePersonMock).toHaveBeenCalledWith('p1', { display_name: 'Ana Escape' });
    expect(screen.queryByTestId('inspector-drawer')).not.toBeInTheDocument();

    act(() => {
      useWorkspaceStore.getState().openInspector('p1');
    });
    fireEvent.change(screen.getByTestId('inspector-name'), {
      target: { value: 'Ana Unmount' },
    });
    unmount();

    expect(updatePersonMock).toHaveBeenCalledWith('p1', { display_name: 'Ana Unmount' });
  });

  it('shows an error state and a toast when the PATCH fails', async () => {
    updatePersonMock.mockRejectedValueOnce(
      new ApiError(400, 'Datos inválidos', { detail: 'La fecha no es válida' }),
    );
    render(<InspectorDrawer />);
    openWith(makePerson());

    fireEvent.change(screen.getByTestId('inspector-birth-date'), {
      target: { value: 'not-a-date' },
    });

    await waitFor(
      () => {
        expect(screen.getByTestId('autosave-status')).toHaveAttribute('data-state', 'error');
      },
      { timeout: 1500 },
    );
    expect(toast.error).toHaveBeenCalledWith('La fecha no es válida');
  });
});
