import { useEffect, useState } from 'react';
import { Loader2, MapPin, RefreshCw, UserRound } from 'lucide-react';
import { useWorkspaceStore, type Person } from '@/core/state/workspaceStore';
import { getOrigins, type OriginAggregate } from '@/shared/api/treeApi';
import { describeAnalyticsError } from './errors';
import { ExternalSearchPanel } from './ExternalSearchPanel';
import { focusPersonInCanvas } from './navigation';

type OriginsState =
  | { status: 'loading' }
  | { status: 'ready'; origins: OriginAggregate[]; total: number }
  | { status: 'error'; message: string };

function personChipLabel(personId: string, persons: Record<string, Person>): string {
  const name = persons[personId]?.display_name.trim();
  if (name) return name;
  return `Persona ${personId.slice(0, 8)}`;
}

export function OriginsView() {
  const treeId = useWorkspaceStore((state) => state.tree?.id ?? null);
  const persons = useWorkspaceStore((state) => state.persons);
  const [state, setState] = useState<OriginsState>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!treeId) return;
    const controller = new AbortController();
    let cancelled = false;
    getOrigins(treeId, controller.signal)
      .then((response) => {
        if (cancelled || controller.signal.aborted) return;
        setState({
          status: 'ready',
          origins: response.origins,
          total: response.total_persons_with_place,
        });
      })
      .catch((error: unknown) => {
        if (cancelled || controller.signal.aborted) return;
        setState({
          status: 'error',
          message: describeAnalyticsError(error, 'No se pudieron cargar los orígenes del árbol.'),
        });
      });
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [treeId, attempt]);

  function retry(): void {
    setState({ status: 'loading' });
    setAttempt((value) => value + 1);
  }

  const maxCount =
    state.status === 'ready'
      ? state.origins.reduce((max, origin) => Math.max(max, origin.count), 0)
      : 0;

  return (
    <section
      data-testid="origins-view"
      aria-labelledby="origins-title"
      className="h-full overflow-y-auto"
    >
      <div className="mx-auto max-w-4xl px-4 pb-12 pt-20">
        <header className="mb-6">
          <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.16em] text-stone-400">
            <MapPin className="size-3.5" aria-hidden="true" />
            <span>Analytics</span>
          </span>
          <h1
            id="origins-title"
            className="mt-1 text-xl font-semibold tracking-tight text-stone-800"
          >
            Orígenes
          </h1>
          <p className="mt-1 text-xs text-stone-500">
            Distribución geográfica de los lugares registrados en tu árbol.
          </p>
        </header>

        {state.status === 'loading' ? (
          <div
            data-testid="origins-loading"
            role="status"
            aria-live="polite"
            className="inline-flex items-center gap-2 rounded-full border border-stone-200/80 bg-white/90 px-3 py-1.5 text-xs font-medium text-stone-500 shadow-sm"
          >
            <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
            <span>Cargando orígenes…</span>
          </div>
        ) : null}

        {state.status === 'error' ? (
          <div
            data-testid="origins-error"
            role="alert"
            className="flex max-w-md flex-col items-start gap-3 rounded-2xl border border-rose-200/80 bg-white/95 px-5 py-4 shadow-sm"
          >
            <p className="text-sm font-medium text-stone-700">No se pudieron cargar los orígenes</p>
            <p className="text-xs text-stone-500">{state.message}</p>
            <button
              type="button"
              data-testid="origins-retry"
              onClick={retry}
              className="inline-flex items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs font-medium text-stone-700 transition-colors hover:bg-stone-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400"
            >
              <RefreshCw className="size-3.5" aria-hidden="true" />
              <span>Reintentar</span>
            </button>
          </div>
        ) : null}

        {state.status === 'ready' ? (
          <>
            <p
              data-testid="origins-total"
              className="mb-4 text-xs text-stone-500"
            >
              <strong className="font-semibold tabular-nums text-stone-700">{state.total}</strong>{' '}
              {state.total === 1 ? 'persona con lugar registrado' : 'personas con lugar registrado'}
            </p>

            {state.origins.length === 0 ? (
              <div
                data-testid="origins-empty"
                className="rounded-2xl border border-dashed border-stone-200 bg-white/70 px-4 py-10 text-center text-sm text-stone-400"
              >
                Todavía no hay lugares de nacimiento o fallecimiento registrados.
              </div>
            ) : (
              <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2" aria-label="Orígenes">
                {state.origins.map((origin) => {
                  const percent =
                    maxCount > 0 ? Math.round((origin.count / maxCount) * 100) : 0;
                  return (
                    <li
                      key={origin.place}
                      data-testid="origin-item"
                      data-place={origin.place}
                      data-count={origin.count}
                      className="rounded-2xl border border-stone-200/90 bg-white/95 px-4 py-3 shadow-[0_1px_2px_rgba(28,25,23,0.04),0_8px_24px_rgba(28,25,23,0.05)]"
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <p className="flex items-center gap-1.5 text-sm font-semibold tracking-tight text-stone-800">
                            <MapPin className="size-3.5 shrink-0 text-stone-400" aria-hidden="true" />
                            <span className="truncate">{origin.place}</span>
                          </p>
                        </div>
                        <span className="shrink-0 rounded-full bg-stone-100 px-2 py-0.5 text-[11px] font-medium tabular-nums text-stone-600">
                          {origin.count}
                        </span>
                      </div>

                      <div
                        className="mt-2.5 h-2 w-full overflow-hidden rounded-full bg-stone-100"
                        aria-hidden="true"
                      >
                        <div
                          data-testid="origin-bar"
                          data-width={percent}
                          className="h-full min-w-1 rounded-full bg-gradient-to-r from-indigo-400 to-indigo-500"
                          style={{ width: `${percent}%` }}
                        />
                      </div>
                      <p className="mt-1 text-[10px] text-stone-400">
                        {origin.count === 1
                          ? '1 persona'
                          : `${origin.count} personas`}
                      </p>

                      {origin.person_ids.length > 0 ? (
                        <div className="mt-2.5 flex flex-wrap gap-1.5">
                          {origin.person_ids.map((personId) => (
                            <button
                              key={personId}
                              type="button"
                              data-testid={`origin-person-${personId}`}
                              aria-label={`Ir a ${personChipLabel(personId, persons)} en el árbol`}
                              onClick={() => focusPersonInCanvas(personId)}
                              className="inline-flex max-w-full items-center gap-1 rounded-full border border-stone-200 bg-stone-50 px-2 py-0.5 text-[10px] font-medium text-stone-600 transition-colors hover:border-stone-300 hover:bg-white hover:text-stone-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400"
                            >
                              <UserRound className="size-2.5" aria-hidden="true" />
                              <span className="max-w-[10rem] truncate">
                                {personChipLabel(personId, persons)}
                              </span>
                            </button>
                          ))}
                        </div>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            )}
          </>
        ) : null}

        <ExternalSearchPanel />
      </div>
    </section>
  );
}
