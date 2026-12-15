import { useSyncExternalStore } from 'react';
import { CommandManager, type HistorySnapshot } from '@/core/commands';

export const canvasHistory = new CommandManager({ limit: 100 });

export function useHistorySnapshot(): HistorySnapshot {
  return useSyncExternalStore(
    canvasHistory.subscribe,
    canvasHistory.getSnapshot,
    canvasHistory.getSnapshot,
  );
}

export function resetCanvasHistory(): void {
  canvasHistory.clear();
}
