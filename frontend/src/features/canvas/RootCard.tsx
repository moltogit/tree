import { Card } from '@/shared/ui/Card';

export function RootCard() {
  return (
    <Card
      data-testid="root-card"
      className="min-w-64 px-6 py-5 text-center transition-shadow focus-within:ring-2 focus-within:ring-stone-300"
    >
      <span className="text-sm font-medium tracking-tight text-stone-700">
        Empezá acá — escribí un nombre
      </span>
    </Card>
  );
}
