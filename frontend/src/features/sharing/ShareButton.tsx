import { useEffect, useRef, useState } from 'react';
import { Check, Copy, Share2, X } from 'lucide-react';
import { toast } from 'sonner';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { ApiError } from '@/shared/api/http';
import {
  createShareLink,
  type ShareLink,
  type ShareRole,
} from '@/shared/api/treeApi';
import { copyTextToClipboard } from './clipboard';

function shareErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.detail ?? error.message;
  }
  if (error instanceof Error && error.message) return error.message;
  return 'No se pudo crear el enlace';
}

export function ShareButton() {
  const treeId = useWorkspaceStore((state) => state.tree?.id ?? null);
  const [open, setOpen] = useState(false);
  const [share, setShare] = useState<ShareLink | null>(null);
  const [role, setRole] = useState<ShareRole>('viewer');
  const [redactLiving, setRedactLiving] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const requestSeqRef = useRef(0);
  const activeShare = share && share.tree_id === treeId ? share : null;

  function closePopover() {
    requestSeqRef.current += 1;
    setOpen(false);
    setShare(null);
    setError(null);
    setBusy(false);
  }

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      const wrapper = wrapperRef.current;
      if (!wrapper) return;
      if (event.target instanceof Node && wrapper.contains(event.target)) return;
      closePopover();
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      closePopover();
    };
    document.addEventListener('pointerdown', onPointerDown);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  async function createAndCopy(
    nextRole: ShareRole,
    nextRedact: boolean,
    mode: 'initial' | 'update',
  ): Promise<'ok' | 'error' | 'stale'> {
    if (!treeId) return 'error';
    const seq = ++requestSeqRef.current;
    setBusy(true);
    setError(null);
    try {
      const response = await createShareLink(treeId, {
        role: nextRole,
        redact_living: nextRedact,
      });
      if (seq !== requestSeqRef.current) return 'stale';
      setShare(response.share);
      const copied = await copyTextToClipboard(response.share.url);
      if (seq !== requestSeqRef.current) return 'stale';
      if (mode === 'initial') {
        if (copied) {
          toast.success('Enlace copiado');
        } else {
          toast.success('Enlace creado', {
            description: 'Copiá el enlace desde el panel para compartirlo.',
          });
        }
      } else if (copied) {
        toast.success('Enlace actualizado y copiado');
      } else {
        toast.success('Enlace actualizado');
      }
      return 'ok';
    } catch (caught) {
      if (seq !== requestSeqRef.current) return 'stale';
      const message = shareErrorMessage(caught);
      setError(message);
      toast.error(message, {
        id: 'share-link-error',
        action: {
          label: 'Reintentar',
          onClick: () => {
            void createAndCopy(nextRole, nextRedact, mode);
          },
        },
      });
      return 'error';
    } finally {
      if (seq === requestSeqRef.current) setBusy(false);
    }
  }

  function handleOpenShare() {
    if (!treeId) return;
    if (open) {
      closePopover();
      return;
    }
    setOpen(true);
    setRole('viewer');
    setRedactLiving(true);
    setShare(null);
    setError(null);
    void createAndCopy('viewer', true, 'initial');
  }

  function handleCopy() {
    if (!activeShare) return;
    void copyTextToClipboard(activeShare.url).then((copied) => {
      if (copied) {
        toast.success('Enlace copiado');
      } else {
        toast.error('No se pudo copiar. Seleccioná el enlace y copialo manualmente.');
      }
    });
  }

  function changeRole(nextRole: ShareRole) {
    if (!treeId || nextRole === role) return;
    const previous = role;
    setRole(nextRole);
    void createAndCopy(nextRole, redactLiving, 'update').then((result) => {
      if (result === 'error') setRole(previous);
    });
  }

  function changeRedact(nextRedact: boolean) {
    if (!treeId) return;
    const previous = redactLiving;
    setRedactLiving(nextRedact);
    void createAndCopy(role, nextRedact, 'update').then((result) => {
      if (result === 'error') setRedactLiving(previous);
    });
  }

  return (
    <div ref={wrapperRef} className="relative">
      <button
        type="button"
        data-testid="share-button"
        aria-label="Compartir"
        aria-expanded={open}
        aria-haspopup="dialog"
        disabled={!treeId}
        title={treeId ? 'Compartir árbol' : 'Cargando tu árbol…'}
        onClick={handleOpenShare}
        className="inline-flex items-center gap-1.5 rounded-full border border-stone-200/90 bg-white/90 px-3 py-1.5 text-xs font-medium text-stone-600 shadow-sm backdrop-blur-sm transition-colors hover:bg-white hover:text-stone-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400 disabled:cursor-not-allowed disabled:opacity-50"
      >
        <Share2 className="size-3.5" aria-hidden="true" />
        <span>Compartir</span>
      </button>

      {open ? (
        <div
          data-testid="share-popover"
          role="dialog"
          aria-label="Compartir árbol"
          className="absolute right-0 top-full z-40 mt-2 w-[min(21rem,calc(100vw-2rem))] rounded-2xl border border-stone-200/90 bg-white/95 p-4 text-left shadow-[0_1px_2px_rgba(28,25,23,0.04),0_18px_48px_rgba(28,25,23,0.16)] backdrop-blur-sm"
        >
          <div className="flex items-start justify-between gap-2">
            <div>
              <p className="text-sm font-semibold tracking-tight text-stone-800">
                Compartir árbol
              </p>
              <p className="mt-0.5 text-[11px] text-stone-400">
                {busy ? 'Generando enlace…' : 'Enlace listo para copiar'}
              </p>
            </div>
            <button
              type="button"
              data-testid="close-share-popover"
              aria-label="Cerrar opciones para compartir"
              onClick={closePopover}
              className="rounded-lg p-1 text-stone-400 transition-colors hover:bg-stone-100 hover:text-stone-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400"
            >
              <X className="size-4" aria-hidden="true" />
            </button>
          </div>

          <div className="mt-3 flex items-center gap-1.5">
            <input
              data-testid="share-url-input"
              type="text"
              readOnly
              aria-label="Enlace para compartir"
              value={activeShare?.url ?? ''}
              onFocus={(event) => event.currentTarget.select()}
              placeholder={busy ? 'Generando enlace…' : ''}
              className="min-w-0 flex-1 rounded-lg border border-stone-200 bg-stone-50 px-2.5 py-1.5 text-xs text-stone-700 outline-none focus:border-stone-400 focus-visible:ring-2 focus-visible:ring-stone-200"
            />
            <button
              type="button"
              data-testid="copy-share-url"
              disabled={!activeShare}
              onClick={handleCopy}
              className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-xs font-medium text-stone-700 transition-colors hover:bg-stone-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {activeShare ? (
                <Check className="size-3.5" aria-hidden="true" />
              ) : (
                <Copy className="size-3.5" aria-hidden="true" />
              )}
              <span>Copiar</span>
            </button>
          </div>

          <div className="mt-4 space-y-1.5">
            <span className="block text-xs font-medium text-stone-500">Permisos</span>
            <div
              role="group"
              aria-label="Permisos del enlace"
              className="grid grid-cols-2 gap-1 rounded-xl border border-stone-200 bg-stone-50 p-1"
            >
              <button
                type="button"
                data-testid="share-role-viewer"
                aria-pressed={role === 'viewer'}
                onClick={() => changeRole('viewer')}
                className={`rounded-lg px-2 py-1.5 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400 ${
                  role === 'viewer'
                    ? 'bg-white text-stone-800 shadow-sm'
                    : 'text-stone-500 hover:text-stone-800'
                }`}
              >
                Solo lectura
              </button>
              <button
                type="button"
                data-testid="share-role-editor"
                aria-pressed={role === 'editor'}
                onClick={() => changeRole('editor')}
                className={`rounded-lg px-2 py-1.5 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400 ${
                  role === 'editor'
                    ? 'bg-white text-stone-800 shadow-sm'
                    : 'text-stone-500 hover:text-stone-800'
                }`}
              >
                Pueden editar
              </button>
            </div>
          </div>

          <label className="mt-3 flex cursor-pointer items-start gap-2 rounded-lg py-1 text-xs text-stone-600">
            <input
              data-testid="share-redact-living"
              type="checkbox"
              checked={redactLiving}
              onChange={(event) => changeRedact(event.target.checked)}
              className="mt-0.5 size-3.5 rounded border-stone-300 accent-stone-700"
            />
            <span>
              <span className="block font-medium text-stone-700">
                Ocultar datos de personas vivas
              </span>
              <span className="mt-0.5 block text-[11px] text-stone-400">
                Activo por defecto para proteger su privacidad.
              </span>
            </span>
          </label>

          {error ? (
            <p role="alert" className="mt-2 text-[11px] text-rose-600">
              {error}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
