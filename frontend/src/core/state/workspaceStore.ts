import { create } from 'zustand';
import type { components } from '@/core/api-types';

export type Tree = components['schemas']['Tree'];
export type Person = components['schemas']['Person'];
export type Union = components['schemas']['Union'];
export type Link = components['schemas']['Link'];
export type SubgraphResponse = components['schemas']['SubgraphResponse'];

export interface FocusRequest {
  personId: string;
  nonce: number;
}

export interface Position {
  x: number;
  y: number;
}

export interface KinshipHighlight {
  personAId: string;
  personBId: string;
  relationship: string;
  description: string;
  degree: number | null;
  pathPersonIds: string[];
  pathLinkIds: string[];
}

export type ActiveView = 'canvas' | 'timeline' | 'origins';

export interface WorkspaceState {
  tree: Tree | null;
  persons: Record<string, Person>;
  unions: Record<string, Union>;
  links: Record<string, Link>;
  selectedPersonId: string | null;
  selectedLinkId: string | null;
  inspectorPersonId: string | null;
  editingPersonId: string | null;
  focusRequest: FocusRequest | null;
  kinshipHighlight: KinshipHighlight | null;
  kinshipStartPersonId: string | null;
  activeView: ActiveView;
  setTree: (tree: Tree | null) => void;
  setGraph: (subgraph: SubgraphResponse) => void;
  upsertPerson: (person: Person) => void;
  setPositions: (positions: Record<string, Position>) => void;
  removePersonLocal: (personId: string) => void;
  upsertUnion: (union: Union) => void;
  removeUnionLocal: (unionId: string) => void;
  upsertLink: (link: Link) => void;
  removeLinkLocal: (linkId: string) => void;
  selectPerson: (personId: string | null) => void;
  selectLink: (linkId: string | null) => void;
  openInspector: (personId: string) => void;
  closeInspector: () => void;
  startEditing: (personId: string) => void;
  stopEditing: () => void;
  requestFocus: (personId: string) => void;
  setKinshipHighlight: (highlight: KinshipHighlight | null) => void;
  clearKinshipHighlight: () => void;
  setKinshipStart: (personId: string | null) => void;
  setActiveView: (view: ActiveView) => void;
  resetWorkspace: () => void;
}

const initialState = {
  tree: null as Tree | null,
  persons: {} as Record<string, Person>,
  unions: {} as Record<string, Union>,
  links: {} as Record<string, Link>,
  selectedPersonId: null as string | null,
  selectedLinkId: null as string | null,
  inspectorPersonId: null as string | null,
  editingPersonId: null as string | null,
  focusRequest: null as FocusRequest | null,
  kinshipHighlight: null as KinshipHighlight | null,
  kinshipStartPersonId: null as string | null,
  activeView: 'canvas' as ActiveView,
};

function indexById<T extends { id: string }>(items: T[]): Record<string, T> {
  return Object.fromEntries(items.map((item) => [item.id, item]));
}

let focusNonce = 0;

export const useWorkspaceStore = create<WorkspaceState>((set) => ({
  ...initialState,

  setTree: (tree) => set({ tree }),

  setGraph: (subgraph) =>
    set((state) => ({
      tree: subgraph.tree,
      persons: indexById(subgraph.persons),
      unions: indexById(subgraph.unions),
      links: indexById(subgraph.links),
      selectedPersonId:
        state.selectedPersonId && subgraph.persons.some((p) => p.id === state.selectedPersonId)
          ? state.selectedPersonId
          : null,
      inspectorPersonId:
        state.inspectorPersonId && subgraph.persons.some((p) => p.id === state.inspectorPersonId)
          ? state.inspectorPersonId
          : null,
    })),

  upsertPerson: (person) =>
    set((state) => ({
      persons: { ...state.persons, [person.id]: person },
    })),

  setPositions: (positions) =>
    set((state) => {
      const persons = { ...state.persons };
      for (const [personId, position] of Object.entries(positions)) {
        const current = persons[personId];
        if (!current) continue;
        persons[personId] = { ...current, position };
      }
      return { persons };
    }),

  removePersonLocal: (personId) =>
    set((state) => {
      const persons = { ...state.persons };
      delete persons[personId];
      const links = Object.fromEntries(
        Object.entries(state.links).filter(
          ([, link]) =>
            link.source_person_id !== personId && link.target_person_id !== personId,
        ),
      );
      const unions = Object.fromEntries(
        Object.entries(state.unions).map(([id, union]) => [
          id,
          {
            ...union,
            partners: union.partners.filter((partnerId) => partnerId !== personId),
            children: union.children.filter((childId) => childId !== personId),
          },
        ]),
      );
      return {
        persons,
        links,
        unions,
        selectedPersonId: state.selectedPersonId === personId ? null : state.selectedPersonId,
        inspectorPersonId:
          state.inspectorPersonId === personId ? null : state.inspectorPersonId,
        editingPersonId: state.editingPersonId === personId ? null : state.editingPersonId,
      };
    }),

  upsertUnion: (union) =>
    set((state) => ({
      unions: { ...state.unions, [union.id]: union },
    })),

  removeUnionLocal: (unionId) =>
    set((state) => {
      const unions = { ...state.unions };
      delete unions[unionId];
      return { unions };
    }),

  upsertLink: (link) =>
    set((state) => ({
      links: { ...state.links, [link.id]: link },
    })),

  removeLinkLocal: (linkId) =>
    set((state) => {
      const links = { ...state.links };
      delete links[linkId];
      return {
        links,
        selectedLinkId: state.selectedLinkId === linkId ? null : state.selectedLinkId,
      };
    }),

  selectPerson: (personId) => set({ selectedPersonId: personId, selectedLinkId: null }),

  selectLink: (linkId) => set({ selectedLinkId: linkId, selectedPersonId: null }),

  openInspector: (personId) =>
    set({ inspectorPersonId: personId, selectedPersonId: personId, selectedLinkId: null }),

  closeInspector: () => set({ inspectorPersonId: null }),

  startEditing: (personId) =>
    set({ editingPersonId: personId, selectedPersonId: personId, selectedLinkId: null }),

  stopEditing: () => set({ editingPersonId: null }),

  requestFocus: (personId) =>
    set(() => {
      focusNonce += 1;
      return {
        selectedPersonId: personId,
        selectedLinkId: null,
        focusRequest: { personId, nonce: focusNonce },
      };
    }),

  setKinshipHighlight: (highlight) => set({ kinshipHighlight: highlight }),

  clearKinshipHighlight: () => set({ kinshipHighlight: null }),

  setKinshipStart: (personId) => set({ kinshipStartPersonId: personId }),

  setActiveView: (view) =>
    set(
      view !== 'canvas'
        ? { activeView: view, kinshipHighlight: null, kinshipStartPersonId: null }
        : { activeView: view },
    ),

  resetWorkspace: () => set({ ...initialState }),
}));
