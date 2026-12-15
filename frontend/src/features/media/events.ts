export const MEDIA_REFRESH_EVENT = 'tree:media-refresh';

export function notifyMediaChanged(): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new Event(MEDIA_REFRESH_EVENT));
}
