import { useEffect, useMemo, useState } from 'react';
import { Loader2, Lock } from 'lucide-react';
import { ApiError } from '@/shared/api/http';
import { getSharedTree, type SharedTreeResponse } from '@/shared/api/treeApi';
import type { Person } from '@/shared/api/treeApi';

type LoadState =
  | { status: 'loading'; token: string }
  | { status: 'error'; token: string; message: string }
  | { status: 'ready'; token: string; data: SharedTreeResponse };

function describeSharedError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 404 || error.status === 410) {
      return 'Este enlace no es válido, expiró o fue revocado.';
    }
    return error.detail ?? error.message;
  }
  if (error instanceof Error && error.message) return error.message;
  return 'No se pudo cargar el árbol compartido.';
}

function formatDates(person: Person): string {
  const birth = person.birth_date?.raw;
  const death = person.death_date?.raw;
  if (birth && death) return `${birth} – ${death}`;
  if (birth) return `Nacimiento: ${birth}`;
  if (death) return `Fallecimiento: ${death}`;
  return '';
}

interface SharedPersonCardProps {
  person: Person;
  redacted: boolean;
  linkCount: number;
}

function SharedPersonCard({ person, redacted, linkCount }: SharedPersonCardProps) {
  const name = person.display_name.trim() || 'Sin nombre';
  const dates = formatDates(person);
  const places = [
    person.birth_place ? `Nacimiento: ${person.birth_place}` : null,
    person.death_place ? `Fallecimiento: ${person.death_place}` : null,
  ].filter((value): value is string => value !== null);
  const hasDetails = !redacted && (dates !== '' || places.length > 0 || Boolean(person.notes));

  return (
    <article
      data-testid={`shared-person-${person.id}`}
      data-person-name={person.display_name}
      className="rounded-2xl border border-stone-200/90 bg-white px-4 py-3 shadow-[0_1px_2px_rgba(28,25,23,0.04),0_8px_24px_rgba(28,25,23,0.06)]"
    >
      <div className="flex items-start justify-between gap-2">
        <h2 className="min-w-0 truncate text-sm font-semibold tracking-tight text-stone-800">
          {name}
        </h2>
        <div className="flex shrink-0 flex-wrap justify-end gap-1">
          <span
            className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ${
              person.is_living
                ? 'bg-emerald-50 text-emerald-700'
                : 'bg-stone-100 text-stone-600'
            }`}
          >
            {person.is_living ? 'Viva' : 'Fallecida'}
          </span>
          {redacted ? (
            <span
              data-testid={`shared-person-private-${person.id}`}
              className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-700"
            >
              <Lock className="size-3" aria-hidden="true" />
              Datos privados
            </span>
          ) : null}
        </div>
      </div>

      {hasDetails ? (
        <dl className="mt-2 space-y-1 text-xs text-stone-600">
          {dates ? (
            <div>
              <dt className="sr-only">Fechas</dt>
              <dd className="tabular-nums">{dates}</dd>
            </div>
          ) : null}
          {places.map((place) => (
            <div key={place}>
              <dt className="sr-only">Lugar</dt>
              <dd>{place}</dd>
            </div>
          ))}
          {person.notes ? (
            <div>
              <dt className="sr-only">Notas</dt>
              <dd className="whitespace-pre-line text-stone-500">{person.notes}</dd>
            </div>
          ) : null}
        </dl>
      ) : null}

      {!redacted && linkCount > 0 ? (
        <p className="mt-2 text-[11px] text-stone-400">
          {linkCount === 1 ? '1 vínculo familiar' : `${linkCount} vínculos familiares`}
        </p>
      ) : null}
    </article>
  );
}

export function SharedTreeView({ token }: { token: string }) {
  const [state, setState] = useState<LoadState>({ status: 'loading', token });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    getSharedTree(token)
      .then((data) => {
        if (cancelled) return;
        setState({ status: 'ready', token, data });
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setState({ status: 'error', token, message: describeSharedError(error) });
      });
    return () => {
      cancelled = true;
    };
  }, [token, attempt]);

  const sortedPersons = useMemo(() => {
    if (state.status !== 'ready' || state.token !== token) return [];
    return [...state.data.persons].sort((a, b) => {
      const nameA = a.display_name.trim() || '';
      const nameB = b.display_name.trim() || '';
      return nameA.localeCompare(nameB, 'es', { sensitivity: 'base' });
    });
  }, [state, token]);

  const linkCounts = useMemo(() => {
    const counts = new Map<string, number>();
    if (state.status !== 'ready' || state.token !== token) return counts;
    for (const link of state.data.links) {
      counts.set(link.source_person_id, (counts.get(link.source_person_id) ?? 0) + 1);
      counts.set(link.target_person_id, (counts.get(link.target_person_id) ?? 0) + 1);
    }
    return counts;
  }, [state, token]);

  const stale = state.status !== 'loading' && state.token !== token;
  if (state.status === 'loading' || stale) {
    return (
      <div
        data-testid="shared-tree-page"
        className="canvas-grid flex min-h-dvh w-full items-center justify-center p-6"
      >
        <div
          data-testid="shared-tree-loading"
          role="status"
          aria-live="polite"
          className="flex items-center gap-2 rounded-full border border-stone-200/80 bg-white/90 px-3 py-1.5 text-xs font-medium text-stone-500 shadow-sm"
        >
          <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
          <span>Cargando árbol compartido…</span>
        </div>
      </div>
    );
  }

  if (state.status === 'error') {
    return (
      <div
        data-testid="shared-tree-page"
        className="canvas-grid flex min-h-dvh w-full items-center justify-center p-6"
      >
        <div
          data-testid="shared-tree-error"
          role="alert"
          className="flex max-w-sm flex-col items-center gap-3 rounded-2xl border border-stone-200 bg-white/95 px-6 py-5 text-center shadow-sm"
        >
          <span className="text-xs font-semibold uppercase tracking-[0.18em] text-stone-400">
            Tree
          </span>
          <p className="text-sm font-medium text-stone-700">No se pudo abrir el enlace</p>
          <p className="text-xs text-stone-500">{state.message}</p>
          <button
            type="button"
            onClick={() => {
              setState({ status: 'loading', token });
              setAttempt((value) => value + 1);
            }}
            className="rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs font-medium text-stone-700 transition-colors hover:bg-stone-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400"
          >
            Reintentar
          </button>
        </div>
      </div>
    );
  }

  const { data } = state;
  const redactedIds = new Set(data.redacted_person_ids);

  return (
    <div data-testid="shared-tree-page" className="min-h-dvh w-full bg-stone-50">
      <header className="border-b border-stone-200/80 bg-white/90 px-4 py-3 backdrop-blur-sm">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 items-baseline gap-3">
            <span className="text-xs font-semibold uppercase tracking-[0.18em] text-stone-400">
              Tree
            </span>
            <h1 className="min-w-0 truncate text-base font-semibold tracking-tight text-stone-800">
              {data.tree.name}
            </h1>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <span
              data-testid="shared-role-badge"
              className="inline-flex items-center rounded-full border border-stone-200 bg-white px-2.5 py-1 text-[11px] font-medium text-stone-600"
            >
              {data.role === 'editor' ? 'Pueden editar' : 'Solo lectura'}
            </span>
            {data.policy.redact_living ? (
              <span
                data-testid="shared-redaction-badge"
                className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-[11px] font-medium text-amber-700"
              >
                <Lock className="size-3" aria-hidden="true" />
                Datos de personas vivas ocultos
              </span>
            ) : null}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-4 py-6">
        <p className="mb-4 text-xs text-stone-400">
          {data.persons.length === 1
            ? '1 persona'
            : `${data.persons.length} personas`}
        </p>

        {sortedPersons.length === 0 ? (
          <p className="rounded-2xl border border-dashed border-stone-200 bg-white/70 px-4 py-8 text-center text-sm text-stone-400">
            Este árbol todavía no tiene personas.
          </p>
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {sortedPersons.map((person) => (
              <SharedPersonCard
                key={person.id}
                person={person}
                redacted={redactedIds.has(person.id)}
                linkCount={linkCounts.get(person.id) ?? 0}
              />
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
