import { useEffect, useRef, useState } from 'react';
import { CalendarDays, Mars, Venus } from 'lucide-react';
import type { Person } from '@/core/state/workspaceStore';
import { updatePersonInline } from './actions';

interface GenderButtonProps {
  personId: string;
  current: Person['gender'];
  value: 'male' | 'female';
  onSelect: () => void;
}

function GenderButton({ personId, current, value, onSelect }: GenderButtonProps) {
  const selected = current === value;
  const isMale = value === 'male';
  const Icon = isMale ? Mars : Venus;
  const selectedClasses = isMale
    ? 'bg-sky-100 text-sky-700 ring-1 ring-sky-300'
    : 'bg-rose-100 text-rose-700 ring-1 ring-rose-300';
  const label = isMale ? 'Masculino' : 'Femenino';
  return (
    <button
      type="button"
      data-testid={`gender-${value}-${personId}`}
      aria-label={selected ? `${label} seleccionado (clic para quitar)` : `Marcar género ${label.toLowerCase()}`}
      aria-pressed={selected}
      title={selected ? `${label} (clic para quitar)` : label}
      onClick={(event) => {
        event.stopPropagation();
        onSelect();
      }}
      onMouseDown={(event) => event.stopPropagation()}
      className={`nodrag nopan inline-flex size-6 items-center justify-center rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-stone-400 ${
        selected
          ? selectedClasses
          : 'text-stone-400 hover:bg-white hover:text-stone-700'
      }`}
    >
      <Icon className="size-3.5" aria-hidden="true" />
    </button>
  );
}

interface InlineFuzzyDateProps {
  personId: string;
  kind: 'birth' | 'death';
  value: Person['birth_date'];
}

function InlineFuzzyDate({ personId, kind, value }: InlineFuzzyDateProps) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  const inputRef = useRef<HTMLInputElement | null>(null);
  const doneRef = useRef(false);
  const label = kind === 'birth' ? 'Nacimiento' : 'Fallecimiento';
  const raw = value?.raw ?? '';

  useEffect(() => {
    if (!editing) return;
    const input = inputRef.current;
    if (!input) return;
    input.focus({ preventScroll: true });
    input.select();
  }, [editing]);

  function commit(): void {
    if (doneRef.current) return;
    doneRef.current = true;
    const trimmed = draft.trim();
    setEditing(false);
    if ((raw || '') === (trimmed || '')) return;
    const field = kind === 'birth' ? 'birth_date' : 'death_date';
    void updatePersonInline(personId, {
      [field]: trimmed ? { raw: trimmed } : null,
    });
  }

  function cancel(): void {
    doneRef.current = true;
    setEditing(false);
  }

  if (editing) {
    return (
      <input
        ref={inputRef}
        data-testid={`${kind}-date-input-${personId}`}
        aria-label={`Editar fecha de ${label.toLowerCase()}`}
        placeholder={kind === 'birth' ? '1900 o ABT 1905' : '1980-05-12'}
        value={draft}
        maxLength={120}
        onChange={(event) => setDraft(event.target.value)}
        onClick={(event) => event.stopPropagation()}
        onMouseDown={(event) => event.stopPropagation()}
        onBlur={commit}
        onKeyDown={(event) => {
          event.stopPropagation();
          if (event.key === 'Enter') {
            event.preventDefault();
            commit();
          } else if (event.key === 'Escape') {
            event.preventDefault();
            cancel();
          }
        }}
        className="nodrag nopan h-6 min-w-[6.75rem] flex-1 rounded-md border border-stone-300 bg-white px-1.5 text-[10px] tabular-nums text-stone-700 outline-none placeholder:text-stone-350 focus:border-stone-500 focus:ring-2 focus:ring-stone-200"
      />
    );
  }

  return (
    <button
      type="button"
      data-testid={`${kind}-date-button-${personId}`}
      aria-label={raw ? `Editar fecha de ${label.toLowerCase()}: ${raw}` : `Agregar fecha de ${label.toLowerCase()}`}
      title={raw ? `${label}: ${raw}` : `Agregar ${label.toLowerCase()}`}
      onMouseDown={(event) => event.stopPropagation()}
      onClick={(event) => {
        event.stopPropagation();
        doneRef.current = false;
        setDraft(raw);
        setEditing(true);
      }}
      className={`nodrag nopan inline-flex h-6 max-w-full items-center gap-1 rounded-full border px-1.5 text-[10px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-stone-400 ${
        raw
          ? 'border-stone-200 bg-stone-50 text-stone-600 hover:border-stone-300 hover:bg-white'
          : 'border-dashed border-stone-200 text-stone-400 hover:border-stone-300 hover:bg-white hover:text-stone-600'
      }`}
    >
      <CalendarDays className="size-3 shrink-0" aria-hidden="true" />
      <span className="truncate">{raw || label}</span>
    </button>
  );
}

export function PersonQuickFields({ person }: { person: Person }) {
  return (
    <div
      data-testid={`person-quick-fields-${person.id}`}
      className="nodrag nopan mt-2 flex flex-wrap items-center gap-1"
    >
      <div
        role="group"
        aria-label="Género"
        className="nodrag nopan inline-flex shrink-0 items-center gap-0.5 rounded-full border border-stone-200/80 bg-stone-50/80 p-0.5"
      >
        <GenderButton
          personId={person.id}
          current={person.gender}
          value="male"
          onSelect={() => {
            void updatePersonInline(person.id, {
              gender: person.gender === 'male' ? 'unknown' : 'male',
            });
          }}
        />
        <GenderButton
          personId={person.id}
          current={person.gender}
          value="female"
          onSelect={() => {
            void updatePersonInline(person.id, {
              gender: person.gender === 'female' ? 'unknown' : 'female',
            });
          }}
        />
      </div>
      <InlineFuzzyDate personId={person.id} kind="birth" value={person.birth_date} />
      <InlineFuzzyDate personId={person.id} kind="death" value={person.death_date} />
    </div>
  );
}
