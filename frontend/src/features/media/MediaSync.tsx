import { useCallback, useEffect, useRef } from 'react';
import { useMediaStore } from '@/core/state/mediaStore';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { listMedia, listSourceCitations } from '@/shared/api/treeApi';
import { MEDIA_REFRESH_EVENT } from './events';

export function MediaSync() {
  const treeId = useWorkspaceStore((state) => state.tree?.id ?? null);
  const seqRef = useRef(0);

  const refresh = useCallback(async (id: string) => {
    const seq = ++seqRef.current;
    const [mediaResult, sourcesResult] = await Promise.allSettled([
      listMedia(id),
      listSourceCitations(id),
    ]);
    if (seq !== seqRef.current) return;
    if (mediaResult.status === 'fulfilled') {
      useMediaStore.getState().setMedia(mediaResult.value.media);
    }
    if (sourcesResult.status === 'fulfilled') {
      useMediaStore.getState().setSources(sourcesResult.value.sources);
    }
  }, []);

  useEffect(() => {
    if (!treeId) {
      seqRef.current += 1;
      useMediaStore.getState().reset();
      return;
    }
    useMediaStore.getState().reset();
    void refresh(treeId);
  }, [treeId, refresh]);

  useEffect(() => {
    const onRefresh = () => {
      if (treeId) void refresh(treeId);
    };
    window.addEventListener(MEDIA_REFRESH_EVENT, onRefresh);
    return () => window.removeEventListener(MEDIA_REFRESH_EVENT, onRefresh);
  }, [treeId, refresh]);

  return null;
}
