import { Sparkles } from 'lucide-react';
import { useWorkspaceStore } from '@/core/state/workspaceStore';

export interface AiChatButtonProps {
  open: boolean;
  onToggle: () => void;
}

export function AiChatButton({ open, onToggle }: AiChatButtonProps) {
  const treeId = useWorkspaceStore((state) => state.tree?.id ?? null);

  return (
    <button
      type="button"
      data-testid="ai-chat-button"
      aria-label="Preguntar al árbol"
      aria-expanded={open}
      aria-haspopup="dialog"
      disabled={!treeId}
      title={treeId ? 'Preguntar al árbol' : 'Cargando tu árbol…'}
      onClick={onToggle}
      className="inline-flex items-center gap-1.5 rounded-full border border-stone-200/90 bg-white/90 px-3 py-1.5 text-xs font-medium text-stone-600 shadow-sm backdrop-blur-sm transition-colors hover:bg-white hover:text-stone-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400 disabled:cursor-not-allowed disabled:opacity-50"
    >
      <Sparkles className="size-3.5" aria-hidden="true" />
      <span>Preguntar</span>
    </button>
  );
}
