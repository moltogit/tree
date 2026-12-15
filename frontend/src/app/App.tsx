import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
import { Toaster } from 'sonner';
import { AiChatButton, AiChatDrawer } from '@/features/ai-chat';
import { OriginsView, TimelineView } from '@/features/analytics';
import { ApiHealthIndicator, CanvasPage } from '@/features/canvas';
import { DedupBadge } from '@/features/dedup';
import { GedcomDropzone, GedcomExportButton, GedcomImportButton } from '@/features/gedcom';
import { HistoryDrawer } from '@/features/history';
import { CommandPalette, InspectorDrawer } from '@/features/inspector';
import { MediaSync } from '@/features/media';
import { ShareButton, SharedTreeView } from '@/features/sharing';
import { useWorkspaceStore, type ActiveView } from '@/core/state/workspaceStore';

const VIEW_OPTIONS: { view: ActiveView; label: string; testId: string }[] = [
  { view: 'canvas', label: 'Árbol', testId: 'view-canvas' },
  { view: 'timeline', label: 'Timeline', testId: 'view-timeline' },
  { view: 'origins', label: 'Orígenes', testId: 'view-origins' },
];

function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
        refetchOnWindowFocus: false,
      },
    },
  });
}

function getShareToken(): string | null {
  if (typeof window === 'undefined') return null;
  const path = window.location.pathname;
  if (!path.startsWith('/share/')) return null;
  const rawToken = path.slice('/share/'.length).split('/')[0] ?? '';
  try {
    return decodeURIComponent(rawToken);
  } catch {
    return rawToken;
  }
}

export function App() {
  const [queryClient] = useState(createQueryClient);
  const [aiChatOpen, setAiChatOpen] = useState(false);
  const activeView = useWorkspaceStore((state) => state.activeView);
  const setActiveView = useWorkspaceStore((state) => state.setActiveView);
  const shareToken = getShareToken();
  const isCanvas = activeView === 'canvas';

  return (
    <QueryClientProvider client={queryClient}>
      {shareToken !== null ? (
        <div data-testid="app-shell" className="min-h-dvh w-full">
          <SharedTreeView token={shareToken} />
        </div>
      ) : (
        <div
          data-testid="app-shell"
          className={
            isCanvas
              ? 'canvas-grid relative h-dvh w-full overflow-hidden'
              : 'relative h-dvh w-full overflow-hidden bg-stone-50'
          }
        >
          {isCanvas ? (
            <>
              <MediaSync />
              <GedcomDropzone />
              <CanvasPage />
            </>
          ) : null}
          <header className="pointer-events-none absolute inset-x-0 top-0 z-40 flex flex-wrap items-start justify-between gap-2 px-4 py-3">
            <div className="pointer-events-auto flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold uppercase tracking-[0.18em] text-stone-400">
                Tree
              </span>
              <div
                data-testid="view-switcher"
                role="group"
                aria-label="Vistas del árbol"
                className="inline-flex items-center gap-0.5 rounded-full border border-stone-200/90 bg-white/90 p-0.5 shadow-sm backdrop-blur-sm"
              >
                {VIEW_OPTIONS.map((option) => {
                  const active = activeView === option.view;
                  return (
                    <button
                      key={option.view}
                      type="button"
                      data-testid={option.testId}
                      aria-pressed={active}
                      onClick={() => setActiveView(option.view)}
                      className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400 ${
                        active
                          ? 'bg-stone-800 text-white shadow-sm'
                          : 'text-stone-500 hover:bg-stone-100 hover:text-stone-800'
                      }`}
                    >
                      {option.label}
                    </button>
                  );
                })}
              </div>
            </div>
            <div className="pointer-events-auto flex flex-wrap items-center justify-end gap-1.5">
              {isCanvas ? (
                <>
                  <DedupBadge />
                  <AiChatButton
                    open={aiChatOpen}
                    onToggle={() => setAiChatOpen((value) => !value)}
                  />
                  <GedcomImportButton />
                  <GedcomExportButton />
                  <ShareButton />
                  <HistoryDrawer />
                </>
              ) : null}
              <ApiHealthIndicator />
            </div>
          </header>
          {isCanvas ? (
            <>
              <AiChatDrawer open={aiChatOpen} onClose={() => setAiChatOpen(false)} />
              <InspectorDrawer />
              <CommandPalette />
            </>
          ) : activeView === 'timeline' ? (
            <TimelineView />
          ) : (
            <OriginsView />
          )}
        </div>
      )}
      <Toaster position="bottom-right" />
    </QueryClientProvider>
  );
}
