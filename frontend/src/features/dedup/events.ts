export const DEDUP_REFRESH_EVENT = 'tree:dedup-refresh';

export function notifyDedupChanged(): void {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new Event(DEDUP_REFRESH_EVENT));
  }
}
