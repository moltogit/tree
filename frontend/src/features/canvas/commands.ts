import { createCommandId, type Command } from '@/core/commands';
import type { ProposedLink } from '@/core/commands/relations';
import {
  useWorkspaceStore,
  type Link,
  type Person,
  type SubgraphResponse,
  type Tree,
  type Union,
} from '@/core/state/workspaceStore';
import {
  createLink,
  deleteLink,
  deletePerson,
  getSubgraph,
  quickCreatePerson,
  undoOperation,
  updatePerson,
} from '@/shared/api/treeApi';
import type {
  CreateLinkRequest,
  QuickCreatePersonRequest,
  QuickCreatePersonResponse,
} from '@/shared/api/treeApi';

export interface GraphSnapshot {
  tree: Tree | null;
  persons: Record<string, Person>;
  unions: Record<string, Union>;
  links: Record<string, Link>;
}

export function captureGraph(): GraphSnapshot {
  const state = useWorkspaceStore.getState();
  return {
    tree: state.tree,
    persons: { ...state.persons },
    unions: { ...state.unions },
    links: { ...state.links },
  };
}

export function applyGraphSnapshot(snapshot: GraphSnapshot): void {
  if (snapshot.tree) {
    useWorkspaceStore.getState().setGraph({
      tree: snapshot.tree,
      persons: Object.values(snapshot.persons),
      unions: Object.values(snapshot.unions),
      links: Object.values(snapshot.links),
    });
    return;
  }
  useWorkspaceStore.setState({
    tree: snapshot.tree,
    persons: snapshot.persons,
    unions: snapshot.unions,
    links: snapshot.links,
  });
}

export function makeTempId(prefix: string): string {
  const random =
    typeof globalThis.crypto?.randomUUID === 'function'
      ? globalThis.crypto.randomUUID()
      : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
  return `${prefix}-${random}`;
}

let reconcileGeneration = 0;

/** Fetches the canonical subgraph and applies it if no newer reconcile started. */
export async function refreshSubgraph(treeId: string): Promise<SubgraphResponse | null> {
  reconcileGeneration += 1;
  const generation = reconcileGeneration;
  try {
    const subgraph = await getSubgraph(treeId);
    if (generation === reconcileGeneration) {
      useWorkspaceStore.getState().setGraph(subgraph);
    }
    return subgraph;
  } catch {
    return null;
  }
}

function makeOptimisticPerson(
  treeId: string,
  id: string,
  position: QuickCreatePersonRequest['position'],
): Person {
  const now = new Date().toISOString();
  return {
    id,
    tree_id: treeId,
    display_name: 'Sin nombre',
    gender: 'unknown',
    birth_date: null,
    death_date: null,
    birth_place: null,
    death_place: null,
    notes: null,
    position: position ?? null,
    is_living: true,
    created_at: now,
    updated_at: now,
  };
}

function makeTempLink(treeId: string, proposal: ProposedLink, id: string): Link {
  return {
    id,
    tree_id: treeId,
    kind: proposal.kind,
    source_person_id: proposal.personId,
    target_person_id: proposal.otherPersonId,
    union_id: null,
  };
}

function makeTempLinkForQuickCreate(
  treeId: string,
  relativeToId: string,
  relationKind: 'parent' | 'partner' | 'child',
  tempPersonId: string,
  id: string,
): Link | null {
  if (relationKind === 'parent') {
    return {
      id,
      tree_id: treeId,
      kind: 'parent_child',
      source_person_id: tempPersonId,
      target_person_id: relativeToId,
      union_id: null,
    };
  }
  if (relationKind === 'child') {
    return {
      id,
      tree_id: treeId,
      kind: 'parent_child',
      source_person_id: relativeToId,
      target_person_id: tempPersonId,
      union_id: null,
    };
  }
  if (relationKind === 'partner') {
    return {
      id,
      tree_id: treeId,
      kind: 'partner',
      source_person_id: relativeToId,
      target_person_id: tempPersonId,
      union_id: null,
    };
  }
  return null;
}

function withPositionFallback(
  person: Person,
  position: QuickCreatePersonRequest['position'],
): Person {
  if (person.position || !position) return person;
  return { ...person, position };
}

export class QuickCreateCommand implements Command {
  readonly id = createCommandId('quick-create');
  readonly type = 'quick_create';
  readonly label = 'Crear persona';
  treeId: string;
  payload: QuickCreatePersonRequest;
  personId: string;
  undoToken: string;
  before: GraphSnapshot;
  after: GraphSnapshot;

  private constructor(params: {
    treeId: string;
    payload: QuickCreatePersonRequest;
    personId: string;
    undoToken: string;
    before: GraphSnapshot;
    after: GraphSnapshot;
  }) {
    this.treeId = params.treeId;
    this.payload = params.payload;
    this.personId = params.personId;
    this.undoToken = params.undoToken;
    this.before = params.before;
    this.after = params.after;
  }

  private static applyOptimistic(payload: QuickCreatePersonRequest): string {
    const treeId = useWorkspaceStore.getState().tree?.id;
    const tempId = makeTempId('temp-person');
    if (!treeId) return tempId;
    const store = useWorkspaceStore.getState();
    store.upsertPerson(makeOptimisticPerson(treeId, tempId, payload.position ?? null));
    if (payload.relative_to_person_id && payload.relation_kind) {
      const tempLink = makeTempLinkForQuickCreate(
        treeId,
        payload.relative_to_person_id,
        payload.relation_kind,
        tempId,
        makeTempId('temp-link'),
      );
      if (tempLink) store.upsertLink(tempLink);
    }
    store.selectPerson(tempId);
    return tempId;
  }

  private static applyServerResponse(
    response: QuickCreatePersonResponse,
    payload: QuickCreatePersonRequest,
    tempId: string | null,
  ): Person {
    const store = useWorkspaceStore.getState();
    if (tempId) {
      const tempLinks = Object.values(store.links).filter(
        (link) =>
          link.source_person_id === tempId ||
          link.target_person_id === tempId,
      );
      for (const link of tempLinks) {
        store.removeLinkLocal(link.id);
      }
      store.removePersonLocal(tempId);
    }
    const person = withPositionFallback(response.person, payload.position ?? null);
    store.upsertPerson(person);
    if (response.union) {
      store.upsertUnion(response.union);
    }
    for (const link of response.links) {
      store.upsertLink(link);
    }
    return person;
  }

  static async execute(
    treeId: string,
    payload: QuickCreatePersonRequest,
  ): Promise<QuickCreateCommand> {
    const before = captureGraph();
    const tempId = QuickCreateCommand.applyOptimistic(payload);
    try {
      const response = await quickCreatePerson(treeId, payload);
      const person = QuickCreateCommand.applyServerResponse(response, payload, tempId);
      const store = useWorkspaceStore.getState();
      store.requestFocus(person.id);
      store.startEditing(person.id);
      const after = captureGraph();
      return new QuickCreateCommand({
        treeId,
        payload,
        personId: person.id,
        undoToken: response.undo_token,
        before,
        after,
      });
    } catch (error) {
      applyGraphSnapshot(before);
      throw error;
    }
  }

  async undo(): Promise<void> {
    const beforeUndo = captureGraph();
    applyGraphSnapshot(this.before);
    try {
      await undoOperation(this.treeId, this.undoToken);
      await refreshSubgraph(this.treeId);
    } catch (error) {
      applyGraphSnapshot(beforeUndo);
      throw error;
    }
  }

  async redo(): Promise<void> {
    const beforeRedo = captureGraph();
    const tempId = QuickCreateCommand.applyOptimistic(this.payload);
    try {
      const response = await quickCreatePerson(this.treeId, this.payload);
      const person = QuickCreateCommand.applyServerResponse(response, this.payload, tempId);
      this.personId = person.id;
      this.undoToken = response.undo_token;
      this.before = beforeRedo;
      this.after = captureGraph();
      const store = useWorkspaceStore.getState();
      store.requestFocus(person.id);
    } catch (error) {
      applyGraphSnapshot(beforeRedo);
      throw error;
    }
  }
}

export class CreateLinkCommand implements Command {
  readonly id = createCommandId('create-link');
  readonly type = 'create_link';
  readonly label = 'Vincular personas';
  treeId: string;
  request: CreateLinkRequest;
  linkId: string;
  undoToken: string;
  before: GraphSnapshot;
  after: GraphSnapshot;

  private constructor(params: {
    treeId: string;
    request: CreateLinkRequest;
    linkId: string;
    undoToken: string;
    before: GraphSnapshot;
    after: GraphSnapshot;
  }) {
    this.treeId = params.treeId;
    this.request = params.request;
    this.linkId = params.linkId;
    this.undoToken = params.undoToken;
    this.before = params.before;
    this.after = params.after;
  }

  static async execute(treeId: string, proposal: ProposedLink): Promise<CreateLinkCommand> {
    const before = captureGraph();
    const request: CreateLinkRequest = {
      kind: proposal.kind,
      person_id: proposal.personId,
      other_person_id: proposal.otherPersonId,
    };
    const tempId = makeTempId('temp-link');
    useWorkspaceStore.getState().upsertLink(makeTempLink(treeId, proposal, tempId));
    try {
      const response = await createLink(treeId, request);
      const store = useWorkspaceStore.getState();
      store.removeLinkLocal(tempId);
      store.upsertLink(response.link);
      if (response.union) store.upsertUnion(response.union);
      const after = captureGraph();
      return new CreateLinkCommand({
        treeId,
        request,
        linkId: response.link.id,
        undoToken: response.undo_token,
        before,
        after,
      });
    } catch (error) {
      applyGraphSnapshot(before);
      throw error;
    }
  }

  async undo(): Promise<void> {
    const beforeUndo = captureGraph();
    applyGraphSnapshot(this.before);
    try {
      await undoOperation(this.treeId, this.undoToken);
      await refreshSubgraph(this.treeId);
    } catch (error) {
      applyGraphSnapshot(beforeUndo);
      throw error;
    }
  }

  async redo(): Promise<void> {
    const beforeRedo = captureGraph();
    const tempProposal: ProposedLink = {
      kind: this.request.kind,
      personId: this.request.person_id,
      otherPersonId: this.request.other_person_id,
    };
    const tempId = makeTempId('temp-link');
    useWorkspaceStore.getState().upsertLink(makeTempLink(this.treeId, tempProposal, tempId));
    try {
      const response = await createLink(this.treeId, this.request);
      const store = useWorkspaceStore.getState();
      store.removeLinkLocal(tempId);
      store.upsertLink(response.link);
      if (response.union) store.upsertUnion(response.union);
      this.linkId = response.link.id;
      this.undoToken = response.undo_token;
      this.before = beforeRedo;
      this.after = captureGraph();
    } catch (error) {
      applyGraphSnapshot(beforeRedo);
      throw error;
    }
  }
}

export class UnlinkCommand implements Command {
  readonly id = createCommandId('unlink');
  readonly type = 'delete_link';
  readonly label = 'Desvincular';
  treeId: string;
  linkId: string;
  link: Link;
  undoToken: string;
  before: GraphSnapshot;
  after: GraphSnapshot;

  private constructor(params: {
    treeId: string;
    link: Link;
    undoToken: string;
    before: GraphSnapshot;
    after: GraphSnapshot;
  }) {
    this.treeId = params.treeId;
    this.linkId = params.link.id;
    this.link = params.link;
    this.undoToken = params.undoToken;
    this.before = params.before;
    this.after = params.after;
  }

  static async execute(treeId: string, linkId: string): Promise<UnlinkCommand> {
    const before = captureGraph();
    const link = before.links[linkId];
    if (!link) {
      throw new Error('Enlace no encontrado');
    }
    useWorkspaceStore.getState().removeLinkLocal(linkId);
    try {
      const response = await deleteLink(treeId, linkId);
      const after = captureGraph();
      void refreshSubgraph(treeId);
      return new UnlinkCommand({
        treeId,
        link,
        undoToken: response.undo_token,
        before,
        after,
      });
    } catch (error) {
      applyGraphSnapshot(before);
      throw error;
    }
  }

  private resolveCurrentLink(): Link | null {
    const links = Object.values(useWorkspaceStore.getState().links);
    const exact = links.find((link) => link.id === this.linkId);
    if (exact) return exact;
    const matching = links.find(
      (link) =>
        link.kind === this.link.kind &&
        link.source_person_id === this.link.source_person_id &&
        link.target_person_id === this.link.target_person_id,
    );
    return matching ?? null;
  }

  async undo(): Promise<void> {
    const beforeUndo = captureGraph();
    applyGraphSnapshot(this.before);
    try {
      await undoOperation(this.treeId, this.undoToken);
      const refreshed = await refreshSubgraph(this.treeId);
      if (refreshed) {
        const restored = Object.values(useWorkspaceStore.getState().links).find(
          (link) =>
            link.kind === this.link.kind &&
            link.source_person_id === this.link.source_person_id &&
            link.target_person_id === this.link.target_person_id,
        );
        if (restored) {
          this.link = restored;
          this.linkId = restored.id;
        }
      }
      this.before = captureGraph();
    } catch (error) {
      applyGraphSnapshot(beforeUndo);
      throw error;
    }
  }

  async redo(): Promise<void> {
    const beforeRedo = captureGraph();
    const current = this.resolveCurrentLink();
    const linkId = current?.id ?? this.linkId;
    useWorkspaceStore.getState().removeLinkLocal(linkId);
    try {
      const response = await deleteLink(this.treeId, linkId);
      this.linkId = linkId;
      this.undoToken = response.undo_token;
      this.before = beforeRedo;
      this.after = captureGraph();
      void refreshSubgraph(this.treeId);
    } catch (error) {
      applyGraphSnapshot(beforeRedo);
      throw error;
    }
  }
}

export class DeletePersonCommand implements Command {
  readonly id = createCommandId('delete-person');
  readonly type = 'delete_person';
  readonly label = 'Eliminar persona';
  treeId: string;
  personId: string;
  undoToken: string;
  before: GraphSnapshot;
  after: GraphSnapshot;

  private constructor(params: {
    treeId: string;
    personId: string;
    undoToken: string;
    before: GraphSnapshot;
    after: GraphSnapshot;
  }) {
    this.treeId = params.treeId;
    this.personId = params.personId;
    this.undoToken = params.undoToken;
    this.before = params.before;
    this.after = params.after;
  }

  static async execute(personId: string): Promise<DeletePersonCommand> {
    const store = useWorkspaceStore.getState();
    const treeId = store.tree?.id;
    if (!treeId) throw new Error('No hay árbol cargado');
    if (!store.persons[personId]) throw new Error('Persona no encontrada');
    const before = captureGraph();
    store.removePersonLocal(personId);
    try {
      const response = await deletePerson(personId);
      const after = captureGraph();
      void refreshSubgraph(treeId);
      return new DeletePersonCommand({
        treeId,
        personId,
        undoToken: response.undo_token,
        before,
        after,
      });
    } catch (error) {
      applyGraphSnapshot(before);
      throw error;
    }
  }

  async undo(): Promise<void> {
    const beforeUndo = captureGraph();
    applyGraphSnapshot(this.before);
    try {
      await undoOperation(this.treeId, this.undoToken);
      const refreshed = await refreshSubgraph(this.treeId);
      if (refreshed && !refreshed.persons.some((person) => person.id === this.personId)) {
        const restored = refreshed.persons.find(
          (person) =>
            person.display_name === this.before.persons[this.personId]?.display_name &&
            !Object.prototype.hasOwnProperty.call(
              beforeUndo.persons,
              person.id,
            ),
        );
        if (restored) this.personId = restored.id;
      }
      this.before = captureGraph();
    } catch (error) {
      applyGraphSnapshot(beforeUndo);
      throw error;
    }
  }

  async redo(): Promise<void> {
    const beforeRedo = captureGraph();
    useWorkspaceStore.getState().removePersonLocal(this.personId);
    try {
      const response = await deletePerson(this.personId);
      this.undoToken = response.undo_token;
      this.before = beforeRedo;
      this.after = captureGraph();
      void refreshSubgraph(this.treeId);
    } catch (error) {
      applyGraphSnapshot(beforeRedo);
      throw error;
    }
  }
}

export class RenamePersonCommand implements Command {
  readonly id = createCommandId('rename-person');
  readonly type = 'update_person';
  readonly label = 'Renombrar persona';
  treeId: string;
  personId: string;
  oldName: string;
  newName: string;
  undoToken: string | null;
  before: GraphSnapshot;
  after: GraphSnapshot;

  private constructor(params: {
    treeId: string;
    personId: string;
    oldName: string;
    newName: string;
    undoToken: string | null;
    before: GraphSnapshot;
    after: GraphSnapshot;
  }) {
    this.treeId = params.treeId;
    this.personId = params.personId;
    this.oldName = params.oldName;
    this.newName = params.newName;
    this.undoToken = params.undoToken;
    this.before = params.before;
    this.after = params.after;
  }

  static async execute(personId: string, newName: string): Promise<RenamePersonCommand | null> {
    const store = useWorkspaceStore.getState();
    const treeId = store.tree?.id;
    const person = store.persons[personId];
    if (!treeId) throw new Error('No hay árbol cargado');
    if (!person) throw new Error('Persona no encontrada');
    const oldName = person.display_name;
    if (oldName === newName) return null;
    const before = captureGraph();
    store.upsertPerson({ ...person, display_name: newName });
    try {
      const response = await updatePerson(personId, { display_name: newName });
      const current = useWorkspaceStore.getState().persons[personId] ?? person;
      useWorkspaceStore.getState().upsertPerson({
        ...current,
        ...response.person,
        position: response.person.position ?? current.position,
        display_name: response.person.display_name || newName,
      });
      const after = captureGraph();
      return new RenamePersonCommand({
        treeId,
        personId,
        oldName,
        newName,
        undoToken: response.undo_token,
        before,
        after,
      });
    } catch (error) {
      applyGraphSnapshot(before);
      throw error;
    }
  }

  async undo(): Promise<void> {
    const beforeUndo = captureGraph();
    const store = useWorkspaceStore.getState();
    const person = store.persons[this.personId];
    if (person) {
      store.upsertPerson({ ...person, display_name: this.oldName });
    }
    try {
      if (this.undoToken) {
        await undoOperation(this.treeId, this.undoToken);
      } else {
        await updatePerson(this.personId, { display_name: this.oldName });
      }
      const current = useWorkspaceStore.getState().persons[this.personId];
      if (current && current.display_name !== this.oldName) {
        useWorkspaceStore.getState().upsertPerson({ ...current, display_name: this.oldName });
      }
    } catch (error) {
      applyGraphSnapshot(beforeUndo);
      throw error;
    }
  }

  async redo(): Promise<void> {
    const beforeRedo = captureGraph();
    const store = useWorkspaceStore.getState();
    const person = store.persons[this.personId];
    if (!person) throw new Error('Persona no encontrada');
    store.upsertPerson({ ...person, display_name: this.newName });
    try {
      const response = await updatePerson(this.personId, { display_name: this.newName });
      const current = useWorkspaceStore.getState().persons[this.personId] ?? person;
      useWorkspaceStore.getState().upsertPerson({
        ...current,
        ...response.person,
        position: response.person.position ?? current.position,
        display_name: response.person.display_name || this.newName,
      });
      this.undoToken = response.undo_token;
      this.before = beforeRedo;
      this.after = captureGraph();
    } catch (error) {
      applyGraphSnapshot(beforeRedo);
      throw error;
    }
  }
}
