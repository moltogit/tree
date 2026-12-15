import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore, type Person } from '@/core/state/workspaceStore';

const mocks = vi.hoisted(() => ({
  streamAiQuery: vi.fn(),
  toast: Object.assign(vi.fn(), {
    error: vi.fn(),
    success: vi.fn(),
    info: vi.fn(),
  }),
}));

vi.mock('@/shared/api/treeApi', () => ({
  streamAiQuery: mocks.streamAiQuery,
}));
vi.mock('sonner', () => ({ toast: mocks.toast }));

import type { AiDonePayload, AiQueryHandlers } from '@/shared/api/treeApi';
import { AiChatButton } from '../AiChatButton';
import { AiChatDrawer } from '../AiChatDrawer';

const TREE = {
  id: 'tree-1',
  name: 'Mi árbol',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

function person(id: string, name: string): Person {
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

function seedWorkspace(): void {
  useWorkspaceStore.getState().setGraph({
    tree: TREE,
    persons: [person('p-ana', 'Ana Pérez')],
    unions: [],
    links: [],
  });
}

describe('AiChatButton + AiChatDrawer', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useWorkspaceStore.getState().resetWorkspace();
    seedWorkspace();
  });

  afterEach(() => {
    cleanup();
  });

  it('renders the header button and opens/closes the drawer with button and Escape', () => {
    const onToggle = vi.fn();
    const onClose = vi.fn();
    const { rerender } = render(
      <>
        <AiChatButton open={false} onToggle={onToggle} />
        <AiChatDrawer open={false} onClose={onClose} />
      </>,
    );

    const button = screen.getByTestId('ai-chat-button');
    expect(button).toHaveAttribute('aria-label', 'Preguntar al árbol');
    expect(button).toHaveTextContent('Preguntar');
    expect(screen.queryByTestId('ai-chat-drawer')).not.toBeInTheDocument();
    fireEvent.click(button);
    expect(onToggle).toHaveBeenCalledTimes(1);

    rerender(
      <>
        <AiChatButton open onToggle={onToggle} />
        <AiChatDrawer open onClose={onClose} />
      </>,
    );
    expect(screen.getByTestId('ai-chat-drawer')).toBeInTheDocument();
    expect(screen.getByTestId('ai-chat-drawer')).toHaveAttribute(
      'aria-label',
      'Asistente del árbol',
    );
    expect(screen.getByTestId('ai-chat-empty')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('close-ai-chat'));
    expect(onClose).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it('sends with Enter, renders incremental tokens, deduplicated citation chips and focuses a person', async () => {
    let handlers: AiQueryHandlers | undefined;
    let resolveStream!: (payload: AiDonePayload) => void;
    mocks.streamAiQuery.mockImplementationOnce(
      (_treeId: string, _body: unknown, nextHandlers: AiQueryHandlers) => {
        handlers = nextHandlers;
        return new Promise<AiDonePayload>((resolve) => {
          resolveStream = resolve;
        });
      },
    );

    render(<AiChatDrawer open onClose={vi.fn()} />);
    const input = screen.getByTestId('ai-chat-input');
    expect(input).toHaveAttribute('placeholder', 'Preguntá al árbol…');
    fireEvent.change(input, { target: { value: '¿Cuándo nació Ana?' } });
    fireEvent.keyDown(input, { key: 'Enter' });

    await waitFor(() => {
      expect(mocks.streamAiQuery).toHaveBeenCalledTimes(1);
    });
    expect(mocks.streamAiQuery.mock.calls[0]?.[0]).toBe(TREE.id);
    expect(mocks.streamAiQuery.mock.calls[0]?.[1]).toEqual({
      question: '¿Cuándo nació Ana?',
    });
    expect(mocks.streamAiQuery.mock.calls[0]?.[3]).toBeInstanceOf(AbortSignal);
    expect(screen.getByTestId('ai-chat-send')).toBeDisabled();

    await act(async () => {
      handlers?.onToken?.('Ana ');
    });
    await waitFor(() => {
      expect(screen.getByTestId('ai-chat-answer')).toHaveTextContent('Ana');
    });

    await act(async () => {
      handlers?.onToken?.('nació en 1900.');
      handlers?.onCitation?.({
        person_id: 'p-ana',
        source_id: null,
        label: 'Ana Pérez',
      });
      handlers?.onCitation?.({
        person_id: 'p-ana',
        source_id: null,
        label: 'Ana Pérez',
      });
      handlers?.onCitation?.({
        person_id: null,
        source_id: 'src-1',
        label: 'Acta de nacimiento',
      });
      handlers?.onCitation?.({
        person_id: null,
        source_id: null,
        label: 'Nota general',
      });
      handlers?.onDone?.({
        answer: 'Ana nació en 1900.',
        citations: [
          { person_id: 'p-ana', source_id: null, label: 'Ana Pérez' },
          {
            person_id: null,
            source_id: 'src-1',
            label: 'Acta de nacimiento',
          },
        ],
      });
      resolveStream({
        answer: 'Ana nació en 1900.',
        citations: [
          { person_id: 'p-ana', source_id: null, label: 'Ana Pérez' },
          {
            person_id: null,
            source_id: 'src-1',
            label: 'Acta de nacimiento',
          },
        ],
      });
    });

    await waitFor(() => {
      expect(screen.getByTestId('ai-chat-answer')).toHaveTextContent(
        'Ana nació en 1900.',
      );
    });
    expect(screen.getAllByTestId('ai-citation-p-ana')).toHaveLength(1);
    expect(screen.getByTestId('ai-citation-p-ana')).toHaveTextContent('Ana Pérez');
    expect(screen.getByTestId('ai-citation-source-src-1')).toHaveTextContent(
      'Acta de nacimiento',
    );
    expect(screen.getByTestId('ai-citation-0')).toHaveTextContent('Nota general');
    expect(screen.queryByTestId('ai-chat-stop')).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId('ai-citation-p-ana'));
    const state = useWorkspaceStore.getState();
    expect(state.selectedPersonId).toBe('p-ana');
    expect(state.focusRequest?.personId).toBe('p-ana');

    fireEvent.click(screen.getByTestId('ai-citation-source-src-1'));
    expect(mocks.toast).toHaveBeenCalledWith('Fuente citada: Acta de nacimiento');
  });

  it('hides raw internal citation markers in the rendered answer', async () => {
    const anaId = '11111111-1111-1111-1111-111111111111';
    mocks.streamAiQuery.mockResolvedValueOnce({
      answer: `Según el árbol: [${anaId} / -] Ana nació en 1900.`,
      citations: [{ person_id: anaId, source_id: null, label: 'Ana Pérez' }],
    });

    render(<AiChatDrawer open onClose={vi.fn()} />);
    fireEvent.change(screen.getByTestId('ai-chat-input'), {
      target: { value: '¿Cuándo nació Ana?' },
    });
    fireEvent.click(screen.getByTestId('ai-chat-send'));

    await waitFor(() => {
      expect(screen.getByTestId('ai-chat-answer')).toHaveTextContent(
        'Según el árbol: Ana nació en 1900.',
      );
    });
    expect(screen.getByTestId('ai-chat-answer')).not.toHaveTextContent(anaId);
    expect(screen.getByTestId(`ai-citation-${anaId}`)).toHaveTextContent('Ana Pérez');
  });

  it('shows an inline error with Retry and toast action when the stream fails', async () => {
    mocks.streamAiQuery
      .mockRejectedValueOnce(new Error('Sin conexión'))
      .mockResolvedValueOnce({
        answer: 'Respuesta reintentada',
        citations: [],
      });

    render(<AiChatDrawer open onClose={vi.fn()} />);
    fireEvent.change(screen.getByTestId('ai-chat-input'), {
      target: { value: 'Pregunta fallida' },
    });
    fireEvent.click(screen.getByTestId('ai-chat-send'));

    await waitFor(() => {
      expect(screen.getByTestId('ai-chat-assistant-message')).toHaveTextContent(
        'Sin conexión',
      );
    });
    expect(mocks.toast.error).toHaveBeenCalledWith(
      'Sin conexión',
      expect.objectContaining({
        action: expect.objectContaining({ label: 'Reintentar' }),
      }),
    );
    expect(screen.getByTestId('ai-chat-retry')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('ai-chat-retry'));
    await waitFor(() => {
      expect(mocks.streamAiQuery).toHaveBeenCalledTimes(2);
    });
    await waitFor(() => {
      expect(screen.getByTestId('ai-chat-answer')).toHaveTextContent(
        'Respuesta reintentada',
      );
    });
    expect(screen.queryByTestId('ai-chat-retry')).not.toBeInTheDocument();
  });
});
