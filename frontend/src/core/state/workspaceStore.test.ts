import { beforeEach, describe, expect, it } from 'vitest';
import { useWorkspaceStore, type KinshipHighlight } from './workspaceStore';

const HIGHLIGHT: KinshipHighlight = {
  personAId: 'p1',
  personBId: 'p2',
  relationship: 'Hermano',
  description: 'Ana y Beto son hermanos.',
  degree: 1,
  pathPersonIds: ['p1', 'p2'],
  pathLinkIds: ['l1'],
};

describe('workspaceStore analytics state', () => {
  beforeEach(() => {
    useWorkspaceStore.getState().resetWorkspace();
  });

  it('starts on canvas with no kinship state', () => {
    const state = useWorkspaceStore.getState();
    expect(state.activeView).toBe('canvas');
    expect(state.kinshipHighlight).toBeNull();
    expect(state.kinshipStartPersonId).toBeNull();
  });

  it('stores, clears and resets kinship highlight and start person', () => {
    useWorkspaceStore.getState().setKinshipStart('p1');
    expect(useWorkspaceStore.getState().kinshipStartPersonId).toBe('p1');

    useWorkspaceStore.getState().setKinshipHighlight(HIGHLIGHT);
    expect(useWorkspaceStore.getState().kinshipHighlight).toEqual(HIGHLIGHT);

    useWorkspaceStore.getState().clearKinshipHighlight();
    expect(useWorkspaceStore.getState().kinshipHighlight).toBeNull();

    useWorkspaceStore.getState().setKinshipHighlight(HIGHLIGHT);
    useWorkspaceStore.getState().resetWorkspace();
    const reset = useWorkspaceStore.getState();
    expect(reset.kinshipHighlight).toBeNull();
    expect(reset.kinshipStartPersonId).toBeNull();
    expect(reset.activeView).toBe('canvas');
  });

  it('switches active view and clears kinship state when leaving canvas', () => {
    useWorkspaceStore.getState().setKinshipStart('p1');
    useWorkspaceStore.getState().setKinshipHighlight(HIGHLIGHT);

    useWorkspaceStore.getState().setActiveView('timeline');
    expect(useWorkspaceStore.getState().activeView).toBe('timeline');
    expect(useWorkspaceStore.getState().kinshipHighlight).toBeNull();
    expect(useWorkspaceStore.getState().kinshipStartPersonId).toBeNull();

    useWorkspaceStore.getState().setKinshipStart('p2');
    useWorkspaceStore.getState().setKinshipHighlight(HIGHLIGHT);
    useWorkspaceStore.getState().setActiveView('origins');
    expect(useWorkspaceStore.getState().activeView).toBe('origins');
    expect(useWorkspaceStore.getState().kinshipHighlight).toBeNull();
    expect(useWorkspaceStore.getState().kinshipStartPersonId).toBeNull();

    useWorkspaceStore.getState().setActiveView('canvas');
    expect(useWorkspaceStore.getState().activeView).toBe('canvas');
  });
});
