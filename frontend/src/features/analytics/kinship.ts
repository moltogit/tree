import { toast } from 'sonner';
import { useWorkspaceStore, type KinshipHighlight } from '@/core/state/workspaceStore';
import { ApiError } from '@/shared/api/http';
import { getKinship } from '@/shared/api/treeApi';

let activeController: AbortController | null = null;
let activeToken = 0;

function isAbortError(error: unknown): boolean {
  return error instanceof Error && (error.name === 'AbortError' || /abort/i.test(error.message));
}

function kinshipErrorMessage(error: unknown): string | null {
  if (error instanceof ApiError) return error.detail ?? error.message;
  if (error instanceof Error && error.message) return error.message;
  return null;
}

export function cancelKinshipLookup(): void {
  activeToken += 1;
  if (activeController) {
    activeController.abort();
    activeController = null;
  }
}

async function requestKinship(
  treeId: string,
  personAId: string,
  personBId: string,
): Promise<KinshipHighlight | null> {
  cancelKinshipLookup();
  const token = activeToken;
  const controller = new AbortController();
  activeController = controller;
  try {
    const response = await getKinship(treeId, personAId, personBId, controller.signal);
    if (token !== activeToken || controller.signal.aborted) return null;
    return {
      personAId: response.person_a_id,
      personBId: response.person_b_id,
      relationship: response.relationship,
      description: response.description,
      degree: response.degree,
      pathPersonIds: response.path_person_ids,
      pathLinkIds: response.path_link_ids,
    };
  } catch (error) {
    if (token !== activeToken || controller.signal.aborted || isAbortError(error)) {
      return null;
    }
    throw error;
  } finally {
    if (activeController === controller) activeController = null;
  }
}

/**
 * Handles Shift+Click on a person node:
 * 1) first click arms the starting person, 2) clicking the same person cancels,
 * 3) clicking a different person requests the exact kinship path.
 */
export async function handleKinshipShiftClick(nodeId: string): Promise<void> {
  const store = useWorkspaceStore.getState();
  const startId = store.kinshipStartPersonId;

  if (startId === nodeId) {
    cancelKinshipLookup();
    store.setKinshipStart(null);
    store.clearKinshipHighlight();
    return;
  }

  if (!startId) {
    cancelKinshipLookup();
    store.clearKinshipHighlight();
    store.setKinshipStart(nodeId);
    return;
  }

  const treeId = store.tree?.id ?? null;
  cancelKinshipLookup();
  store.setKinshipStart(null);
  store.clearKinshipHighlight();

  if (!treeId) {
    toast.error('El árbol todavía no está listo');
    return;
  }

  try {
    const highlight = await requestKinship(treeId, startId, nodeId);
    if (!highlight) return;
    const current = useWorkspaceStore.getState();
    if (current.activeView !== 'canvas') return;
    current.setKinshipHighlight(highlight);
  } catch (error) {
    const detail = kinshipErrorMessage(error);
    if (detail) {
      toast.error('No se pudo calcular el parentesco', {
        id: 'kinship-error',
        description: detail,
      });
    } else {
      toast.error('No se pudo calcular el parentesco', { id: 'kinship-error' });
    }
  }
}
