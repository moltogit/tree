import { useEffect, useRef } from 'react';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { cancelKinshipLookup } from '@/features/analytics/kinship';
import {
  addRelative,
  deletePersonAction,
  redoLast,
  undoLast,
  unlinkLinkAction,
} from './actions';

interface ShortcutHandlers {
  fitView: () => void;
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  if (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT') {
    return true;
  }
  return Boolean(target.closest('[contenteditable="true"]'));
}

export function useCanvasShortcuts({ fitView }: ShortcutHandlers): void {
  const fitViewRef = useRef(fitView);

  useEffect(() => {
    fitViewRef.current = fitView;
  }, [fitView]);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent): void {
      const target = event.target;
      const editable = isEditableTarget(target);
      const key = event.key;
      const lower = key.toLowerCase();
      const mod = event.ctrlKey || event.metaKey;

      // Undo/Redo are the only modifier shortcuts owned by the canvas.
      if (mod && !event.altKey && lower === 'z') {
        event.preventDefault();
        if (event.shiftKey) {
          void redoLast();
        } else {
          void undoLast();
        }
        return;
      }
      if (mod && !event.altKey && lower === 'y') {
        event.preventDefault();
        void redoLast();
        return;
      }

      if (editable) {
        if (key === 'Escape') {
          const store = useWorkspaceStore.getState();
          if (store.editingPersonId) {
            store.stopEditing();
          }
        }
        return;
      }

      if (event.altKey || mod) {
        // Do not capture Ctrl/Cmd+K or other palette shortcuts.
        return;
      }

      const store = useWorkspaceStore.getState();
      const selectedPersonId = store.selectedPersonId;
      const selectedLinkId = store.selectedLinkId;

      if (key === 'Tab' && selectedPersonId) {
        event.preventDefault();
        if (!event.repeat) {
          void addRelative(selectedPersonId, 'partner');
        }
        return;
      }

      if (key === 'Enter' && selectedPersonId) {
        event.preventDefault();
        if (!event.repeat) {
          void addRelative(selectedPersonId, event.shiftKey ? 'parent' : 'child');
        }
        return;
      }

      if ((key === 'Delete' || key === 'Backspace') && !event.repeat) {
        if (selectedLinkId) {
          event.preventDefault();
          void unlinkLinkAction(selectedLinkId);
          return;
        }
        if (selectedPersonId) {
          event.preventDefault();
          void deletePersonAction(selectedPersonId);
          return;
        }
      }

      if (key === 'F2' && selectedPersonId) {
        event.preventDefault();
        if (!event.repeat) {
          store.startEditing(selectedPersonId);
        }
        return;
      }

      if (lower === 'f' && !event.repeat) {
        event.preventDefault();
        fitViewRef.current();
        return;
      }

      if (key === 'Escape') {
        if (store.editingPersonId) {
          store.stopEditing();
        } else {
          cancelKinshipLookup();
          if (store.kinshipHighlight || store.kinshipStartPersonId) {
            store.clearKinshipHighlight();
            store.setKinshipStart(null);
          }
          if (selectedLinkId) store.selectLink(null);
          if (selectedPersonId) store.selectPerson(null);
        }
      }
    }

    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);
}
