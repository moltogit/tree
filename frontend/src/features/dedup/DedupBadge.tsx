import { useEffect, useState } from 'react';
import { Loader2, Users, X } from 'lucide-react';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import type { MergeCandidate } from '@/shared/api/treeApi';
import { mergeCandidateAction } from './actions';
import { useDedupCandidates } from './useDedupCandidates';

const REASON_LABELS: Record<string, string> = {
  name_similarity: 'Nombre similar',
  similar_name: 'Nombre similar',
  same_name: 'Mismo nombre',
  same_gender: 'Mismo género',
  same_birth_date: 'Misma fecha de nacimiento',
  birth_date_similar: 'Fecha de nacimiento similar',
  same_birth_year: 'Mismo año de nacimiento',
  same_death_date: 'Misma fecha de fallecimiento',
  same_birth_place: 'Mismo lugar de nacimiento',
  same_death_place: 'Mismo lugar de fallecimiento',
  shared_relatives: 'Familiares en común',
  shared_parents: 'Padres en común',
  shared_children: 'Hijos en común',
  co_parent: 'Mismo vínculo parental',
  semantic_similarity: 'Contexto semántico similar',
};

function humanizeReason(reason: string): string {
  const key = reason.trim().toLowerCase();
  const mapped = REASON_LABELS[key];
  if (mapped) return mapped;
  return reason.replace(/_/g, ' ').trim() || reason;
}

function formatScore(score: number): string {
  const percentage = score <= 1 ? score * 100 : score;
  return `${Math.round(percentage)}%`;
}

function confidenceLabel(confidence: MergeCandidate['confidence']): string {
  if (confidence === 'high') return 'alta';
  if (confidence === 'medium') return 'media';
  return 'baja';
}

function displayName(candidateName: string): string {
  return candidateName.trim() || 'Sin nombre';
}

export function DedupBadge() {
  const treeId = useWorkspaceStore((state) => state.tree?.id ?? null);
  const { candidates } = useDedupCandidates(treeId);
  const [open, setOpen] = useState(false);
  const [mergingId, setMergingId] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open]);

  async function handleMerge(candidate: MergeCandidate) {
    if (mergingId) return;
    setMergingId(candidate.id);
    try {
      await mergeCandidateAction(candidate);
    } finally {
      setMergingId(null);
    }
  }

  const count = candidates.length;
  const badgeLabel = count === 1 ? '1 duplicado probable' : `${count} duplicados probables`;

  return (
    <div className="relative">
      {count > 0 ? (
        <button
          type="button"
          data-testid="dedup-badge"
          aria-label={`Revisar ${badgeLabel}`}
          aria-expanded={open}
          aria-haspopup="dialog"
          onClick={() => setOpen((value) => !value)}
          className="inline-flex items-center gap-1.5 rounded-full border border-amber-200/90 bg-amber-50/90 px-3 py-1.5 text-xs font-medium text-amber-800 shadow-sm backdrop-blur-sm transition-colors hover:bg-amber-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-amber-400"
        >
          <Users className="size-3.5" aria-hidden="true" />
          <span>{badgeLabel}</span>
        </button>
      ) : null}

      {open ? (
        <aside
          data-testid="dedup-panel"
          role="dialog"
          aria-label="Duplicados probables"
          className="absolute right-0 top-full z-50 mt-2 max-h-[min(32rem,calc(100dvh-5rem))] w-[min(24rem,calc(100vw-2rem))] overflow-y-auto rounded-2xl border border-stone-200/90 bg-white/95 text-left shadow-[0_1px_2px_rgba(28,25,23,0.04),0_18px_48px_rgba(28,25,23,0.16)] backdrop-blur-sm"
        >
          <header className="flex items-start justify-between gap-3 border-b border-stone-100 px-4 py-3">
            <div>
              <h2 className="text-sm font-semibold tracking-tight text-stone-800">
                Duplicados probables
              </h2>
              <p className="mt-0.5 text-[11px] text-stone-400">
                Fusioná perfiles repetidos en un clic, con deshacer incluido.
              </p>
            </div>
            <button
              type="button"
              data-testid="close-dedup-panel"
              aria-label="Cerrar duplicados"
              onClick={() => setOpen(false)}
              className="rounded-lg p-1.5 text-stone-400 transition-colors hover:bg-stone-100 hover:text-stone-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400"
            >
              <X className="size-4" aria-hidden="true" />
            </button>
          </header>

          <div className="px-3 py-3">
            {count === 0 ? (
              <div
                data-testid="dedup-empty"
                className="rounded-xl border border-dashed border-stone-200 px-3 py-8 text-center text-xs text-stone-400"
              >
                No hay duplicados probables por ahora.
              </div>
            ) : (
              <ul className="space-y-2">
                {candidates.map((candidate) => {
                  const nameA = displayName(candidate.person_a.display_name);
                  const nameB = displayName(candidate.person_b.display_name);
                  const isMerging = mergingId === candidate.id;
                  return (
                    <li
                      key={candidate.id}
                      data-testid={`dedup-candidate-${candidate.id}`}
                      className="rounded-xl border border-stone-200/90 bg-white px-3 py-2.5 shadow-[0_1px_2px_rgba(28,25,23,0.03)]"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="truncate text-xs font-semibold text-stone-800">
                            {nameA}
                          </p>
                          <p className="truncate text-xs font-semibold text-stone-800">
                            {nameB}
                          </p>
                        </div>
                        <div className="shrink-0 text-right">
                          <span className="block text-xs font-semibold tabular-nums text-stone-700">
                            {formatScore(candidate.score)}
                          </span>
                          <span className="block text-[10px] uppercase tracking-wide text-stone-400">
                            Confianza {confidenceLabel(candidate.confidence)}
                          </span>
                        </div>
                      </div>

                      {candidate.reasons.length > 0 ? (
                        <ul className="mt-1.5 flex flex-wrap gap-1" aria-label="Motivos">
                          {candidate.reasons.map((reason, index) => (
                            <li
                              key={`${reason}-${index}`}
                              className="rounded-full bg-stone-100 px-2 py-0.5 text-[10px] text-stone-600"
                            >
                              {humanizeReason(reason)}
                            </li>
                          ))}
                        </ul>
                      ) : null}

                      <button
                        type="button"
                        data-testid={`merge-candidate-${candidate.id}`}
                        aria-label={`Fusionar ${nameA} con ${nameB}`}
                        disabled={mergingId !== null}
                        onClick={() => {
                          void handleMerge(candidate);
                        }}
                        className="mt-2 inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs font-medium text-stone-700 transition-colors hover:bg-stone-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {isMerging ? (
                          <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
                        ) : (
                          <Users className="size-3.5" aria-hidden="true" />
                        )}
                        <span>Fusionar en 1 clic</span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </aside>
      ) : null}
    </div>
  );
}
