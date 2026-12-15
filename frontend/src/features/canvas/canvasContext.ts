import { createContext, useContext } from 'react';
import type { RelationKind } from '@/core/commands/relations';
import type { Person } from '@/core/state/workspaceStore';

export interface DragFeedback {
  sourceId: string;
  sourceHandle: string | null;
  targetId: string;
  valid: boolean;
  reason: string | null;
}

export interface CanvasActionHandlers {
  onStartEditing: (personId: string) => void;
  onOpenInspector: (personId: string) => void;
  onAddRelative: (personId: string, relationKind: RelationKind) => void;
  onDeletePerson: (personId: string) => void;
}

export const CanvasActionsContext = createContext<CanvasActionHandlers | null>(null);

export const DragFeedbackContext = createContext<DragFeedback | null>(null);

export function useCanvasActions(): CanvasActionHandlers {
  const context = useContext(CanvasActionsContext);
  if (!context) {
    throw new Error('useCanvasActions must be used inside CanvasActionsContext');
  }
  return context;
}

export function useDragFeedback(): DragFeedback | null {
  return useContext(DragFeedbackContext);
}

export type PersonNodeData = {
  person: Person;
  isRoot: boolean;
  isEditing: boolean;
};
