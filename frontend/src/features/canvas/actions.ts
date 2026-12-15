import { toast } from 'sonner';
import type { DropSide, RelationKind, XYPosition } from '@/core/commands/relations';
import { findFreePosition, validateDrop } from '@/core/commands/relations';
import {
  useWorkspaceStore,
  type Person,
  type SubgraphResponse,
} from '@/core/state/workspaceStore';
import { ApiError } from '@/shared/api/http';
import {
  createTree,
  getSubgraph,
  listTrees,
  updatePerson,
  type UpdatePersonRequest,
} from '@/shared/api/treeApi';
import {
  CreateLinkCommand,
  DeletePersonCommand,
  QuickCreateCommand,
  RenamePersonCommand,
  UnlinkCommand,
} from './commands';
import { canvasHistory } from './history';
import { getRenderedPosition } from './layout';

export function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    if (error.code === 'ancestry_cycle') return 'Ciclo ancestral';
    return error.detail || error.message || fallback;
  }
  if (error && typeof error === 'object' && 'code' in error) {
    if ((error as { code?: unknown }).code === 'ancestry_cycle') return 'Ciclo ancestral';
  }
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

/** Zero-config boot: reuse the first tree or create it, then load its subgraph. */
export async function bootstrapWorkspace(): Promise<SubgraphResponse> {
  const { trees } = await listTrees();
  let tree = trees[0];
  if (!tree) {
    const created = await createTree();
    tree = created.tree;
  }
  return getSubgraph(tree.id);
}

function resolvePosition(person: Person): XYPosition {
  return (
    person.position ??
    getRenderedPosition(person.id) ?? { x: 0, y: 0 }
  );
}

export async function addRelative(
  sourceId: string,
  relationKind: RelationKind,
  fixedPosition?: XYPosition,
): Promise<void> {
  const store = useWorkspaceStore.getState();
  const tree = store.tree;
  const source = store.persons[sourceId];
  if (!tree || !source) return;

  const position =
    fixedPosition ??
    findFreePosition(
      resolvePosition(source),
      relationKind,
      Object.values(store.persons)
        .filter((person) => person.id !== sourceId)
        .map(resolvePosition),
    );

  try {
    const command = await QuickCreateCommand.execute(tree.id, {
      display_name: 'Sin nombre',
      position,
      relative_to_person_id: sourceId,
      relation_kind: relationKind,
    });
    canvasHistory.push(command);
  } catch (error) {
    toast.error(errorMessage(error, 'No se pudo crear la persona'));
  }
}

export async function renamePersonInline(personId: string, name: string): Promise<boolean> {
  const trimmed = name.trim();
  if (!trimmed) return false;
  try {
    const command = await RenamePersonCommand.execute(personId, trimmed);
    if (command) canvasHistory.push(command);
    return true;
  } catch (error) {
    toast.error(errorMessage(error, 'No se pudo renombrar la persona'));
    return false;
  }
}

/** Optimistic inline field edit for the compact controls rendered on each card. */
export async function updatePersonInline(
  personId: string,
  changes: UpdatePersonRequest,
): Promise<boolean> {
  const store = useWorkspaceStore.getState();
  const before = store.persons[personId];
  if (!before) return false;
  store.upsertPerson({ ...before, ...changes } as Person);
  try {
    const response = await updatePerson(personId, changes);
    const current = useWorkspaceStore.getState().persons[personId];
    if (current) {
      useWorkspaceStore.getState().upsertPerson({
        ...current,
        ...response.person,
      });
    }
    return true;
  } catch (error) {
    const current = useWorkspaceStore.getState().persons[personId];
    if (current) {
      useWorkspaceStore.getState().upsertPerson(before);
    }
    toast.error(errorMessage(error, 'No se pudo guardar el cambio'));
    return false;
  }
}

export async function deletePersonAction(personId: string): Promise<void> {
  try {
    const command = await DeletePersonCommand.execute(personId);
    canvasHistory.push(command);
    toast('Persona eliminada', {
      action: {
        label: 'Deshacer',
        onClick: () => {
          void undoLast();
        },
      },
    });
  } catch (error) {
    toast.error(errorMessage(error, 'No se pudo eliminar la persona'));
  }
}

export async function unlinkLinkAction(linkId: string): Promise<void> {
  const tree = useWorkspaceStore.getState().tree;
  if (!tree) return;
  try {
    const command = await UnlinkCommand.execute(tree.id, linkId);
    canvasHistory.push(command);
    toast('Relación desvinculada', {
      action: {
        label: 'Deshacer',
        onClick: () => {
          void undoLast();
        },
      },
    });
  } catch (error) {
    toast.error(errorMessage(error, 'No se pudo desvincular'));
  }
}

export async function connectPeople(params: {
  sourceId: string;
  sourceHandle?: string | null;
  targetId: string;
  targetHandle?: string | null;
  dropSide?: DropSide | null;
}): Promise<boolean> {
  const store = useWorkspaceStore.getState();
  const tree = store.tree;
  if (!tree) return false;
  const validation = validateDrop(store.links, params);
  if (!validation.valid) {
    toast.error(validation.reason ?? 'Relación inválida');
    return false;
  }
  try {
    const command = await CreateLinkCommand.execute(tree.id, validation.proposal);
    canvasHistory.push(command);
    return true;
  } catch (error) {
    toast.error(errorMessage(error, 'No se pudo crear el vínculo'));
    return false;
  }
}

export async function persistPersonPosition(
  personId: string,
  position: XYPosition,
): Promise<void> {
  const store = useWorkspaceStore.getState();
  const person = store.persons[personId];
  if (!person) return;
  const previous = person.position;
  store.upsertPerson({ ...person, position });
  try {
    const response = await updatePerson(personId, { position });
    const current = useWorkspaceStore.getState().persons[personId];
    if (current) {
      useWorkspaceStore.getState().upsertPerson({
        ...current,
        ...response.person,
        position: response.person.position ?? position,
      });
    }
  } catch (error) {
    const current = useWorkspaceStore.getState().persons[personId];
    if (current) {
      useWorkspaceStore.getState().upsertPerson({ ...current, position: previous });
    }
    toast.error(errorMessage(error, 'No se pudo guardar la posición'));
  }
}

/** Persists every node position produced by an automatic layout action. */
export async function persistLayoutPositions(
  positions: Record<string, XYPosition>,
): Promise<boolean> {
  const entries = Object.entries(positions);
  if (entries.length === 0) return true;
  const results = await Promise.allSettled(
    entries.map(async ([personId, position]) => {
      const response = await updatePerson(personId, { position });
      const current = useWorkspaceStore.getState().persons[personId];
      if (current) {
        useWorkspaceStore.getState().upsertPerson({
          ...current,
          ...response.person,
          position: response.person.position ?? position,
        });
      }
    }),
  );
  const failed = results.some((result) => result.status === 'rejected');
  if (failed) {
    toast.error('No se pudo guardar la nueva distribución');
  }
  return !failed;
}

export async function undoLast(): Promise<void> {
  try {
    await canvasHistory.undo();
  } catch (error) {
    toast.error(errorMessage(error, 'No se pudo deshacer'));
  }
}

export async function redoLast(): Promise<void> {
  try {
    await canvasHistory.redo();
  } catch (error) {
    toast.error(errorMessage(error, 'No se pudo rehacer'));
  }
}
