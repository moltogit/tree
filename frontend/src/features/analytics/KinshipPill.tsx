import { useEffect } from 'react';
import { X } from 'lucide-react';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { cancelKinshipLookup } from './kinship';

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  return target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT';
}

export function KinshipPill() {
  const highlight = useWorkspaceStore((state) => state.kinshipHighlight);

  useEffect(() => {
    if (!highlight) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      if (isEditableTarget(event.target)) return;
      cancelKinshipLookup();
      const store = useWorkspaceStore.getState();
      store.clearKinshipHighlight();
      store.setKinshipStart(null);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [highlight]);

  if (!highlight) return null;

  function dismiss(): void {
    cancelKinshipLookup();
    const store = useWorkspaceStore.getState();
    store.clearKinshipHighlight();
    store.setKinshipStart(null);
  }

  return (
    <div
      data-testid="kinship-pill"
      role="status"
      aria-live="polite"
      className="pointer-events-auto fixed left-1/2 top-16 z-30 flex w-[min(36rem,calc(100vw-2rem))] -translate-x-1/2 items-start gap-3 rounded-2xl border border-indigo-200/90 bg-white/95 px-4 py-2.5 text-left shadow-[0_1px_2px_rgba(28,25,23,0.04),0_12px_32px_rgba(79,70,229,0.14)] backdrop-blur-sm"
    >
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-sm text-stone-800">
          <strong data-testid="kinship-relationship" className="font-semibold text-indigo-700">
            {highlight.relationship}
          </strong>
          {highlight.degree !== null ? (
            <span
              data-testid="kinship-degree"
              className="rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-medium text-indigo-600"
            >
              Grado {highlight.degree}
            </span>
          ) : null}
        </p>
        <p
          data-testid="kinship-description"
          className="mt-0.5 text-xs leading-relaxed text-stone-600"
        >
          {highlight.description}
        </p>
      </div>
      <button
        type="button"
        data-testid="close-kinship-pill"
        aria-label="Cerrar parentesco"
        title="Cerrar"
        onClick={dismiss}
        className="shrink-0 rounded-lg p-1.5 text-stone-400 transition-colors hover:bg-stone-100 hover:text-stone-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400"
      >
        <X className="size-4" aria-hidden="true" />
      </button>
    </div>
  );
}
