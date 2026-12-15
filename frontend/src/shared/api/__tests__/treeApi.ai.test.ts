import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../http';
import {
  flushSseChunk,
  listResolutionCandidates,
  mergePersons,
  parseSseChunk,
  streamAiQuery,
  type AiCitation,
  type MergePersonsResponse,
} from '../treeApi';

function streamResponse(chunks: string[]): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
  return { ok: true, status: 200, body } as unknown as Response;
}

function jsonResponse(body: unknown): Response {
  return {
    ok: true,
    status: 200,
    json: async () => body,
  } as Response;
}

describe('SSE parser', () => {
  it('parses split chunks, comments, CRLF and multiple data lines', () => {
    let result = parseSseChunk('', 'event: token\ndata: {"te');
    expect(result.events).toEqual([]);

    result = parseSseChunk(
      result.remainder,
      'xt":"Hola"}\n\n: comentario\nignored line\n',
    );
    expect(result.events).toEqual([{ event: 'token', data: '{"text":"Hola"}' }]);

    result = parseSseChunk(
      result.remainder,
      'event: done\r\ndata: linea 1\r\ndata: linea 2\r\n\r\n',
    );
    expect(result.events).toEqual([
      { event: 'done', data: 'linea 1\nlinea 2' },
    ]);
    expect(result.remainder).toBe('');
  });

  it('handles CRLF split across chunk boundaries', () => {
    const first = parseSseChunk('', ': ping\r\nevent: citation\r');
    expect(first.events).toEqual([]);

    const second = parseSseChunk(
      first.remainder,
      '\ndata: {"person_id":"p1","source_id":null,"label":"Ana"}\r\n\r\n',
    );
    expect(second.events).toEqual([
      {
        event: 'citation',
        data: '{"person_id":"p1","source_id":null,"label":"Ana"}',
      },
    ]);
    expect(second.remainder).toBe('');
  });

  it('flushes a trailing event without a blank line at EOF', () => {
    const partial = parseSseChunk('', 'event: error\ndata: {"detail":"boom"}');
    expect(partial.events).toEqual([]);
    expect(flushSseChunk(partial.remainder)).toEqual([
      { event: 'error', data: '{"detail":"boom"}' },
    ]);
  });
});

describe('streamAiQuery', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('streams tokens, citations and done callbacks across split chunks', async () => {
    const tokens: string[] = [];
    const citations: AiCitation[] = [];
    const onDone = vi.fn();
    const onError = vi.fn();
    const fetchMock = vi.fn().mockResolvedValue(
      streamResponse([
        'event: token\ndata: {"text":"Ho',
        'la"}\n\nevent: token\ndata: {"text":" mundo"}\n\n',
        ': ping\nevent: citation\ndata: {"person_id":"p1","source_id":null,"label":"Ana"}\n\n',
        'event: done\ndata: {"answer":"Hola mundo","citations":[{"person_id":"p1","source_id":null,"label":"Ana"}]}\n\n',
      ]),
    );
    vi.stubGlobal('fetch', fetchMock);

    const result = await streamAiQuery(
      'tree-1',
      { question: '¿Quién?', person_id: null },
      {
        onToken: (text) => tokens.push(text),
        onCitation: (citation) => citations.push(citation),
        onDone,
        onError,
      },
    );

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/trees/tree-1/ai/query',
      expect.objectContaining({
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'text/event-stream',
        },
        body: JSON.stringify({ question: '¿Quién?', person_id: null }),
      }),
    );
    expect(tokens).toEqual(['Hola', ' mundo']);
    expect(citations).toEqual([
      { person_id: 'p1', source_id: null, label: 'Ana' },
    ]);
    expect(onDone).toHaveBeenCalledWith({
      answer: 'Hola mundo',
      citations: [{ person_id: 'p1', source_id: null, label: 'Ana' }],
    });
    expect(result).toEqual({
      answer: 'Hola mundo',
      citations: [{ person_id: 'p1', source_id: null, label: 'Ana' }],
    });
    expect(onError).not.toHaveBeenCalled();
  });

  it('accumulates answer and citations when no done event arrives', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        streamResponse([
          'event: token\ndata: {"text":"Hola"}\n\n',
          'event: citation\ndata: {"person_id":null,"source_id":"s1","label":"Acta"}\n\n',
        ]),
      ),
    );

    const result = await streamAiQuery('tree-1', { question: 'Hola' }, {});
    expect(result).toEqual({
      answer: 'Hola',
      citations: [{ person_id: null, source_id: 's1', label: 'Acta' }],
    });
  });

  it('throws ApiError with ProblemDetails on HTTP 422', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 422,
        json: async () => ({
          type: 'about:blank',
          title: 'Unprocessable entity',
          status: 422,
          detail: 'Pregunta inválida',
          code: 'validation_error',
          errors: [{ loc: ['body', 'question'], msg: 'too short' }],
        }),
      } as unknown as Response),
    );

    const caught = await streamAiQuery('tree-1', { question: '' }, {}).catch(
      (error: unknown) => error,
    );
    expect(caught).toBeInstanceOf(ApiError);
    expect(caught).toMatchObject({
      status: 422,
      code: 'validation_error',
      detail: 'Pregunta inválida',
      message: 'Pregunta inválida',
    });
  });

  it('dispatches onError and rejects on SSE error events', async () => {
    const onError = vi.fn();
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        streamResponse([
          'event: token\ndata: {"text":"Parcial"}\n\n',
          'event: error\ndata: {"detail":"Modelo no disponible"}\n\n',
        ]),
      ),
    );

    const caught = await streamAiQuery(
      'tree-1',
      { question: 'x' },
      { onError },
    ).catch((error: unknown) => error);

    expect(caught).toBeInstanceOf(ApiError);
    expect((caught as Error).message).toBe('Modelo no disponible');
    expect(onError).toHaveBeenCalledWith('Modelo no disponible');
  });

  it('rejects pre-aborted signals and forwards live AbortSignal to fetch', async () => {
    const aborted = new AbortController();
    aborted.abort();
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);

    const caught = await streamAiQuery(
      'tree-1',
      { question: 'x' },
      {},
      aborted.signal,
    ).catch((error: unknown) => error);
    expect((caught as Error).name).toBe('AbortError');
    expect(fetchMock).not.toHaveBeenCalled();

    const live = new AbortController();
    const liveFetch = vi.fn().mockResolvedValue(
      streamResponse(['event: done\ndata: {"answer":"ok","citations":[]}\n\n']),
    );
    vi.stubGlobal('fetch', liveFetch);
    const result = await streamAiQuery(
      'tree-1',
      { question: 'x' },
      {},
      live.signal,
    );
    expect(result).toEqual({ answer: 'ok', citations: [] });
    expect(liveFetch).toHaveBeenCalledWith(
      '/api/v1/trees/tree-1/ai/query',
      expect.objectContaining({ signal: live.signal }),
    );
  });
});

describe('resolution API helpers', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('lists resolution candidates with threshold and limit query params', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(jsonResponse({ candidates: [] }));
    vi.stubGlobal('fetch', fetchMock);

    const response = await listResolutionCandidates('tree-1', {
      threshold: 0.8,
      limit: 5,
    });
    expect(response).toEqual({ candidates: [] });
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/trees/tree-1/resolution/candidates?threshold=0.8&limit=5',
      expect.objectContaining({ method: 'GET' }),
    );
  });

  it('merges persons with the expected POST body', async () => {
    const mergeResponse: MergePersonsResponse = {
      primary_person: {
        id: 'p1',
        tree_id: 'tree-1',
        display_name: 'Ana',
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
      },
      secondary_person_id: 'p2',
      snapshot_id: 'snap-1',
      undo_token: 'tok-merge',
      moved_links: 1,
      dry_run: false,
    };
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(mergeResponse));
    vi.stubGlobal('fetch', fetchMock);

    const response = await mergePersons('tree-1', {
      primary_person_id: 'p1',
      secondary_person_id: 'p2',
    });
    expect(response).toEqual(mergeResponse);
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/trees/tree-1/resolution/merge',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({
          primary_person_id: 'p1',
          secondary_person_id: 'p2',
        }),
        headers: expect.objectContaining({ 'Content-Type': 'application/json' }),
      }),
    );
  });
});
