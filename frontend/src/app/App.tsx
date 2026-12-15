import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
import { Toaster } from 'sonner';
import { ApiHealthIndicator, RootCard } from '@/features/canvas';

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
      <div data-testid="app-shell" className="canvas-grid relative h-dvh w-full overflow-hidden">
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-white/40 via-transparent to-stone-100/60" />
        <header className="relative z-10 flex items-center justify-between px-4 py-3">
          <span className="text-xs font-semibold uppercase tracking-[0.18em] text-stone-400">
            Tree
          </span>
          <ApiHealthIndicator />
        </header>
        <main className="relative z-10 flex h-[calc(100dvh-3rem)] w-full items-center justify-center p-6">
          <RootCard />
        </main>
      </div>
      <Toaster position="bottom-right" />
    </QueryClientProvider>
  );
}
