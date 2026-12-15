import { create } from 'zustand';
import type { components } from '@/core/api-types';

export type MediaObject = components['schemas']['MediaObject'];
export type SourceCitation = components['schemas']['SourceCitation'];

export interface MediaState {
  media: MediaObject[];
  sources: SourceCitation[];
  setMedia: (media: MediaObject[]) => void;
  setSources: (sources: SourceCitation[]) => void;
  upsertMedia: (media: MediaObject) => void;
  upsertSource: (source: SourceCitation) => void;
  reset: () => void;
}

const initialState = {
  media: [] as MediaObject[],
  sources: [] as SourceCitation[],
};

function upsertById<T extends { id: string }>(items: T[], item: T): T[] {
  const index = items.findIndex((existing) => existing.id === item.id);
  if (index === -1) return [...items, item];
  const next = items.slice();
  next[index] = item;
  return next;
}

export const useMediaStore = create<MediaState>((set) => ({
  ...initialState,

  setMedia: (media) => set({ media }),

  setSources: (sources) => set({ sources }),

  upsertMedia: (item) => set((state) => ({ media: upsertById(state.media, item) })),

  upsertSource: (item) => set((state) => ({ sources: upsertById(state.sources, item) })),

  reset: () => set({ media: [], sources: [] }),
}));
