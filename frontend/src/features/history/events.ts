export const HISTORY_REFRESH_EVENT = 'tree:history-refresh';

export function notifyHistoryChanged(): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new Event(HISTORY_REFRESH_EVENT));
}
