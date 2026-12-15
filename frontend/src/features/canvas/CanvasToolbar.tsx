import { useEffect, useRef, useState } from 'react';
import {
  Columns3,
  LayoutGrid,
  Maximize,
  Network,
  Redo2,
  Rows3,
  TreePine,
  Undo2,
} from 'lucide-react';
import type { LayoutMode } from './layout';
import { redoLast, undoLast } from './actions';
import { useHistorySnapshot } from './history';

interface CanvasToolbarProps {
  onFit: () => void;
  onApplyLayout: (mode: LayoutMode) => void;
  layoutBusy?: boolean;
}

const BUTTON_CLASS =
  'inline-flex h-8 w-8 items-center justify-center rounded-lg text-stone-500 transition-colors hover:bg-stone-100 hover:text-stone-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-stone-400 disabled:cursor-not-allowed disabled:opacity-35';

const LAYOUT_OPTIONS: ReadonlyArray<{
  mode: LayoutMode;
  label: string;
  hint: string;
  icon: typeof Rows3;
}> = [
  {
    mode: 'hierarchical',
    label: 'Jerárquico amplio',
    hint: 'Abuelos, padres, hijos y nietos en filas separadas',
    icon: TreePine,
  },
  {
    mode: 'vertical',
    label: 'Vertical',
    hint: 'Generaciones de arriba a abajo',
    icon: Rows3,
  },
  {
    mode: 'horizontal',
    label: 'Horizontal',
    hint: 'Generaciones de izquierda a derecha',
    icon: Columns3,
  },
  {
    mode: 'compact',
    label: 'Compacto',
    hint: 'Árbol compacto sin cruces',
    icon: Network,
  },
];

export function CanvasToolbar({ onFit, onApplyLayout, layoutBusy = false }: CanvasToolbarProps) {
  const history = useHistorySnapshot();
  const [menuOpen, setMenuOpen] = useState(false);
  const menuWrapperRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const onPointerDown = (event: PointerEvent) => {
      const wrapper = menuWrapperRef.current;
      if (!wrapper || !(event.target instanceof Node) || wrapper.contains(event.target)) return;
      setMenuOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMenuOpen(false);
    };
    document.addEventListener('pointerdown', onPointerDown);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [menuOpen]);

  return (
    <div
      data-testid="canvas-toolbar"
      role="toolbar"
      aria-label="Herramientas del lienzo"
      className="absolute bottom-4 left-1/2 z-20 flex -translate-x-1/2 items-center gap-0.5 rounded-xl border border-stone-200/90 bg-white/90 p-1 shadow-[0_4px_16px_rgba(28,25,23,0.08)] backdrop-blur-sm"
    >
      <button
        type="button"
        data-testid="undo-button"
        aria-label="Deshacer"
        title="Deshacer (Ctrl/Cmd+Z)"
        disabled={!history.canUndo}
        onClick={() => {
          void undoLast();
        }}
        className={BUTTON_CLASS}
      >
        <Undo2 className="h-4 w-4" aria-hidden="true" />
      </button>
      <button
        type="button"
        data-testid="redo-button"
        aria-label="Rehacer"
        title="Rehacer (Ctrl/Cmd+Shift+Z)"
        disabled={!history.canRedo}
        onClick={() => {
          void redoLast();
        }}
        className={BUTTON_CLASS}
      >
        <Redo2 className="h-4 w-4" aria-hidden="true" />
      </button>
      <span className="mx-0.5 h-4 w-px bg-stone-200" aria-hidden="true" />
      <div ref={menuWrapperRef} className="relative">
        <button
          type="button"
          data-testid="layout-menu-button"
          aria-label="Ordenar árbol automáticamente"
          aria-haspopup="menu"
          aria-expanded={menuOpen}
          title="Ordenar árbol automáticamente"
          disabled={layoutBusy}
          onClick={() => setMenuOpen((value) => !value)}
          className="inline-flex h-8 items-center gap-1 rounded-lg px-2 text-[11px] font-medium text-stone-500 transition-colors hover:bg-stone-100 hover:text-stone-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-stone-400 disabled:cursor-not-allowed disabled:opacity-35"
        >
          <LayoutGrid className="h-4 w-4" aria-hidden="true" />
          <span>Ordenar</span>
        </button>
        {menuOpen ? (
          <div
            data-testid="layout-menu"
            role="menu"
            aria-label="Opciones de distribución"
            className="absolute bottom-full left-1/2 z-30 mb-2 w-60 -translate-x-1/2 rounded-xl border border-stone-200/90 bg-white/95 p-1.5 text-left shadow-[0_8px_28px_rgba(28,25,23,0.14)] backdrop-blur-sm"
          >
            <p className="px-2 pb-1 pt-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-stone-400">
              Distribución automática
            </p>
            {LAYOUT_OPTIONS.map((option) => {
              const Icon = option.icon;
              return (
                <button
                  key={option.mode}
                  type="button"
                  role="menuitem"
                  data-testid={`layout-option-${option.mode}`}
                  disabled={layoutBusy}
                  onClick={() => {
                    setMenuOpen(false);
                    onApplyLayout(option.mode);
                  }}
                  className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left transition-colors hover:bg-stone-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-stone-400 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <Icon className="h-4 w-4 shrink-0 text-stone-500" aria-hidden="true" />
                  <span className="min-w-0">
                    <span className="block text-xs font-medium text-stone-700">
                      {option.label}
                    </span>
                    <span className="block text-[10px] text-stone-400">{option.hint}</span>
                  </span>
                </button>
              );
            })}
          </div>
        ) : null}
      </div>
      <span className="mx-0.5 h-4 w-px bg-stone-200" aria-hidden="true" />
      <button
        type="button"
        data-testid="fit-button"
        aria-label="Ajustar vista"
        title="Ajustar vista (F)"
        onClick={onFit}
        className={BUTTON_CLASS}
      >
        <Maximize className="h-4 w-4" aria-hidden="true" />
      </button>
    </div>
  );
}
