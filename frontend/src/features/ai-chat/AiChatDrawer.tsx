import { useCallback, useEffect, useRef, useState } from 'react';
import { FileText, Loader2, Send, Sparkles, Square, UserRound, X } from 'lucide-react';
import { toast } from 'sonner';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { ApiError } from '@/shared/api/http';
import {
  streamAiQuery,
  type AiCitation,
} from '@/shared/api/treeApi';

export interface AiChatDrawerProps {
  open: boolean;
  onClose: () => void;
}

type ChatStatus = 'streaming' | 'done' | 'error';

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  citations: AiCitation[];
  status?: ChatStatus;
  error?: string | null;
  question?: string;
}

function isAbortError(error: unknown): boolean {
  return error instanceof Error && (error.name === 'AbortError' || /abort/i.test(error.message));
}

function chatErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.detail ?? error.message;
  if (error instanceof Error && error.message) return error.message;
  return 'No se pudo consultar el árbol';
}

function citationKey(citation: AiCitation): string {
  if (citation.person_id) return `person:${citation.person_id}`;
  if (citation.source_id) return `source:${citation.source_id}`;
  return `label:${citation.label}`;
}

function appendCitation(message: ChatMessage, citation: AiCitation): ChatMessage {
  if (message.citations.some((existing) => citationKey(existing) === citationKey(citation))) {
    return message;
  }
  return { ...message, citations: [...message.citations, citation] };
}

function citationTestId(citation: AiCitation): string {
  if (citation.person_id) return `ai-citation-${citation.person_id}`;
  if (citation.source_id) return `ai-citation-source-${citation.source_id}`;
  return 'ai-citation-0';
}

const CITATION_MARKER_RE =
  /\[[0-9a-fA-F-]{36}\s*\/\s*(?:[0-9a-fA-F-]{36}|-)\]/g;

/** Hide raw internal citation markers; citations are rendered as chips below. */
function displayAnswer(content: string): string {
  return content.replace(CITATION_MARKER_RE, '').replace(/[ \t]+$/gm, '');
}

export function AiChatDrawer({ open, onClose }: AiChatDrawerProps) {
  const [input, setInput] = useState('');
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sending, setSending] = useState(false);
  const messageSeqRef = useRef(0);
  const streamingRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  const patchMessage = useCallback(
    (id: string, updater: (message: ChatMessage) => ChatMessage) => {
      setMessages((previous) =>
        previous.map((message) => (message.id === id ? updater(message) : message)),
      );
    },
    [],
  );

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    const node = endRef.current;
    if (node && typeof node.scrollIntoView === 'function') {
      node.scrollIntoView({ block: 'end' });
    }
  }, [open, messages]);

  function nextMessageId(prefix: string): string {
    messageSeqRef.current += 1;
    return `${prefix}-${messageSeqRef.current}`;
  }

  function handleCitationClick(citation: AiCitation): void {
    if (citation.person_id) {
      const store = useWorkspaceStore.getState();
      store.selectPerson(citation.person_id);
      store.requestFocus(citation.person_id);
      return;
    }
    if (citation.source_id) {
      toast(`Fuente citada: ${citation.label}`);
    }
  }

  async function runQuery(question: string, existingAssistantId?: string): Promise<void> {
    const treeId = useWorkspaceStore.getState().tree?.id ?? null;
    if (!treeId) {
      toast.error('El árbol todavía no está listo');
      return;
    }
    if (streamingRef.current) return;

    const assistantId = existingAssistantId ?? nextMessageId('assistant');
    if (existingAssistantId) {
      setMessages((previous) =>
        previous.map((message) =>
          message.id === assistantId
            ? {
                ...message,
                content: '',
                citations: [],
                status: 'streaming',
                error: null,
                question,
              }
            : message,
        ),
      );
    } else {
      const userId = nextMessageId('user');
      setMessages((previous) => [
        ...previous,
        { id: userId, role: 'user', content: question, citations: [] },
        {
          id: assistantId,
          role: 'assistant',
          content: '',
          citations: [],
          status: 'streaming',
          error: null,
          question,
        },
      ]);
    }

    setSending(true);
    streamingRef.current = true;
    const controller = new AbortController();
    abortRef.current = controller;
    let callbackError: string | null = null;

    const notifyError = (message: string) => {
      toast.error(message, {
        id: `ai-chat-error-${assistantId}`,
        action: {
          label: 'Reintentar',
          onClick: () => {
            void runQuery(question, assistantId);
          },
        },
      });
    };

    try {
      const result = await streamAiQuery(
        treeId,
        { question },
        {
          onToken: (text) => {
            patchMessage(assistantId, (message) => ({
              ...message,
              content: message.content + text,
            }));
          },
          onCitation: (citation) => {
            patchMessage(assistantId, (message) => appendCitation(message, citation));
          },
          onDone: (payload) => {
            patchMessage(assistantId, (message) => {
              let next: ChatMessage = {
                ...message,
                content: payload.answer || message.content,
                status: 'done',
                error: null,
              };
              for (const citation of payload.citations) {
                next = appendCitation(next, citation);
              }
              return next;
            });
          },
          onError: (detail) => {
            callbackError = detail;
            patchMessage(assistantId, (message) => ({
              ...message,
              status: 'error',
              error: detail,
            }));
            notifyError(detail);
          },
        },
        controller.signal,
      );

      patchMessage(assistantId, (message) => {
        if (message.status === 'error') return message;
        let next: ChatMessage = {
          ...message,
          content: result.answer || message.content,
          status: 'done',
          error: null,
        };
        for (const citation of result.citations) {
          next = appendCitation(next, citation);
        }
        return next;
      });
    } catch (caught) {
      if (controller.signal.aborted || isAbortError(caught)) {
        patchMessage(assistantId, (message) => ({ ...message, status: 'done' }));
        return;
      }
      const message = chatErrorMessage(caught);
      patchMessage(assistantId, (current) => ({
        ...current,
        status: 'error',
        error: current.error ?? message,
      }));
      if (callbackError === null) {
        notifyError(message);
      }
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
      }
      streamingRef.current = false;
      setSending(false);
    }
  }

  function handleSend(): void {
    const question = input.trim();
    if (!question || sending) return;
    setInput('');
    void runQuery(question);
  }

  function handleStop(): void {
    abortRef.current?.abort();
  }

  if (!open) return null;

  return (
    <aside
      data-testid="ai-chat-drawer"
      role="dialog"
      aria-label="Asistente del árbol"
      className="fixed bottom-3 right-3 top-16 z-50 flex w-[min(24rem,calc(100vw-1.5rem))] flex-col overflow-hidden rounded-2xl border border-stone-200/90 bg-white/95 shadow-[0_1px_2px_rgba(28,25,23,0.04),0_18px_48px_rgba(28,25,23,0.18)] backdrop-blur-sm"
    >
      <header className="flex items-center justify-between gap-3 border-b border-stone-100 px-4 py-3">
        <div className="flex min-w-0 items-center gap-2">
          <Sparkles className="size-4 text-stone-500" aria-hidden="true" />
          <h2 className="truncate text-sm font-semibold tracking-tight text-stone-800">
            Asistente del árbol
          </h2>
        </div>
        <button
          type="button"
          data-testid="close-ai-chat"
          aria-label="Cerrar asistente"
          onClick={onClose}
          className="rounded-lg p-1.5 text-stone-400 transition-colors hover:bg-stone-100 hover:text-stone-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400"
        >
          <X className="size-4" aria-hidden="true" />
        </button>
      </header>

      <div
        role="log"
        aria-live="polite"
        aria-label="Conversación con el árbol"
        className="flex-1 space-y-3 overflow-y-auto px-3 py-3"
      >
        {messages.length === 0 ? (
          <div
            data-testid="ai-chat-empty"
            className="rounded-xl border border-dashed border-stone-200 px-3 py-6 text-center text-xs text-stone-400"
          >
            <p>Preguntá por nombres, fechas o relaciones de tu árbol.</p>
            <p className="mt-1 text-[11px] text-stone-400">
              Por ejemplo: ¿Quién fue el abuelo de María?
            </p>
          </div>
        ) : null}

        {messages.map((message) =>
          message.role === 'user' ? (
            <div
              key={message.id}
              data-testid="ai-chat-user-message"
              className="flex justify-end"
            >
              <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-stone-800 px-3 py-2 text-xs text-white shadow-sm">
                {message.content}
              </p>
            </div>
          ) : (
            <div
              key={message.id}
              data-testid="ai-chat-assistant-message"
              className="flex justify-start"
            >
              <div className="max-w-[92%] space-y-2 rounded-2xl rounded-bl-md border border-stone-200/90 bg-white px-3 py-2 text-xs text-stone-700 shadow-sm">
                <p
                  data-testid="ai-chat-answer"
                  className="whitespace-pre-wrap leading-relaxed"
                >
                  {displayAnswer(message.content)}
                  {message.status === 'streaming' ? (
                    <span
                      aria-hidden="true"
                      className="ml-0.5 inline-block h-3 w-1.5 animate-pulse rounded-sm bg-stone-400 align-middle"
                    />
                  ) : null}
                </p>
                {message.status === 'streaming' && !message.content ? (
                  <span className="inline-flex items-center gap-1 text-[11px] text-stone-400">
                    <Loader2 className="size-3 animate-spin" aria-hidden="true" />
                    <span>Pensando…</span>
                  </span>
                ) : null}

                {message.citations.length > 0 ? (
                  <div className="flex flex-wrap gap-1.5" aria-label="Citas">
                    {message.citations.map((citation) => (
                      <button
                        key={citationKey(citation)}
                        type="button"
                        data-testid={citationTestId(citation)}
                        aria-label={
                          citation.person_id
                            ? `Ir a ${citation.label} en el árbol`
                            : citation.source_id
                              ? `Ver fuente ${citation.label}`
                              : citation.label
                        }
                        onClick={() => handleCitationClick(citation)}
                        className="inline-flex items-center gap-1 rounded-full border border-stone-200 bg-stone-50 px-2 py-0.5 text-[11px] font-medium text-stone-600 transition-colors hover:border-stone-300 hover:bg-white hover:text-stone-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400"
                      >
                        {citation.person_id ? (
                          <UserRound className="size-3" aria-hidden="true" />
                        ) : (
                          <FileText className="size-3" aria-hidden="true" />
                        )}
                        <span className="max-w-[12rem] truncate">{citation.label}</span>
                      </button>
                    ))}
                  </div>
                ) : null}

                {message.status === 'error' ? (
                  <div
                    role="alert"
                    className="flex items-center justify-between gap-2 rounded-lg border border-rose-100 bg-rose-50 px-2 py-1.5 text-[11px] text-rose-700"
                  >
                    <span>{message.error ?? 'No se pudo consultar el árbol'}</span>
                    {message.question ? (
                      <button
                        type="button"
                        data-testid="ai-chat-retry"
                        aria-label="Reintentar pregunta"
                        onClick={() => {
                          void runQuery(message.question ?? '', message.id);
                        }}
                        className="shrink-0 rounded-md border border-rose-200 bg-white px-2 py-0.5 font-medium text-rose-700 transition-colors hover:bg-rose-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-rose-400"
                      >
                        Reintentar
                      </button>
                    ) : null}
                  </div>
                ) : null}
              </div>
            </div>
          ),
        )}
        <div ref={endRef} />
      </div>

      <div className="border-t border-stone-100 p-3">
        <div className="flex items-center gap-1.5">
          <input
            data-testid="ai-chat-input"
            type="text"
            value={input}
            aria-label="Pregunta para el árbol"
            placeholder="Preguntá al árbol…"
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (
                event.key === 'Enter' &&
                !event.shiftKey &&
                !event.nativeEvent.isComposing
              ) {
                event.preventDefault();
                handleSend();
              }
            }}
            className="min-w-0 flex-1 rounded-xl border border-stone-200 bg-white px-3 py-2 text-xs text-stone-800 shadow-sm outline-none transition-colors placeholder:text-stone-400 focus:border-stone-400 focus-visible:ring-2 focus-visible:ring-stone-200"
          />
          {sending ? (
            <button
              type="button"
              data-testid="ai-chat-stop"
              aria-label="Detener respuesta"
              onClick={handleStop}
              className="inline-flex shrink-0 items-center justify-center rounded-xl border border-stone-300 bg-white p-2 text-stone-600 transition-colors hover:bg-stone-50 hover:text-stone-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400"
            >
              <Square className="size-3.5" aria-hidden="true" />
            </button>
          ) : null}
          <button
            type="button"
            data-testid="ai-chat-send"
            aria-label="Enviar pregunta"
            disabled={!input.trim() || sending}
            onClick={handleSend}
            className="inline-flex shrink-0 items-center gap-1 rounded-xl bg-stone-800 px-3 py-2 text-xs font-medium text-white transition-colors hover:bg-stone-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {sending ? (
              <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Send className="size-3.5" aria-hidden="true" />
            )}
            <span>Enviar</span>
          </button>
        </div>
      </div>
    </aside>
  );
}
