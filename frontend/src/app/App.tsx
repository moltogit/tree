import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
import { Toaster } from 'sonner';
import { AiChatButton, AiChatDrawer } from '@/features/ai-chat';
import { ApiHealthIndicator, CanvasPage } from '@/features/canvas';
import { DedupBadge } from '@/features/dedup';
import { GedcomDropzone, GedcomImportButton } from '@/features/gedcom';
import { HistoryDrawer } from '@/features/history';
import { CommandPalette, InspectorDrawer } from '@/features/inspector';
import { MediaSync } from '@/features/media';
import { ShareButton, SharedTreeView } from '@/features/sharing';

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
  const shareToken = getShareToken();

  return (
    <QueryClientProvider client={queryClient}>
      {shareToken !== null ? (
        <div data-testid="app-shell" className="min-h-dvh w-full">
          <SharedTreeView token={shareToken} />
        </div>
      ) : (
        <div
          data-testid="app-shell"
          className="canvas-grid relative h-dvh w-full overflow-hidden"
        >
          <MediaSync />
          <GedcomDropzone />
          <CanvasPage />
          <header className="pointer-events-none absolute inset-x-0 top-0 z-40 flex items-center justify-between gap-3 px-4 py-3">
            <span className="text-xs font-semibold uppercase tracking-[0.18em] text-stone-400">
              Tree
            </span>
            <div className="pointer-events-auto flex flex-wrap items-center justify-end gap-1.5">
              <DedupBadge />
              <AiChatButton
                open={aiChatOpen}
                onToggle={() => setAiChatOpen((value) => !value)}
              />
              <GedcomImportButton />
              <ShareButton />
              <HistoryDrawer />
              <ApiHealthIndicator />
            </div>
          </header>
          <AiChatDrawer open={aiChatOpen} onClose={() => setAiChatOpen(false)} />
          <InspectorDrawer />
          <CommandPalette />
        </div>
      )}
      <Toaster position="bottom-right" />
    </QueryClientProvider>
  );
}
