import type { components } from '@/core/api-types';
import { API_PREFIX } from '@/core/config';
import { ApiError, requestJson } from './http';

export type Tree = components['schemas']['Tree'];
export type Person = components['schemas']['Person'];
export type Union = components['schemas']['Union'];
export type Link = components['schemas']['Link'];
export type Point = components['schemas']['Point'];
export type FuzzyDate = components['schemas']['FuzzyDate'];
export type Gender = components['schemas']['Gender'];
export type SubgraphResponse = components['schemas']['SubgraphResponse'];
export type CreateTreeRequest = components['schemas']['CreateTreeRequest'];
export type CreateTreeResponse = components['schemas']['CreateTreeResponse'];
export type UpdateTreeRequest = components['schemas']['UpdateTreeRequest'];
export type QuickCreatePersonRequest = components['schemas']['QuickCreatePersonRequest'];
export type QuickCreatePersonResponse = components['schemas']['QuickCreatePersonResponse'];
export type UpdatePersonRequest = components['schemas']['UpdatePersonRequest'];
export type UpdatePersonResponse = components['schemas']['UpdatePersonResponse'];
export type DeletePersonResponse = components['schemas']['DeletePersonResponse'];
export type CreateLinkRequest = components['schemas']['CreateLinkRequest'];
export type CreateLinkResponse = components['schemas']['CreateLinkResponse'];
export type DeleteLinkResponse = components['schemas']['DeleteLinkResponse'];
export type UndoResponse = components['schemas']['UndoResponse'];

// Wave 2 — sharing
export type ShareRole = components['schemas']['ShareRole'];
export type ShareLink = components['schemas']['ShareLink'];
export type CreateShareLinkRequest = components['schemas']['CreateShareLinkRequest'];
export type CreateShareLinkResponse = components['schemas']['CreateShareLinkResponse'];
export type ShareListResponse = components['schemas']['ShareListResponse'];
export type SharedPrivacyPolicy = components['schemas']['SharedPrivacyPolicy'];
export type SharedTreeResponse = components['schemas']['SharedTreeResponse'];

// Wave 2 — snapshots
export type Snapshot = components['schemas']['Snapshot'];
export type CreateSnapshotRequest = components['schemas']['CreateSnapshotRequest'];
export type SnapshotListResponse = components['schemas']['SnapshotListResponse'];
export type RestoreSnapshotResponse = components['schemas']['RestoreSnapshotResponse'];

// Wave 2 — media & sources
export type MediaRole = components['schemas']['MediaRole'];
export type MediaObject = components['schemas']['MediaObject'];
export type MediaUploadRequest = components['schemas']['MediaUploadRequest'];
export type MediaUploadTicket = components['schemas']['MediaUploadTicket'];
export type CompleteMediaUploadRequest = components['schemas']['CompleteMediaUploadRequest'];
export type MediaListResponse = components['schemas']['MediaListResponse'];
export type SourceCitation = components['schemas']['SourceCitation'];
export type CreateSourceCitationRequest = components['schemas']['CreateSourceCitationRequest'];
export type SourceCitationListResponse = components['schemas']['SourceCitationListResponse'];
export type DeleteSourceResponse = components['schemas']['DeleteSourceResponse'];

// Wave 2 — GEDCOM
export type GedcomImportRequest = components['schemas']['GedcomImportRequest'];
export type GedcomImportResponse = components['schemas']['GedcomImportResponse'];
export type GedcomExportResponse = components['schemas']['GedcomExportResponse'];

// Wave 3 — AI Graph-RAG & entity resolution
export type AiCitation = components['schemas']['AiCitation'];
export type AiQueryRequest = components['schemas']['AiQueryRequest'];
export type MergeCandidate = components['schemas']['MergeCandidate'];
export type ResolutionCandidatesResponse = components['schemas']['ResolutionCandidatesResponse'];
export type MergePersonsRequest = components['schemas']['MergePersonsRequest'];
export type MergePersonsResponse = components['schemas']['MergePersonsResponse'];

// Wave 4 — analytics & external connectors
export type KinshipResponse = components['schemas']['KinshipResponse'];
export type TimelineEvent = components['schemas']['TimelineEvent'];
export type TimelineResponse = components['schemas']['TimelineResponse'];
export type OriginAggregate = components['schemas']['OriginAggregate'];
export type OriginsResponse = components['schemas']['OriginsResponse'];
export type ExternalPersonRecord = components['schemas']['ExternalPersonRecord'];
export type ExternalSearchResponse = components['schemas']['ExternalSearchResponse'];

export function listTrees(signal?: AbortSignal): Promise<{ trees: Tree[] }> {
  return requestJson<{ trees: Tree[] }>('/trees', signal ? { signal } : {});
}

export function createTree(body: CreateTreeRequest = {}): Promise<CreateTreeResponse> {
  return requestJson<CreateTreeResponse>('/trees', { method: 'POST', body });
}

export function getTree(treeId: string): Promise<Tree> {
  return requestJson<Tree>(`/trees/${encodeURIComponent(treeId)}`);
}

export function updateTree(treeId: string, body: UpdateTreeRequest): Promise<Tree> {
  return requestJson<Tree>(`/trees/${encodeURIComponent(treeId)}`, {
    method: 'PATCH',
    body,
  });
}

export function getSubgraph(
  treeId: string,
  options?: { rootPersonId?: string; depth?: number },
): Promise<SubgraphResponse> {
  const params = new URLSearchParams();
  if (options?.rootPersonId) params.set('root_person_id', options.rootPersonId);
  if (options?.depth !== undefined) params.set('depth', String(options.depth));
  const query = params.toString();
  return requestJson<SubgraphResponse>(
    `/trees/${encodeURIComponent(treeId)}/subgraph${query ? `?${query}` : ''}`,
  );
}

export function quickCreatePerson(
  treeId: string,
  body: QuickCreatePersonRequest,
): Promise<QuickCreatePersonResponse> {
  return requestJson<QuickCreatePersonResponse>(
    `/trees/${encodeURIComponent(treeId)}/persons/quick`,
    { method: 'POST', body },
  );
}

export function getPerson(personId: string): Promise<Person> {
  return requestJson<Person>(`/persons/${encodeURIComponent(personId)}`);
}

export function updatePerson(
  personId: string,
  body: UpdatePersonRequest,
): Promise<UpdatePersonResponse> {
  return requestJson<UpdatePersonResponse>(`/persons/${encodeURIComponent(personId)}`, {
    method: 'PATCH',
    body,
  });
}

export function deletePerson(personId: string): Promise<DeletePersonResponse> {
  return requestJson<DeletePersonResponse>(`/persons/${encodeURIComponent(personId)}`, {
    method: 'DELETE',
  });
}

export function createLink(
  treeId: string,
  body: CreateLinkRequest,
): Promise<CreateLinkResponse> {
  return requestJson<CreateLinkResponse>(`/trees/${encodeURIComponent(treeId)}/links`, {
    method: 'POST',
    body,
  });
}

export function deleteLink(treeId: string, linkId: string): Promise<DeleteLinkResponse> {
  return requestJson<DeleteLinkResponse>(
    `/trees/${encodeURIComponent(treeId)}/links/${encodeURIComponent(linkId)}`,
    { method: 'DELETE' },
  );
}

export function undoOperation(treeId: string, undoToken: string): Promise<UndoResponse> {
  return requestJson<UndoResponse>(
    `/trees/${encodeURIComponent(treeId)}/undo/${encodeURIComponent(undoToken)}`,
    { method: 'POST' },
  );
}

// ---------------------------------------------------------------------------
// Sharing
// ---------------------------------------------------------------------------

export function listShareLinks(treeId: string): Promise<ShareListResponse> {
  return requestJson<ShareListResponse>(`/trees/${encodeURIComponent(treeId)}/shares`);
}

export function createShareLink(
  treeId: string,
  body: CreateShareLinkRequest = {},
): Promise<CreateShareLinkResponse> {
  return requestJson<CreateShareLinkResponse>(
    `/trees/${encodeURIComponent(treeId)}/shares`,
    { method: 'POST', body },
  );
}

export function revokeShareLink(treeId: string, shareId: string): Promise<ShareLink> {
  return requestJson<ShareLink>(
    `/trees/${encodeURIComponent(treeId)}/shares/${encodeURIComponent(shareId)}`,
    { method: 'DELETE' },
  );
}

export function getSharedTree(token: string): Promise<SharedTreeResponse> {
  return requestJson<SharedTreeResponse>(`/share/${encodeURIComponent(token)}`);
}

export function quickCreateSharedPerson(
  token: string,
  body: QuickCreatePersonRequest,
): Promise<QuickCreatePersonResponse> {
  return requestJson<QuickCreatePersonResponse>(
    `/share/${encodeURIComponent(token)}/persons/quick`,
    { method: 'POST', body },
  );
}

export function updateSharedPerson(
  token: string,
  personId: string,
  body: UpdatePersonRequest,
): Promise<UpdatePersonResponse> {
  return requestJson<UpdatePersonResponse>(
    `/share/${encodeURIComponent(token)}/persons/${encodeURIComponent(personId)}`,
    { method: 'PATCH', body },
  );
}

export function deleteSharedPerson(
  token: string,
  personId: string,
): Promise<DeletePersonResponse> {
  return requestJson<DeletePersonResponse>(
    `/share/${encodeURIComponent(token)}/persons/${encodeURIComponent(personId)}`,
    { method: 'DELETE' },
  );
}

export function createSharedLink(
  token: string,
  body: CreateLinkRequest,
): Promise<CreateLinkResponse> {
  return requestJson<CreateLinkResponse>(`/share/${encodeURIComponent(token)}/links`, {
    method: 'POST',
    body,
  });
}

export function deleteSharedLink(token: string, linkId: string): Promise<DeleteLinkResponse> {
  return requestJson<DeleteLinkResponse>(
    `/share/${encodeURIComponent(token)}/links/${encodeURIComponent(linkId)}`,
    { method: 'DELETE' },
  );
}

export function undoSharedOperation(token: string, undoToken: string): Promise<UndoResponse> {
  return requestJson<UndoResponse>(
    `/share/${encodeURIComponent(token)}/undo/${encodeURIComponent(undoToken)}`,
    { method: 'POST' },
  );
}

// ---------------------------------------------------------------------------
// Snapshots
// ---------------------------------------------------------------------------

export function listSnapshots(treeId: string): Promise<SnapshotListResponse> {
  return requestJson<SnapshotListResponse>(
    `/trees/${encodeURIComponent(treeId)}/snapshots`,
  );
}

export function createSnapshot(
  treeId: string,
  body: CreateSnapshotRequest = {},
): Promise<Snapshot> {
  return requestJson<Snapshot>(`/trees/${encodeURIComponent(treeId)}/snapshots`, {
    method: 'POST',
    body,
  });
}

export function restoreSnapshot(
  treeId: string,
  snapshotId: string,
): Promise<RestoreSnapshotResponse> {
  return requestJson<RestoreSnapshotResponse>(
    `/trees/${encodeURIComponent(treeId)}/snapshots/${encodeURIComponent(snapshotId)}/restore`,
    { method: 'POST' },
  );
}

// ---------------------------------------------------------------------------
// Media & sources
// ---------------------------------------------------------------------------

export function createMediaUpload(
  treeId: string,
  body: MediaUploadRequest,
): Promise<MediaUploadTicket> {
  return requestJson<MediaUploadTicket>(
    `/trees/${encodeURIComponent(treeId)}/media/uploads`,
    { method: 'POST', body },
  );
}

export function completeMediaUpload(
  treeId: string,
  mediaId: string,
  body: CompleteMediaUploadRequest = {},
): Promise<MediaObject> {
  return requestJson<MediaObject>(
    `/trees/${encodeURIComponent(treeId)}/media/${encodeURIComponent(mediaId)}/complete`,
    { method: 'POST', body },
  );
}

export function listMedia(treeId: string, personId?: string): Promise<MediaListResponse> {
  const params = new URLSearchParams();
  if (personId) params.set('person_id', personId);
  const query = params.toString();
  return requestJson<MediaListResponse>(
    `/trees/${encodeURIComponent(treeId)}/media${query ? `?${query}` : ''}`,
  );
}

export function mediaContentUrl(mediaId: string): string {
  return `${API_PREFIX}/media/${encodeURIComponent(mediaId)}/content`;
}

export function listSourceCitations(
  treeId: string,
  personId?: string,
): Promise<SourceCitationListResponse> {
  const params = new URLSearchParams();
  if (personId) params.set('person_id', personId);
  const query = params.toString();
  return requestJson<SourceCitationListResponse>(
    `/trees/${encodeURIComponent(treeId)}/sources${query ? `?${query}` : ''}`,
  );
}

export function createSourceCitation(
  treeId: string,
  body: CreateSourceCitationRequest,
): Promise<SourceCitation> {
  return requestJson<SourceCitation>(`/trees/${encodeURIComponent(treeId)}/sources`, {
    method: 'POST',
    body,
  });
}

export function deleteSourceCitation(sourceId: string): Promise<DeleteSourceResponse> {
  return requestJson<DeleteSourceResponse>(
    `/sources/${encodeURIComponent(sourceId)}`,
    { method: 'DELETE' },
  );
}

// ---------------------------------------------------------------------------
// GEDCOM
// ---------------------------------------------------------------------------

export function importGedcom(
  treeId: string,
  body: GedcomImportRequest,
): Promise<GedcomImportResponse> {
  return requestJson<GedcomImportResponse>(
    `/trees/${encodeURIComponent(treeId)}/gedcom/import`,
    { method: 'POST', body },
  );
}

export function exportGedcom(
  treeId: string,
  version?: string,
): Promise<GedcomExportResponse> {
  const params = new URLSearchParams();
  if (version) params.set('version', version);
  const query = params.toString();
  return requestJson<GedcomExportResponse>(
    `/trees/${encodeURIComponent(treeId)}/gedcom/export${query ? `?${query}` : ''}`,
  );
}

// ---------------------------------------------------------------------------
// AI Graph-RAG (SSE)
// ---------------------------------------------------------------------------

export interface SseEvent {
  event: string;
  data: string;
}

export interface SseParseResult {
  events: SseEvent[];
  remainder: string;
}

export interface AiDonePayload {
  answer: string;
  citations: AiCitation[];
}

export interface AiQueryHandlers {
  onToken?: (text: string) => void;
  onCitation?: (citation: AiCitation) => void;
  onDone?: (payload: AiDonePayload) => void;
  onError?: (detail: string) => void;
}

function parseSseBlock(block: string): SseEvent | null {
  const lines = block.split(/\r\n|\r|\n/);
  let eventName = '';
  const dataLines: string[] = [];
  for (const line of lines) {
    if (!line || line.startsWith(':')) continue;
    const colon = line.indexOf(':');
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? '' : line.slice(colon + 1);
    if (value.startsWith(' ')) value = value.slice(1);
    if (field === 'event') {
      eventName = value;
    } else if (field === 'data') {
      dataLines.push(value);
    }
  }
  if (dataLines.length === 0) return null;
  return { event: eventName || 'message', data: dataLines.join('\n') };
}

/**
 * Pure incremental SSE parser. Feed the previous `remainder` plus each new
 * chunk; complete events are returned in `events`, and the trailing incomplete
 * block stays in `remainder` until more bytes (or EOF) arrive.
 */
export function parseSseChunk(remainder: string, chunk: string): SseParseResult {
  const text = remainder + chunk;
  const events: SseEvent[] = [];
  let blockStart = 0;
  let lineStart = 0;
  let index = 0;

  while (index < text.length) {
    const char = text[index];
    if (char === '\n') {
      const line = text.slice(lineStart, index);
      const nextIndex = index + 1;
      if (line === '') {
        const parsed = parseSseBlock(text.slice(blockStart, index));
        if (parsed) events.push(parsed);
        blockStart = nextIndex;
      }
      index = nextIndex;
      lineStart = nextIndex;
      continue;
    }
    if (char === '\r') {
      if (index + 1 >= text.length) break;
      const line = text.slice(lineStart, index);
      const nextIndex = text[index + 1] === '\n' ? index + 2 : index + 1;
      if (line === '') {
        const parsed = parseSseBlock(text.slice(blockStart, index));
        if (parsed) events.push(parsed);
        blockStart = nextIndex;
      }
      index = nextIndex;
      lineStart = nextIndex;
      continue;
    }
    index += 1;
  }

  return { events, remainder: text.slice(blockStart) };
}

/** Flushes a trailing event that did not end with a blank line before EOF. */
export function flushSseChunk(remainder: string): SseEvent[] {
  if (!remainder) return [];
  return parseSseChunk(remainder, '\n\n').events;
}

function parseJsonRecord(data: string): Record<string, unknown> | null {
  try {
    const parsed: unknown = JSON.parse(data);
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      return parsed as Record<string, unknown>;
    }
  } catch {
    return null;
  }
  return null;
}

function citationFromRecord(record: Record<string, unknown>): AiCitation | null {
  const rawPersonId = record['person_id'];
  const rawSourceId = record['source_id'];
  const label = record['label'];
  if (rawPersonId !== undefined && rawPersonId !== null && typeof rawPersonId !== 'string') {
    return null;
  }
  if (rawSourceId !== undefined && rawSourceId !== null && typeof rawSourceId !== 'string') {
    return null;
  }
  if (typeof label !== 'string') return null;
  return {
    person_id: typeof rawPersonId === 'string' ? rawPersonId : null,
    source_id: typeof rawSourceId === 'string' ? rawSourceId : null,
    label,
  };
}

function donePayloadFromRecord(
  record: Record<string, unknown> | null,
  fallback: AiDonePayload,
): AiDonePayload {
  if (!record) return fallback;
  const answer = typeof record['answer'] === 'string' ? record['answer'] : fallback.answer;
  const rawCitations = record['citations'];
  if (!Array.isArray(rawCitations)) {
    return { answer, citations: fallback.citations };
  }
  const citations: AiCitation[] = [];
  for (const item of rawCitations) {
    if (!item || typeof item !== 'object') continue;
    const citation = citationFromRecord(item as Record<string, unknown>);
    if (citation) citations.push(citation);
  }
  return { answer, citations };
}

function errorDetailFromRecord(record: Record<string, unknown> | null): string {
  if (record) {
    const detail = record['detail'];
    if (typeof detail === 'string' && detail.trim()) return detail;
    const message = record['message'];
    if (typeof message === 'string' && message.trim()) return message;
  }
  return 'La consulta al árbol falló';
}

function createAbortError(signal?: AbortSignal): Error {
  const reason = signal?.reason;
  if (reason instanceof Error) return reason;
  const error = new Error('La consulta fue cancelada');
  error.name = 'AbortError';
  return error;
}

export async function streamAiQuery(
  treeId: string,
  body: AiQueryRequest,
  handlers: AiQueryHandlers = {},
  signal?: AbortSignal,
): Promise<AiDonePayload> {
  if (signal?.aborted) throw createAbortError(signal);

  const response = await fetch(
    `${API_PREFIX}/trees/${encodeURIComponent(treeId)}/ai/query`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      body: JSON.stringify(body),
      ...(signal ? { signal } : {}),
    },
  );

  if (!response.ok) {
    let problem: Partial<components['schemas']['ProblemDetails']> | null;
    try {
      problem = (await response.json()) as Partial<components['schemas']['ProblemDetails']>;
    } catch {
      problem = null;
    }
    const detail = problem?.detail ?? undefined;
    const message = detail ?? problem?.title ?? `Request failed with status ${response.status}`;
    throw new ApiError(response.status, message, {
      code: problem?.code,
      detail,
      errors: problem?.errors,
    });
  }

  if (signal?.aborted) throw createAbortError(signal);

  let answer = '';
  const citations: AiCitation[] = [];
  let donePayload: AiDonePayload | null = null;

  const processEvents = async (
    events: SseEvent[],
    cancel?: () => Promise<void>,
  ): Promise<void> => {
    for (const event of events) {
      const record = parseJsonRecord(event.data);
      if (event.event === 'token') {
        const text = record?.['text'];
        if (typeof text === 'string') {
          answer += text;
          handlers.onToken?.(text);
        }
        continue;
      }
      if (event.event === 'citation') {
        const citation = record ? citationFromRecord(record) : null;
        if (citation) {
          citations.push(citation);
          handlers.onCitation?.(citation);
        }
        continue;
      }
      if (event.event === 'done') {
        donePayload = donePayloadFromRecord(record, {
          answer,
          citations: [...citations],
        });
        handlers.onDone?.(donePayload);
        continue;
      }
      if (event.event === 'error') {
        const detail = errorDetailFromRecord(record);
        handlers.onError?.(detail);
        if (cancel) await cancel().catch(() => undefined);
        throw new ApiError(500, detail, { detail });
      }
    }
  };

  const responseBody = response.body;
  if (!responseBody) {
    const raw = await response.text();
    const parsed = parseSseChunk('', `${raw}\n\n`);
    await processEvents(parsed.events);
    if (donePayload) return donePayload;
    return { answer, citations };
  }

  const reader = responseBody.getReader();
  const decoder = new TextDecoder();
  const onAbort = () => {
    void reader.cancel().catch(() => undefined);
  };
  if (signal) {
    if (signal.aborted) {
      await reader.cancel().catch(() => undefined);
      reader.releaseLock();
      throw createAbortError(signal);
    }
    signal.addEventListener('abort', onAbort, { once: true });
  }

  let remainder = '';
  try {
    while (true) {
      if (signal?.aborted) throw createAbortError(signal);
      const { done, value } = await reader.read();
      if (done) break;
      if (signal?.aborted) throw createAbortError(signal);
      const chunkText = decoder.decode(value, { stream: true });
      const parsed = parseSseChunk(remainder, chunkText);
      remainder = parsed.remainder;
      await processEvents(parsed.events, () => reader.cancel());
    }
    if (signal?.aborted) throw createAbortError(signal);
    const tail = decoder.decode();
    if (tail) {
      const parsed = parseSseChunk(remainder, tail);
      remainder = parsed.remainder;
      await processEvents(parsed.events, () => reader.cancel());
    }
    await processEvents(flushSseChunk(remainder), () => reader.cancel());
  } finally {
    if (signal) signal.removeEventListener('abort', onAbort);
    reader.releaseLock();
  }

  if (donePayload) return donePayload;
  return { answer, citations };
}

// ---------------------------------------------------------------------------
// Entity resolution (one-click reversible dedup)
// ---------------------------------------------------------------------------

export interface ListResolutionCandidatesOptions {
  threshold?: number;
  limit?: number;
}

export function listResolutionCandidates(
  treeId: string,
  options?: ListResolutionCandidatesOptions,
): Promise<ResolutionCandidatesResponse> {
  const params = new URLSearchParams();
  if (options?.threshold !== undefined) params.set('threshold', String(options.threshold));
  if (options?.limit !== undefined) params.set('limit', String(options.limit));
  const query = params.toString();
  return requestJson<ResolutionCandidatesResponse>(
    `/trees/${encodeURIComponent(treeId)}/resolution/candidates${query ? `?${query}` : ''}`,
  );
}

export function mergePersons(
  treeId: string,
  body: MergePersonsRequest,
): Promise<MergePersonsResponse> {
  return requestJson<MergePersonsResponse>(
    `/trees/${encodeURIComponent(treeId)}/resolution/merge`,
    { method: 'POST', body },
  );
}

// ---------------------------------------------------------------------------
// Analytics (kinship, timeline, origins) & external connectors
// ---------------------------------------------------------------------------

export function getKinship(
  treeId: string,
  personAId: string,
  personBId: string,
  signal?: AbortSignal,
): Promise<KinshipResponse> {
  const params = new URLSearchParams();
  params.set('person_a_id', personAId);
  params.set('person_b_id', personBId);
  return requestJson<KinshipResponse>(
    `/trees/${encodeURIComponent(treeId)}/analytics/kinship?${params.toString()}`,
    signal ? { signal } : {},
  );
}

export function getTimeline(
  treeId: string,
  signal?: AbortSignal,
): Promise<TimelineResponse> {
  return requestJson<TimelineResponse>(
    `/trees/${encodeURIComponent(treeId)}/analytics/timeline`,
    signal ? { signal } : {},
  );
}

export function getOrigins(
  treeId: string,
  signal?: AbortSignal,
): Promise<OriginsResponse> {
  return requestJson<OriginsResponse>(
    `/trees/${encodeURIComponent(treeId)}/analytics/origins`,
    signal ? { signal } : {},
  );
}

export interface ExternalSearchParams {
  query: string;
  provider?: string;
}

export function searchExternalConnector(
  treeId: string,
  params: ExternalSearchParams,
  signal?: AbortSignal,
): Promise<ExternalSearchResponse> {
  const query = new URLSearchParams();
  query.set('query', params.query);
  if (params.provider) query.set('provider', params.provider);
  return requestJson<ExternalSearchResponse>(
    `/trees/${encodeURIComponent(treeId)}/connectors/external/search?${query.toString()}`,
    signal ? { signal } : {},
  );
}
