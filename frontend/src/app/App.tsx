import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
import { Toaster } from 'sonner';
import { ApiHealthIndicator, CanvasPage } from '@/features/canvas';
import { CommandPalette, InspectorDrawer } from '@/features/inspector';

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

export function App() {
  const [queryClient] = useState(createQueryClient);

  return (
    <QueryClientProvider client={queryClient}>
      <div
        data-testid="app-shell"
        className="canvas-grid relative h-dvh w-full overflow-hidden"
      >
        <CanvasPage />
        <header className="pointer-events-none absolute inset-x-0 top-0 z-30 flex items-center justify-between px-4 py-3">
          <span className="text-xs font-semibold uppercase tracking-[0.18em] text-stone-400">
            Tree
          </span>
          <div className="pointer-events-auto">
            <ApiHealthIndicator />
          </div>
        </header>
        <InspectorDrawer />
        <CommandPalette />
      </div>
      <Toaster position="bottom-right" />
    </QueryClientProvider>
  );
}
