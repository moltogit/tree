import { toast } from 'sonner';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { canvasHistory } from '@/features/canvas/history';
import { ApiError } from '@/shared/api/http';
import type { MergeCandidate } from '@/shared/api/treeApi';
import { MergePersonsCommand } from './commands';

function mergeErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    return error.detail ?? error.message ?? fallback;
  }
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

export async function mergeCandidateAction(candidate: MergeCandidate): Promise<boolean> {
  const treeId = useWorkspaceStore.getState().tree?.id ?? null;
  if (!treeId) return false;
  try {
    const command = await MergePersonsCommand.execute(
      treeId,
      candidate.person_a.id,
      candidate.person_b.id,
    );
    canvasHistory.push(command);
    if (command.undoToken) {
      toast.success('Perfiles fusionados', {
        action: {
          label: 'Deshacer',
          onClick: () => {
            void undoMergeAction(command);
          },
        },
      });
    } else {
      toast.success('Perfiles fusionados');
    }
    return true;
  } catch (error) {
    const message = mergeErrorMessage(error, 'No se pudieron fusionar los perfiles');
    toast.error(message, {
      id: `dedup-merge-error-${candidate.id}`,
      action: {
        label: 'Reintentar',
        onClick: () => {
          void mergeCandidateAction(candidate);
        },
      },
    });
    return false;
  }
}

export async function undoMergeAction(command?: MergePersonsCommand): Promise<void> {
  try {
    if (!command) {
      await canvasHistory.undo();
    } else if (canvasHistory.peekUndo() === command) {
      await canvasHistory.undo();
    } else {
      await command.undo();
    }
    toast.success('Fusión deshecha');
  } catch (error) {
    toast.error(mergeErrorMessage(error, 'No se pudo deshacer la fusión'));
  }
}
