import { useEffect, useState } from 'react';
import { CalendarDays, Loader2, MapPin, RefreshCw, UserRound } from 'lucide-react';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { getTimeline, type TimelineEvent } from '@/shared/api/treeApi';
import { describeAnalyticsError } from './errors';
import { focusPersonInCanvas } from './navigation';

type TimelineState =
  | { status: 'loading' }
  | { status: 'ready'; events: TimelineEvent[] }
  | { status: 'error'; message: string };

function eventTypeLabel(type: TimelineEvent['type']): string {
  return type === 'birth' ? 'Nacimiento' : 'Fallecimiento';
}

export function TimelineView() {
  const treeId = useWorkspaceStore((state) => state.tree?.id ?? null);
  const [state, setState] = useState<TimelineState>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!treeId) return;
    const controller = new AbortController();
    let cancelled = false;
    getTimeline(treeId, controller.signal)
      .then((response) => {
        if (cancelled || controller.signal.aborted) return;
        setState({ status: 'ready', events: response.events });
      })
      .catch((error: unknown) => {
        if (cancelled || controller.signal.aborted) return;
        setState({
          status: 'error',
          message: describeAnalyticsError(
            error,
            'No se pudo cargar la línea de tiempo del árbol.',
          ),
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

  return (
    <section
      data-testid="timeline-view"
      aria-labelledby="timeline-title"
      className="h-full overflow-y-auto"
    >
      <div className="mx-auto max-w-3xl px-4 pb-12 pt-20">
        <header className="mb-6">
          <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.16em] text-stone-400">
            <CalendarDays className="size-3.5" aria-hidden="true" />
            <span>Analytics</span>
          </span>
          <h1
            id="timeline-title"
            className="mt-1 text-xl font-semibold tracking-tight text-stone-800"
          >
            Línea de tiempo
          </h1>
          <p className="mt-1 text-xs text-stone-500">
            Nacimientos y fallecimientos ordenados cronológicamente.
          </p>
        </header>

        {state.status === 'loading' ? (
          <div
            data-testid="timeline-loading"
            role="status"
            aria-live="polite"
            className="inline-flex items-center gap-2 rounded-full border border-stone-200/80 bg-white/90 px-3 py-1.5 text-xs font-medium text-stone-500 shadow-sm"
          >
            <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
            <span>Cargando línea de tiempo…</span>
          </div>
        ) : null}

        {state.status === 'error' ? (
          <div
            data-testid="timeline-error"
            role="alert"
            className="flex max-w-md flex-col items-start gap-3 rounded-2xl border border-rose-200/80 bg-white/95 px-5 py-4 shadow-sm"
          >
            <p className="text-sm font-medium text-stone-700">No se pudo cargar la línea de tiempo</p>
            <p className="text-xs text-stone-500">{state.message}</p>
            <button
              type="button"
              data-testid="timeline-retry"
              onClick={retry}
              className="inline-flex items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs font-medium text-stone-700 transition-colors hover:bg-stone-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400"
            >
              <RefreshCw className="size-3.5" aria-hidden="true" />
              <span>Reintentar</span>
            </button>
          </div>
        ) : null}

        {state.status === 'ready' && state.events.length === 0 ? (
          <div
            data-testid="timeline-empty"
            className="rounded-2xl border border-dashed border-stone-200 bg-white/70 px-4 py-10 text-center text-sm text-stone-400"
          >
            Todavía no hay fechas de nacimiento o fallecimiento para mostrar.
          </div>
        ) : null}

        {state.status === 'ready' && state.events.length > 0 ? (
          <ol className="relative space-y-3 border-l border-stone-200 pl-5" aria-label="Eventos">
            {state.events.map((event) => {
              const personId = event.person_id;
              const dateText =
                event.date_raw || (event.year !== null ? String(event.year) : 'Sin fecha');
              const isBirth = event.type === 'birth';
              return (
                <li
                  key={event.id}
                  data-testid="timeline-event"
                  data-event-type={event.type}
                  className="relative rounded-2xl border border-stone-200/90 bg-white/95 px-4 py-3 shadow-[0_1px_2px_rgba(28,25,23,0.04),0_8px_24px_rgba(28,25,23,0.05)]"
                >
                  <span
                    aria-hidden="true"
                    className={`absolute -left-[1.85rem] top-5 size-3 rounded-full border-2 border-white shadow-sm ${
                      isBirth ? 'bg-emerald-500' : 'bg-rose-400'
                    }`}
                  />
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide ${
                            isBirth
                              ? 'bg-emerald-50 text-emerald-700'
                              : 'bg-rose-50 text-rose-700'
                          }`}
                        >
                          {eventTypeLabel(event.type)}
                        </span>
                        <p className="min-w-0 text-sm font-semibold tracking-tight text-stone-800">
                          {event.label || event.person_name || 'Sin nombre'}
                        </p>
                      </div>
                      <p className="mt-1.5 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-stone-500">
                        <span className="inline-flex items-center gap-1.5 font-medium tabular-nums text-stone-700">
                          <CalendarDays className="size-3" aria-hidden="true" />
                          <span>{dateText}</span>
                        </span>
                        {event.year !== null ? (
                          <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[10px] font-medium tabular-nums text-stone-500">
                            {event.year}
                          </span>
                        ) : null}
                        {event.place ? (
                          <span className="inline-flex items-center gap-1">
                            <MapPin className="size-3" aria-hidden="true" />
                            <span>{event.place}</span>
                          </span>
                        ) : null}
                      </p>
                    </div>

                    {personId ? (
                      <button
                        type="button"
                        data-testid={`timeline-person-${event.id}`}
                        data-person-id={personId}
                        aria-label={`Ir a ${event.person_name || 'la persona'} en el árbol`}
                        onClick={() => focusPersonInCanvas(personId)}
                        className="inline-flex max-w-full shrink-0 items-center gap-1 rounded-full border border-stone-200 bg-stone-50 px-2 py-0.5 text-[11px] font-medium text-stone-600 transition-colors hover:border-stone-300 hover:bg-white hover:text-stone-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400"
                      >
                        <UserRound className="size-3" aria-hidden="true" />
                        <span className="max-w-[12rem] truncate">
                          {event.person_name || 'Sin nombre'}
                        </span>
                      </button>
                    ) : (
                      <span className="inline-flex max-w-full shrink-0 items-center gap-1 rounded-full bg-stone-100 px-2 py-0.5 text-[11px] font-medium text-stone-500">
                        <UserRound className="size-3" aria-hidden="true" />
                        <span className="max-w-[12rem] truncate">
                          {event.person_name || 'Sin nombre'}
                        </span>
                      </span>
                    )}
                  </div>
                </li>
              );
            })}
          </ol>
        ) : null}
      </div>
    </section>
  );
}
