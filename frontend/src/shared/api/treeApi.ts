import type { components } from '@/core/api-types';
import { API_PREFIX } from '@/core/config';
import { requestJson } from './http';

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
