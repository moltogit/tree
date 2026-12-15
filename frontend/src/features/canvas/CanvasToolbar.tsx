import { Maximize, Redo2, Undo2 } from 'lucide-react';
import { redoLast, undoLast } from './actions';
import { useHistorySnapshot } from './history';

interface CanvasToolbarProps {
  onFit: () => void;
}

const BUTTON_CLASS =
  'inline-flex h-8 w-8 items-center justify-center rounded-lg text-stone-500 transition-colors hover:bg-stone-100 hover:text-stone-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-stone-400 disabled:cursor-not-allowed disabled:opacity-35';

export function CanvasToolbar({ onFit }: CanvasToolbarProps) {
  const history = useHistorySnapshot();

  return (
    <div
      data-testid="canvas-toolbar"
      role="toolbar"
      aria-label="Herramientas del lienzo"
      className="absolute bottom-4 left-1/2 z-10 flex -translate-x-1/2 items-center gap-0.5 rounded-xl border border-stone-200/90 bg-white/90 p-1 shadow-[0_4px_16px_rgba(28,25,23,0.08)] backdrop-blur-sm"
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
