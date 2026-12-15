import { createCommandId, type Command } from '@/core/commands';
import {
  useWorkspaceStore,
  type Link,
  type Person,
  type Tree,
  type Union,
} from '@/core/state/workspaceStore';
import {
  getSubgraph,
  mergePersons,
  undoOperation,
  type MergePersonsResponse,
} from '@/shared/api/treeApi';
import { notifyDedupChanged } from './events';

interface GraphSnapshot {
  tree: Tree | null;
  persons: Record<string, Person>;
  unions: Record<string, Union>;
  links: Record<string, Link>;
}

function captureGraph(): GraphSnapshot {
  const state = useWorkspaceStore.getState();
  return {
    tree: state.tree,
    persons: { ...state.persons },
    unions: { ...state.unions },
    links: { ...state.links },
  };
}

function applyGraphSnapshot(snapshot: GraphSnapshot): void {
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

function applyMergeFallback(response: MergePersonsResponse): void {
  const store = useWorkspaceStore.getState();
  store.upsertPerson(response.primary_person);
  store.removePersonLocal(response.secondary_person_id);
}

async function reloadGraphAfterMerge(
  treeId: string,
  response: MergePersonsResponse,
): Promise<void> {
  try {
    const subgraph = await getSubgraph(treeId);
    useWorkspaceStore.getState().setGraph(subgraph);
  } catch {
    applyMergeFallback(response);
  }
}

async function reloadGraphOrRestore(treeId: string, snapshot: GraphSnapshot): Promise<void> {
  try {
    const subgraph = await getSubgraph(treeId);
    useWorkspaceStore.getState().setGraph(subgraph);
  } catch {
    applyGraphSnapshot(snapshot);
  }
}

export class MergePersonsCommand implements Command {
  readonly id = createCommandId('merge-persons');
  readonly type = 'merge_persons';
  readonly label = 'Fusionar perfiles';
  treeId: string;
  primaryPersonId: string;
  secondaryPersonId: string;
  undoToken: string | null;
  before: GraphSnapshot;
  after: GraphSnapshot;

  private constructor(params: {
    treeId: string;
    primaryPersonId: string;
    secondaryPersonId: string;
    undoToken: string | null;
    before: GraphSnapshot;
    after: GraphSnapshot;
  }) {
    this.treeId = params.treeId;
    this.primaryPersonId = params.primaryPersonId;
    this.secondaryPersonId = params.secondaryPersonId;
    this.undoToken = params.undoToken;
    this.before = params.before;
    this.after = params.after;
  }

  static async execute(
    treeId: string,
    primaryPersonId: string,
    secondaryPersonId: string,
  ): Promise<MergePersonsCommand> {
    const before = captureGraph();
    const response = await mergePersons(treeId, {
      primary_person_id: primaryPersonId,
      secondary_person_id: secondaryPersonId,
    });
    await reloadGraphAfterMerge(treeId, response);
    const after = captureGraph();
    notifyDedupChanged();
    return new MergePersonsCommand({
      treeId,
      primaryPersonId,
      secondaryPersonId,
      undoToken: response.undo_token,
      before,
      after,
    });
  }

  async undo(): Promise<void> {
    if (!this.undoToken) {
      throw new Error('La fusión no se puede deshacer');
    }
    const beforeUndo = captureGraph();
    try {
      await undoOperation(this.treeId, this.undoToken);
      await reloadGraphOrRestore(this.treeId, this.before);
      notifyDedupChanged();
    } catch (error) {
      applyGraphSnapshot(beforeUndo);
      throw error;
    }
  }

  async redo(): Promise<void> {
    const beforeRedo = captureGraph();
    try {
      const response = await mergePersons(this.treeId, {
        primary_person_id: this.primaryPersonId,
        secondary_person_id: this.secondaryPersonId,
      });
      this.undoToken = response.undo_token;
      await reloadGraphAfterMerge(this.treeId, response);
      this.before = beforeRedo;
      this.after = captureGraph();
      notifyDedupChanged();
    } catch (error) {
      applyGraphSnapshot(beforeRedo);
      throw error;
    }
  }
}
