import { useCallback, useEffect, useRef, useState } from 'react';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import {
  listResolutionCandidates,
  type MergeCandidate,
} from '@/shared/api/treeApi';
import { DEDUP_REFRESH_EVENT } from './events';

const GRAPH_DEBOUNCE_MS = 400;
const DEDUP_THRESHOLD = 0.75;
const DEDUP_LIMIT = 20;

export interface UseDedupCandidatesResult {
  candidates: MergeCandidate[];
  loading: boolean;
  refresh: () => Promise<void>;
}

export function useDedupCandidates(treeId: string | null): UseDedupCandidatesResult {
  const [candidates, setCandidates] = useState<MergeCandidate[]>([]);
  const [loading, setLoading] = useState(false);
  const requestSeqRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const refresh = useCallback(async (): Promise<void> => {
    if (!treeId) {
      requestSeqRef.current += 1;
      if (mountedRef.current) {
        setCandidates([]);
        setLoading(false);
      }
      return;
    }
    const seq = ++requestSeqRef.current;
    if (mountedRef.current) setLoading(true);
    try {
      const response = await listResolutionCandidates(treeId, {
        threshold: DEDUP_THRESHOLD,
        limit: DEDUP_LIMIT,
      });
      if (seq !== requestSeqRef.current || !mountedRef.current) return;
      setCandidates(response.candidates ?? []);
    } catch {
      if (seq !== requestSeqRef.current || !mountedRef.current) return;
      setCandidates([]);
    } finally {
      if (seq === requestSeqRef.current && mountedRef.current) {
        setLoading(false);
      }
    }
  }, [treeId]);

  useEffect(() => {
    if (!treeId) return;

    let debounceTimer: number | null = null;
    const clearTimer = () => {
      if (debounceTimer !== null) {
        window.clearTimeout(debounceTimer);
        debounceTimer = null;
      }
    };
    const refreshNow = () => {
      clearTimer();
      void refresh();
    };
    const scheduleRefresh = () => {
      clearTimer();
      debounceTimer = window.setTimeout(() => {
        debounceTimer = null;
        void refresh();
      }, GRAPH_DEBOUNCE_MS);
    };

    const initialTimer = window.setTimeout(() => {
      void refresh();
    }, 0);

    const unsubscribe = useWorkspaceStore.subscribe((state, previousState) => {
      if (state.tree?.id !== previousState.tree?.id) return;
      if (state.persons !== previousState.persons || state.links !== previousState.links) {
        scheduleRefresh();
      }
    });
    window.addEventListener(DEDUP_REFRESH_EVENT, refreshNow);

    return () => {
      clearTimer();
      window.clearTimeout(initialTimer);
      unsubscribe();
      window.removeEventListener(DEDUP_REFRESH_EVENT, refreshNow);
      requestSeqRef.current += 1;
    };
  }, [treeId, refresh]);

  return {
    candidates: treeId ? candidates : [],
    loading: treeId ? loading : false,
    refresh,
  };
}
