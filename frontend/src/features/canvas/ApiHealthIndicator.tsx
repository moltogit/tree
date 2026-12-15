import { useQuery } from '@tanstack/react-query';
import { getHealth } from '@/shared/api/http';

const DOT_CLASS = {
  ok: 'bg-emerald-500',
  offline: 'bg-rose-400',
  pending: 'bg-stone-300',
} as const;

export function ApiHealthIndicator() {
  const { data, isPending, isSuccess } = useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => getHealth(signal),
  });

  const state = isPending ? 'pending' : isSuccess && data.status === 'ok' ? 'ok' : 'offline';
  const label = state === 'pending' ? '...' : state;

  return (
    <div
      data-testid="api-health"
      role="status"
      aria-label={`Estado de la API: ${label}`}
      className="flex items-center gap-1.5 rounded-full border border-stone-200/80 bg-white/80 px-2.5 py-1 text-[11px] font-medium tracking-wide text-stone-500 backdrop-blur-sm"
    >
      <span className={`h-1.5 w-1.5 rounded-full ${DOT_CLASS[state]}`} aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}
