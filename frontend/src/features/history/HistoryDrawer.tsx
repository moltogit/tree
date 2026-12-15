import { useCallback, useEffect, useRef, useState } from 'react';
import { Download, History as HistoryIcon, Loader2, RotateCcw, X } from 'lucide-react';
import { toast } from 'sonner';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { ApiError } from '@/shared/api/http';
import {
  createSnapshot,
  exportGedcom,
  getSubgraph,
  listSnapshots,
  restoreSnapshot,
  type Snapshot,
} from '@/shared/api/treeApi';
import { downloadGedcomFile } from './actions';
import { HISTORY_REFRESH_EVENT } from './events';

function historyErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.detail ?? error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function formatSnapshotDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  try {
    return date.toLocaleString('es', { dateStyle: 'medium', timeStyle: 'short' });
  } catch {
    return date.toLocaleString();
  }
}

export function HistoryDrawer() {
  const treeId = useWorkspaceStore((state) => state.tree?.id ?? null);
  const [open, setOpen] = useState(false);
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [restoringId, setRestoringId] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const loadSeqRef = useRef(0);

  const refreshSnapshots = useCallback(async (id: string | null) => {
    if (!id) {
      setSnapshots([]);
      return;
    }
    const seq = ++loadSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const response = await listSnapshots(id);
      if (seq !== loadSeqRef.current) return;
      setSnapshots(response.snapshots);
    } catch (caught) {
      if (seq !== loadSeqRef.current) return;
      const message = historyErrorMessage(caught, 'No se pudo cargar el historial');
      setError(message);
      toast.error(message, {
        id: 'history-list-error',
        action: {
          label: 'Reintentar',
          onClick: () => {
            void refreshSnapshots(id);
          },
        },
      });
    } finally {
      if (seq === loadSeqRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!open || !treeId) return;
    const timer = window.setTimeout(() => {
      void refreshSnapshots(treeId);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [open, treeId, refreshSnapshots]);

  useEffect(() => {
    const onRefresh = () => {
      if (open && treeId) void refreshSnapshots(treeId);
    };
    window.addEventListener(HISTORY_REFRESH_EVENT, onRefresh);
    return () => window.removeEventListener(HISTORY_REFRESH_EVENT, onRefresh);
  }, [open, treeId, refreshSnapshots]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open]);

  async function handleRestore(snapshot: Snapshot) {
    if (!treeId || restoringId) return;
    setRestoringId(snapshot.id);
    try {
      await restoreSnapshot(treeId, snapshot.id);
      const subgraph = await getSubgraph(treeId);
      useWorkspaceStore.getState().setGraph(subgraph);
      toast.success('Snapshot restaurado');
      await refreshSnapshots(treeId);
    } catch (caught) {
      toast.error(historyErrorMessage(caught, 'No se pudo restaurar el snapshot'), {
        id: 'snapshot-restore-error',
        action: {
          label: 'Reintentar',
          onClick: () => {
            void handleRestore(snapshot);
          },
        },
      });
    } finally {
      setRestoringId(null);
    }
  }

  async function handleCreateSnapshot() {
    if (!treeId || creating) return;
    setCreating(true);
    try {
      await createSnapshot(treeId, { label: 'Manual', reason: 'snapshot manual' });
      toast.success('Snapshot creado');
      await refreshSnapshots(treeId);
    } catch (caught) {
      toast.error(historyErrorMessage(caught, 'No se pudo crear el snapshot'), {
        id: 'snapshot-create-error',
        action: {
          label: 'Reintentar',
          onClick: () => {
            void handleCreateSnapshot();
          },
        },
      });
    } finally {
      setCreating(false);
    }
  }

  async function handleExportGedcom() {
    if (!treeId || exporting) return;
    setExporting(true);
    try {
      const response = await exportGedcom(treeId);
      downloadGedcomFile(response);
      toast.success('GEDCOM exportado');
    } catch (caught) {
      toast.error(historyErrorMessage(caught, 'No se pudo exportar el GEDCOM'), {
        id: 'gedcom-export-error',
        action: {
          label: 'Reintentar',
          onClick: () => {
            void handleExportGedcom();
          },
        },
      });
    } finally {
      setExporting(false);
    }
  }

  return (
    <>
      <button
        type="button"
        data-testid="history-button"
        aria-label="Historial"
        aria-expanded={open}
        aria-haspopup="dialog"
        disabled={!treeId}
        title={treeId ? 'Historial de versiones' : 'Cargando tu árbol…'}
        onClick={() => setOpen((value) => !value)}
        className="inline-flex items-center gap-1.5 rounded-full border border-stone-200/90 bg-white/90 px-3 py-1.5 text-xs font-medium text-stone-600 shadow-sm backdrop-blur-sm transition-colors hover:bg-white hover:text-stone-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400 disabled:cursor-not-allowed disabled:opacity-50"
      >
        <HistoryIcon className="size-3.5" aria-hidden="true" />
        <span>Historial</span>
      </button>

      {open ? (
        <aside
          data-testid="history-drawer"
          role="dialog"
          aria-label="Historial de versiones"
          className="fixed inset-y-0 right-0 z-40 flex w-[min(22rem,100vw)] flex-col border-l border-stone-200/90 bg-white/95 shadow-[-8px_0_28px_rgba(28,25,23,0.08)] backdrop-blur-sm"
        >
          <header className="flex items-center justify-between gap-3 border-b border-stone-100 px-4 py-3">
            <h2 className="text-sm font-semibold tracking-tight text-stone-800">
              Historial de versiones
            </h2>
            <button
              type="button"
              data-testid="close-history"
              aria-label="Cerrar historial"
              onClick={() => setOpen(false)}
              className="rounded-lg p-1.5 text-stone-400 transition-colors hover:bg-stone-100 hover:text-stone-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400"
            >
              <X className="size-4" aria-hidden="true" />
            </button>
          </header>

          <div className="flex-1 overflow-y-auto px-4 py-3">
            {error ? (
              <div
                role="alert"
                className="mb-3 rounded-xl border border-rose-100 bg-rose-50 px-3 py-2 text-xs text-rose-700"
              >
                {error}
              </div>
            ) : null}

            {loading && snapshots.length === 0 ? (
              <div
                role="status"
                className="flex items-center justify-center gap-2 py-10 text-xs text-stone-400"
              >
                <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
                <span>Cargando snapshots…</span>
              </div>
            ) : snapshots.length === 0 ? (
              <div
                data-testid="history-empty"
                className="rounded-xl border border-dashed border-stone-200 px-3 py-8 text-center text-xs text-stone-400"
              >
                Todavía no hay snapshots. Creá uno para poder volver a este estado.
              </div>
            ) : (
              <ul className="space-y-2">
                {snapshots.map((snapshot) => {
                  const title = snapshot.label || snapshot.reason || 'Snapshot';
                  const isRestoring = restoringId === snapshot.id;
                  return (
                    <li
                      key={snapshot.id}
                      data-testid={`snapshot-item-${snapshot.id}`}
                      className="rounded-xl border border-stone-200/90 bg-white px-3 py-2.5 shadow-[0_1px_2px_rgba(28,25,23,0.03)]"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="truncate text-xs font-semibold text-stone-800">
                            {title}
                          </p>
                          {snapshot.label && snapshot.reason ? (
                            <p className="truncate text-[11px] text-stone-400">
                              {snapshot.reason}
                            </p>
                          ) : null}
                          <p className="mt-0.5 text-[11px] tabular-nums text-stone-400">
                            {formatSnapshotDate(snapshot.created_at)}
                          </p>
                          <p className="mt-0.5 text-[11px] text-stone-500">
                            {snapshot.person_count} personas / {snapshot.union_count} uniones
                          </p>
                        </div>
                        <button
                          type="button"
                          data-testid={`restore-snapshot-${snapshot.id}`}
                          disabled={restoringId !== null}
                          aria-label={`Restaurar ${title}`}
                          onClick={() => {
                            void handleRestore(snapshot);
                          }}
                          className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-stone-200 bg-white px-2 py-1 text-[11px] font-medium text-stone-600 transition-colors hover:border-stone-300 hover:bg-stone-50 hover:text-stone-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          {isRestoring ? (
                            <Loader2 className="size-3 animate-spin" aria-hidden="true" />
                          ) : (
                            <RotateCcw className="size-3" aria-hidden="true" />
                          )}
                          <span>Restaurar</span>
                        </button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          <footer className="space-y-2 border-t border-stone-100 px-4 py-3">
            <button
              type="button"
              data-testid="create-snapshot-button"
              disabled={!treeId || creating}
              onClick={() => {
                void handleCreateSnapshot();
              }}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 py-2 text-xs font-medium text-stone-700 transition-colors hover:bg-stone-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {creating ? (
                <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <HistoryIcon className="size-3.5" aria-hidden="true" />
              )}
              <span>Crear snapshot</span>
            </button>
            <button
              type="button"
              data-testid="export-gedcom"
              disabled={!treeId || exporting}
              onClick={() => {
                void handleExportGedcom();
              }}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-stone-200 bg-white px-3 py-2 text-xs font-medium text-stone-600 transition-colors hover:bg-stone-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {exporting ? (
                <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <Download className="size-3.5" aria-hidden="true" />
              )}
              <span>Exportar GEDCOM</span>
            </button>
          </footer>
        </aside>
      ) : null}
    </>
  );
}
