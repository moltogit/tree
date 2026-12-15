import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Person } from '@/core/state/workspaceStore';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { CommandPalette } from '../CommandPalette';

class ResizeObserverMock {
  observe() {}
  unobserve() {}
  disconnect() {}
}

function makePerson(id: string, displayName: string, overrides: Partial<Person> = {}): Person {
  return {
    id,
    tree_id: 't1',
    display_name: displayName,
    gender: 'unknown',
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

function openWithKeyboard() {
  fireEvent.keyDown(window, { key: 'k', ctrlKey: true });
}

describe('CommandPalette', () => {
  beforeEach(() => {
    useWorkspaceStore.getState().resetWorkspace();
    useWorkspaceStore.setState({
      persons: {
        p1: makePerson('p1', 'Ana Pérez', { birth_date: { raw: '1900' } }),
        p2: makePerson('p2', 'Bruno Díaz'),
        p3: makePerson('p3', 'Carla Gómez'),
      },
    });
    vi.stubGlobal('ResizeObserver', ResizeObserverMock);
    Element.prototype.scrollIntoView = vi.fn();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('starts closed and opens with Ctrl+K focusing the input', () => {
    render(<CommandPalette />);

    expect(screen.queryByTestId('command-palette')).not.toBeInTheDocument();

    openWithKeyboard();

    expect(screen.getByTestId('command-palette')).toBeInTheDocument();
    expect(screen.getByTestId('command-palette-input')).toHaveAttribute(
      'placeholder',
      'Buscar persona…',
    );
    expect(screen.getByTestId('command-palette-input')).toHaveFocus();
  });

  it('opens from the search button and closes with Escape or Cmd+K', () => {
    render(<CommandPalette />);

    fireEvent.click(screen.getByTestId('open-command-palette'));
    expect(screen.getByTestId('command-palette')).toBeInTheDocument();

    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByTestId('command-palette')).not.toBeInTheDocument();

    fireEvent.keyDown(window, { key: 'k', metaKey: true });
    expect(screen.getByTestId('command-palette')).toBeInTheDocument();

    fireEvent.keyDown(window, { key: 'k', metaKey: true });
    expect(screen.queryByTestId('command-palette')).not.toBeInTheDocument();
  });

  it('lists all persons sorted by name and filters as the user types', async () => {
    render(<CommandPalette />);
    openWithKeyboard();

    const items = screen.getAllByRole('option');
    expect(items.map((item) => item.getAttribute('data-testid'))).toEqual([
      'command-person-p1',
      'command-person-p2',
      'command-person-p3',
    ]);

    fireEvent.change(screen.getByTestId('command-palette-input'), {
      target: { value: 'bru' },
    });

    await waitFor(() => {
      expect(screen.getByTestId('command-person-p2')).toBeInTheDocument();
      expect(screen.queryByTestId('command-person-p1')).not.toBeInTheDocument();
      expect(screen.queryByTestId('command-person-p3')).not.toBeInTheDocument();
    });

    fireEvent.change(screen.getByTestId('command-palette-input'), {
      target: { value: 'zzz' },
    });

    await waitFor(() => {
      expect(screen.getByTestId('command-empty')).toHaveTextContent(
        'No se encontraron personas.',
      );
    });
  });

  it('selects a person with keyboard Enter, closes and requests focus', async () => {
    render(<CommandPalette />);
    openWithKeyboard();

    const input = screen.getByTestId('command-palette-input');
    fireEvent.change(input, { target: { value: 'carla' } });

    await waitFor(() => {
      expect(screen.getByTestId('command-person-p3')).toBeInTheDocument();
    });

    fireEvent.keyDown(input, { key: 'Enter' });

    expect(screen.queryByTestId('command-palette')).not.toBeInTheDocument();
    expect(useWorkspaceStore.getState().selectedPersonId).toBe('p3');
    expect(useWorkspaceStore.getState().focusRequest?.personId).toBe('p3');
    expect(useWorkspaceStore.getState().focusRequest?.nonce).toBeGreaterThan(0);
  });

  it('navigates with arrow keys and selects with Enter', () => {
    render(<CommandPalette />);
    openWithKeyboard();

    const input = screen.getByTestId('command-palette-input');
    fireEvent.keyDown(input, { key: 'ArrowDown' });
    fireEvent.keyDown(input, { key: 'Enter' });

    expect(useWorkspaceStore.getState().selectedPersonId).toBe('p2');
    expect(useWorkspaceStore.getState().focusRequest?.personId).toBe('p2');
    expect(screen.queryByTestId('command-palette')).not.toBeInTheDocument();
  });

  it('selects a person by clicking an item', () => {
    render(<CommandPalette />);
    openWithKeyboard();

    fireEvent.click(screen.getByTestId('command-person-p1'));

    expect(screen.queryByTestId('command-palette')).not.toBeInTheDocument();
    expect(useWorkspaceStore.getState().selectedPersonId).toBe('p1');
    expect(useWorkspaceStore.getState().focusRequest?.personId).toBe('p1');
  });
});
