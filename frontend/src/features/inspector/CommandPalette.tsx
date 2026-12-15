import { Command } from 'cmdk';
import { Search } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useWorkspaceStore } from '@/core/state/workspaceStore';

function normalizeText(value: string): string {
  return value
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
}

export function CommandPalette() {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);

  const persons = useWorkspaceStore((state) => state.persons);
  const selectPerson = useWorkspaceStore((state) => state.selectPerson);
  const requestFocus = useWorkspaceStore((state) => state.requestFocus);

  const sortedPersons = useMemo(() => {
    return Object.values(persons)
      .map((person) => ({
        person,
        name: person.display_name.trim() || 'Sin nombre',
      }))
      .sort((a, b) => a.name.localeCompare(b.name, 'es', { sensitivity: 'base' }));
  }, [persons]);

  const filteredPersons = useMemo(() => {
    const needle = normalizeText(query.trim());
    if (!needle) return sortedPersons;
    return sortedPersons.filter(({ name }) => normalizeText(name).includes(needle));
  }, [query, sortedPersons]);

  const close = useCallback(() => {
    setOpen(false);
    setQuery('');
  }, []);

  const openPalette = useCallback(() => {
    setQuery('');
    setOpen(true);
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const isToggleShortcut =
        (event.metaKey || event.ctrlKey) &&
        !event.altKey &&
        event.key.toLowerCase() === 'k';

      if (isToggleShortcut) {
        event.preventDefault();
        if (open) {
          close();
        } else {
          openPalette();
        }
        return;
      }

      if (event.key === 'Escape' && open) {
        event.preventDefault();
        close();
      }
    };

    window.addEventListener('keydown', onKeyDown, true);
    return () => window.removeEventListener('keydown', onKeyDown, true);
  }, [close, open, openPalette]);

  useEffect(() => {
    if (open) {
      inputRef.current?.focus();
    }
  }, [open]);

  const handleSelect = useCallback(
    (personId: string) => {
      selectPerson(personId);
      requestFocus(personId);
      close();
    },
    [close, requestFocus, selectPerson],
  );

  return (
    <>
      <button
        type="button"
        data-testid="open-command-palette"
        aria-label="Buscar y centrar persona"
        onClick={openPalette}
        className="fixed bottom-4 left-4 z-30 inline-flex items-center gap-2 rounded-full border border-stone-200/90 bg-white/90 px-3 py-1.5 text-xs font-medium text-stone-600 shadow-sm backdrop-blur-sm transition-colors hover:bg-white hover:text-stone-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400"
      >
        <Search className="size-3.5" aria-hidden="true" />
        <span>Buscar</span>
        <kbd className="rounded border border-stone-200 bg-stone-50 px-1.5 py-0.5 text-[10px] font-medium text-stone-400">
          Ctrl K
        </kbd>
      </button>

      {open && (
        <div
          data-testid="command-palette"
          className="pointer-events-none fixed inset-0 z-50 flex items-start justify-center p-4 pt-[12vh]"
        >
          <div
            role="dialog"
            aria-label="Buscar persona"
            className="pointer-events-auto w-full max-w-md overflow-hidden rounded-2xl border border-stone-200/90 bg-white/95 shadow-[0_1px_2px_rgba(28,25,23,0.04),0_18px_48px_rgba(28,25,23,0.16)] backdrop-blur-sm"
          >
            <Command label="Buscar persona" shouldFilter={false}>
              <div className="flex items-center gap-2 border-b border-stone-100 px-4">
                <Search className="size-4 shrink-0 text-stone-400" aria-hidden="true" />
                <Command.Input
                  ref={inputRef}
                  data-testid="command-palette-input"
                  value={query}
                  onValueChange={setQuery}
                  placeholder="Buscar persona…"
                  className="h-12 w-full bg-transparent text-sm text-stone-800 outline-none placeholder:text-stone-400"
                />
              </div>
              <Command.List className="max-h-80 overflow-y-auto p-2">
                {filteredPersons.length === 0 && (
                  <div
                    data-testid="command-empty"
                    className="px-3 py-6 text-center text-xs text-stone-400"
                  >
                    No se encontraron personas.
                  </div>
                )}
                {filteredPersons.map(({ person, name }) => {
                  const birthRaw = person.birth_date?.raw;
                  const deathRaw = person.death_date?.raw;
                  const dates = [birthRaw, deathRaw].filter(Boolean).join(' – ');

                  return (
                    <Command.Item
                      key={person.id}
                      value={`${name} ${person.id}`}
                      keywords={[name]}
                      onSelect={() => handleSelect(person.id)}
                      data-testid={`command-person-${person.id}`}
                      className="flex cursor-pointer items-center justify-between gap-3 rounded-lg px-3 py-2 text-sm text-stone-700 aria-selected:bg-stone-100 aria-selected:text-stone-900 data-[selected=true]:bg-stone-100 data-[selected=true]:text-stone-900"
                    >
                      <span className="truncate font-medium">{name}</span>
                      {dates && (
                        <span className="shrink-0 text-[11px] tabular-nums text-stone-400">
                          {dates}
                        </span>
                      )}
                    </Command.Item>
                  );
                })}
              </Command.List>
            </Command>
          </div>
        </div>
      )}
    </>
  );
}
