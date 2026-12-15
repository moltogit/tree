import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { toast } from 'sonner';
import type { components } from '@/core/api-types';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { ApiError } from '@/shared/api/http';
import { updatePerson } from '@/shared/api/treeApi';

type Person = components['schemas']['Person'];
type UpdatePersonRequest = components['schemas']['UpdatePersonRequest'];
type Gender = components['schemas']['Gender'];
type FuzzyDate = components['schemas']['FuzzyDate'];

type SaveState = 'saving' | 'saved' | 'error';

const GENDER_OPTIONS: { value: Gender; label: string }[] = [
  { value: 'unknown', label: 'Desconocido' },
  { value: 'male', label: 'Masculino' },
  { value: 'female', label: 'Femenino' },
  { value: 'other', label: 'Otro' },
];

const AUTOSAVE_DEBOUNCE_MS = 400;

function parseDateInput(value: string): FuzzyDate | null {
  return value.trim() === '' ? null : { raw: value };
}

function parseNullableText(value: string): string | null {
  return value === '' ? null : value;
}

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.detail ?? error.message;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return 'No se pudo guardar el cambio';
}

interface PendingPatch {
  patch: UpdatePersonRequest;
  timer: ReturnType<typeof setTimeout> | null;
}

function InspectorPanel({ person }: { person: Person }) {
  const closeInspector = useWorkspaceStore((state) => state.closeInspector);
  const personId = person.id;

  const fieldId = useId();
  const [status, setStatus] = useState<SaveState>('saved');
  const [showMore, setShowMore] = useState(false);

  const pendingRef = useRef<PendingPatch | null>(null);
  const mountedRef = useRef(true);
  const seqRef = useRef(0);
  const latestSeqRef = useRef(0);

  const flush = useCallback(() => {
    const pending = pendingRef.current;
    if (!pending) return;
    pendingRef.current = null;
    if (pending.timer !== null) {
      clearTimeout(pending.timer);
    }

    const patch = pending.patch;
    if (Object.keys(patch).length === 0) return;

    const seq = ++seqRef.current;
    latestSeqRef.current = seq;

    updatePerson(personId, patch)
      .then((response) => {
        if (seq !== latestSeqRef.current) return;
        const state = useWorkspaceStore.getState();
        const sameOpen = state.inspectorPersonId === personId;
        const hasNewerPending = pendingRef.current !== null;
        if (!sameOpen || hasNewerPending) return;

        if (state.persons[personId]) {
          state.upsertPerson(response.person);
        }
        if (mountedRef.current) {
          setStatus('saved');
        }
      })
      .catch((error: unknown) => {
        if (seq !== latestSeqRef.current) return;
        const sameOpen = useWorkspaceStore.getState().inspectorPersonId === personId;
        if (!sameOpen) return;
        if (mountedRef.current) {
          setStatus('error');
        }
        toast.error(errorMessage(error));
      });
  }, [personId]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      flush();
    };
  }, [flush]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      flush();
      closeInspector();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [closeInspector, flush]);

  const updateField = useCallback(
    <K extends keyof UpdatePersonRequest>(field: K, value: UpdatePersonRequest[K]) => {
      const state = useWorkspaceStore.getState();
      const current = state.persons[personId];
      if (!current) return;

      state.upsertPerson({ ...current, [field]: value });

      const existing = pendingRef.current;
      if (existing?.timer != null) {
        clearTimeout(existing.timer);
      }
      const timer = setTimeout(() => {
        flush();
      }, AUTOSAVE_DEBOUNCE_MS);
      pendingRef.current = {
        patch: { ...(existing?.patch ?? {}), [field]: value },
        timer,
      };
      setStatus('saving');
    },
    [flush, personId],
  );

  const handleClose = () => {
    flush();
    closeInspector();
  };

  const nameInputId = `${fieldId}-name`;
  const genderInputId = `${fieldId}-gender`;
  const birthDateInputId = `${fieldId}-birth-date`;
  const deathDateInputId = `${fieldId}-death-date`;
  const birthPlaceInputId = `${fieldId}-birth-place`;
  const deathPlaceInputId = `${fieldId}-death-place`;
  const notesInputId = `${fieldId}-notes`;
  const moreSectionId = `${fieldId}-more`;

  const statusLabel =
    status === 'saving' ? 'Guardando…' : status === 'saved' ? 'Guardado' : 'Error al guardar';

  return (
    <aside
      data-testid="inspector-drawer"
      role="dialog"
      aria-label="Detalles de la persona"
      className="pointer-events-auto fixed inset-y-0 right-0 z-50 flex w-[min(24rem,100vw)] flex-col border-l border-stone-200/90 bg-white/95 shadow-[-8px_0_28px_rgba(28,25,23,0.08)] backdrop-blur-sm"
    >
      <header className="flex items-start justify-between gap-3 border-b border-stone-100 px-5 py-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="truncate text-base font-semibold tracking-tight text-stone-800">
              {person.display_name.trim() || 'Sin nombre'}
            </h2>
            <span
              data-testid="living-badge"
              className={`inline-flex shrink-0 items-center rounded-full px-2 py-0.5 text-[11px] font-medium ${
                person.is_living
                  ? 'bg-emerald-50 text-emerald-700'
                  : 'bg-stone-100 text-stone-600'
              }`}
            >
              {person.is_living ? 'Viva' : 'Fallecida'}
            </span>
          </div>
          <div
            data-testid="autosave-status"
            data-state={status}
            role="status"
            aria-live="polite"
            className={`mt-1 text-[11px] ${
              status === 'error' ? 'text-rose-600' : 'text-stone-400'
            }`}
          >
            {statusLabel}
          </div>
        </div>
        <button
          type="button"
          data-testid="close-inspector"
          aria-label="Cerrar inspector"
          onClick={handleClose}
          className="rounded-lg p-1.5 text-stone-400 transition-colors hover:bg-stone-100 hover:text-stone-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400"
        >
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
            className="size-4"
          >
            <path d="M18 6 6 18" />
            <path d="m6 6 12 12" />
          </svg>
        </button>
      </header>

      <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
        <div className="space-y-1.5">
          <label htmlFor={nameInputId} className="block text-xs font-medium text-stone-500">
            Nombre
          </label>
          <input
            id={nameInputId}
            data-testid="inspector-name"
            type="text"
            value={person.display_name}
            onChange={(event) => updateField('display_name', event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                event.preventDefault();
                flush();
              }
            }}
            className="w-full rounded-lg border border-stone-200 bg-white px-3 py-2 text-sm text-stone-800 shadow-sm outline-none transition-colors placeholder:text-stone-300 focus:border-stone-400 focus-visible:ring-2 focus-visible:ring-stone-200"
          />
        </div>

        <div className="space-y-1.5">
          <label htmlFor={genderInputId} className="block text-xs font-medium text-stone-500">
            Género
          </label>
          <select
            id={genderInputId}
            data-testid="inspector-gender"
            value={person.gender}
            onChange={(event) => updateField('gender', event.target.value as Gender)}
            className="w-full rounded-lg border border-stone-200 bg-white px-3 py-2 text-sm text-stone-800 shadow-sm outline-none transition-colors focus:border-stone-400 focus-visible:ring-2 focus-visible:ring-stone-200"
          >
            {GENDER_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1.5">
            <label
              htmlFor={birthDateInputId}
              className="block text-xs font-medium text-stone-500"
            >
              Fecha de nacimiento
            </label>
            <input
              id={birthDateInputId}
              data-testid="inspector-birth-date"
              type="text"
              placeholder="1900 · ABT 1905"
              value={person.birth_date?.raw ?? ''}
              onChange={(event) => updateField('birth_date', parseDateInput(event.target.value))}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  event.preventDefault();
                  flush();
                }
              }}
              className="w-full rounded-lg border border-stone-200 bg-white px-3 py-2 text-sm text-stone-800 shadow-sm outline-none transition-colors placeholder:text-stone-300 focus:border-stone-400 focus-visible:ring-2 focus-visible:ring-stone-200"
            />
          </div>
          <div className="space-y-1.5">
            <label
              htmlFor={deathDateInputId}
              className="block text-xs font-medium text-stone-500"
            >
              Fecha de fallecimiento
            </label>
            <input
              id={deathDateInputId}
              data-testid="inspector-death-date"
              type="text"
              placeholder="ABT 1980"
              value={person.death_date?.raw ?? ''}
              onChange={(event) => updateField('death_date', parseDateInput(event.target.value))}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  event.preventDefault();
                  flush();
                }
              }}
              className="w-full rounded-lg border border-stone-200 bg-white px-3 py-2 text-sm text-stone-800 shadow-sm outline-none transition-colors placeholder:text-stone-300 focus:border-stone-400 focus-visible:ring-2 focus-visible:ring-stone-200"
            />
          </div>
        </div>

        <div className="border-t border-stone-100 pt-3">
          <button
            type="button"
            data-testid="toggle-more-details"
            aria-expanded={showMore}
            aria-controls={moreSectionId}
            onClick={() => setShowMore((value) => !value)}
            className="flex w-full items-center justify-between rounded-lg px-1 py-1.5 text-left text-xs font-medium text-stone-500 transition-colors hover:text-stone-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400"
          >
            <span>Más detalles</span>
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
              className={`size-3.5 transition-transform ${showMore ? 'rotate-180' : ''}`}
            >
              <path d="m6 9 6 6 6-6" />
            </svg>
          </button>

          {showMore && (
            <div id={moreSectionId} className="mt-3 space-y-4">
              <div className="space-y-1.5">
                <label
                  htmlFor={birthPlaceInputId}
                  className="block text-xs font-medium text-stone-500"
                >
                  Lugar de nacimiento
                </label>
                <input
                  id={birthPlaceInputId}
                  data-testid="inspector-birth-place"
                  type="text"
                  value={person.birth_place ?? ''}
                  onChange={(event) =>
                    updateField('birth_place', parseNullableText(event.target.value))
                  }
                  className="w-full rounded-lg border border-stone-200 bg-white px-3 py-2 text-sm text-stone-800 shadow-sm outline-none transition-colors placeholder:text-stone-300 focus:border-stone-400 focus-visible:ring-2 focus-visible:ring-stone-200"
                />
              </div>
              <div className="space-y-1.5">
                <label
                  htmlFor={deathPlaceInputId}
                  className="block text-xs font-medium text-stone-500"
                >
                  Lugar de fallecimiento
                </label>
                <input
                  id={deathPlaceInputId}
                  data-testid="inspector-death-place"
                  type="text"
                  value={person.death_place ?? ''}
                  onChange={(event) =>
                    updateField('death_place', parseNullableText(event.target.value))
                  }
                  className="w-full rounded-lg border border-stone-200 bg-white px-3 py-2 text-sm text-stone-800 shadow-sm outline-none transition-colors placeholder:text-stone-300 focus:border-stone-400 focus-visible:ring-2 focus-visible:ring-stone-200"
                />
              </div>
              <div className="space-y-1.5">
                <label htmlFor={notesInputId} className="block text-xs font-medium text-stone-500">
                  Notas
                </label>
                <textarea
                  id={notesInputId}
                  data-testid="inspector-notes"
                  rows={4}
                  value={person.notes ?? ''}
                  onChange={(event) => updateField('notes', parseNullableText(event.target.value))}
                  className="w-full resize-y rounded-lg border border-stone-200 bg-white px-3 py-2 text-sm text-stone-800 shadow-sm outline-none transition-colors placeholder:text-stone-300 focus:border-stone-400 focus-visible:ring-2 focus-visible:ring-stone-200"
                />
              </div>
            </div>
          )}
        </div>
      </div>
    </aside>
  );
}

export function InspectorDrawer() {
  const inspectorPersonId = useWorkspaceStore((state) => state.inspectorPersonId);
  const person = useWorkspaceStore((state) =>
    state.inspectorPersonId ? state.persons[state.inspectorPersonId] : undefined,
  );

  if (!inspectorPersonId || !person) {
    return null;
  }

  return <InspectorPanel key={person.id} person={person} />;
}
