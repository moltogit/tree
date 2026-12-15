import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ExternalLink, Loader2, Search } from 'lucide-react';
import { toast } from 'sonner';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import {
  searchExternalConnector,
  type ExternalPersonRecord,
  type ExternalSearchResponse,
} from '@/shared/api/treeApi';
import { describeAnalyticsError } from './errors';

const PROVIDER = 'sandbox';

function formatLifeDates(record: ExternalPersonRecord): string {
  const birth = record.birth_date?.raw ?? null;
  const death = record.death_date?.raw ?? null;
  if (birth && death) return `${birth} – ${death}`;
  if (birth) return `Nac. ${birth}`;
  if (death) return `Fall. ${death}`;
  return '';
}

function formatScore(score: number): string {
  return `${Math.round(score * 100)}%`;
}

export function ExternalSearchPanel() {
  const treeId = useWorkspaceStore((state) => state.tree?.id ?? null);
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [response, setResponse] = useState<ExternalSearchResponse | null>(null);
  const requestSeqRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      requestSeqRef.current += 1;
      abortRef.current?.abort();
    };
  }, []);

  async function runSearch(): Promise<void> {
    const trimmed = query.trim();
    if (!trimmed || !treeId || loading) return;

    const seq = ++requestSeqRef.current;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setError(null);
    setResponse(null);

    try {
      const data = await searchExternalConnector(
        treeId,
        { query: trimmed, provider: PROVIDER },
        controller.signal,
      );
      if (seq !== requestSeqRef.current || controller.signal.aborted) return;
      setResponse(data);
    } catch (caught) {
      if (seq !== requestSeqRef.current || controller.signal.aborted) return;
      if (caught instanceof Error && caught.name === 'AbortError') return;
      const message = describeAnalyticsError(
        caught,
        'No se pudo consultar el conector externo.',
      );
      setError(message);
      toast.error('No se pudo consultar el conector externo', {
        id: 'external-search-error',
        description: message,
      });
    } finally {
      if (seq === requestSeqRef.current) setLoading(false);
      if (abortRef.current === controller) abortRef.current = null;
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void runSearch();
  }

  return (
    <section
      data-testid="external-search-panel"
      aria-labelledby="external-search-title"
      className="mt-8 rounded-2xl border border-stone-200/90 bg-white/90 p-4 shadow-[0_1px_2px_rgba(28,25,23,0.04),0_8px_24px_rgba(28,25,23,0.05)]"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h2
            id="external-search-title"
            className="text-sm font-semibold tracking-tight text-stone-800"
          >
            Buscar en conector externo
          </h2>
          <p className="mt-0.5 text-[11px] text-stone-400">
            Consultá un archivo genealógico externo (proveedor {PROVIDER}).
          </p>
        </div>
        <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide text-stone-500">
          {PROVIDER}
        </span>
      </div>

      <form onSubmit={handleSubmit} className="mt-3 flex items-center gap-1.5">
        <input
          data-testid="external-search-input"
          type="text"
          value={query}
          maxLength={200}
          aria-label="Buscar persona en conector externo"
          placeholder="Nombre y apellido…"
          onChange={(event) => setQuery(event.target.value)}
          className="min-w-0 flex-1 rounded-xl border border-stone-200 bg-white px-3 py-2 text-xs text-stone-800 shadow-sm outline-none transition-colors placeholder:text-stone-400 focus:border-stone-400 focus-visible:ring-2 focus-visible:ring-stone-200"
        />
        <button
          type="submit"
          data-testid="external-search-button"
          aria-label="Buscar en conector externo"
          disabled={!query.trim() || !treeId || loading}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-stone-800 px-3 py-2 text-xs font-medium text-white transition-colors hover:bg-stone-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {loading ? (
            <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
          ) : (
            <Search className="size-3.5" aria-hidden="true" />
          )}
          <span>Buscar</span>
        </button>
      </form>

      {error ? (
        <p
          data-testid="external-search-error"
          role="alert"
          className="mt-3 rounded-lg border border-rose-100 bg-rose-50 px-3 py-2 text-xs text-rose-700"
        >
          {error}
        </p>
      ) : null}

      {response && response.warnings.length > 0 ? (
        <ul
          data-testid="external-search-warnings"
          aria-label="Advertencias del conector"
          className="mt-3 space-y-1 rounded-lg border border-amber-100 bg-amber-50 px-3 py-2 text-[11px] text-amber-800"
        >
          {response.warnings.map((warning, index) => (
            <li key={`${warning}-${index}`}>{warning}</li>
          ))}
        </ul>
      ) : null}

      {response && response.results.length === 0 ? (
        <p
          data-testid="external-search-empty"
          className="mt-3 rounded-xl border border-dashed border-stone-200 px-3 py-5 text-center text-xs text-stone-400"
        >
          Sin resultados para «{response.query}».
        </p>
      ) : null}

      {response && response.results.length > 0 ? (
        <ul className="mt-3 space-y-2">
          {response.results.map((record) => {
            const dates = formatLifeDates(record);
            return (
              <li
                key={`${record.provider}:${record.external_id}`}
                data-testid="external-result"
                data-external-id={record.external_id}
                data-provider={record.provider}
                className="rounded-xl border border-stone-200/90 bg-white px-3 py-2.5 shadow-[0_1px_2px_rgba(28,25,23,0.03)]"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate text-xs font-semibold tracking-tight text-stone-800">
                      {record.display_name || 'Sin nombre'}
                    </p>
                    {dates ? <p className="mt-0.5 text-[11px] text-stone-500">{dates}</p> : null}
                    {record.birth_place || record.death_place ? (
                      <p className="mt-0.5 text-[11px] text-stone-400">
                        {[record.birth_place, record.death_place]
                          .filter((place): place is string => Boolean(place))
                          .join(' · ')}
                      </p>
                    ) : null}
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[10px] font-medium text-stone-500">
                      {record.provider}
                    </span>
                    <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold tabular-nums text-indigo-600">
                      {formatScore(record.score)}
                    </span>
                  </div>
                </div>
                {record.source_url ? (
                  <a
                    href={record.source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-2 inline-flex items-center gap-1 text-[11px] font-medium text-stone-500 underline decoration-stone-300 underline-offset-2 transition-colors hover:text-stone-800"
                  >
                    <ExternalLink className="size-3" aria-hidden="true" />
                    <span>Ver fuente</span>
                  </a>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </section>
  );
}
