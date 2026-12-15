import { useWorkspaceStore } from '@/core/state/workspaceStore';

export function focusPersonInCanvas(personId: string): void {
  const store = useWorkspaceStore.getState();
  store.setActiveView('canvas');
  store.selectPerson(personId);
  store.requestFocus(personId);
}
