import type { components } from '@/core/api-types';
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
