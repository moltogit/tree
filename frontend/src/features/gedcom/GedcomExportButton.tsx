import { useState } from 'react';
import { Download, Loader2 } from 'lucide-react';
import { toast } from 'sonner';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { ApiError } from '@/shared/api/http';
import { exportGedcom } from '@/shared/api/treeApi';
import { downloadGedcomFile } from '@/features/history';

function exportErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.detail ?? error.message;
  if (error instanceof Error && error.message) return error.message;
  return 'No se pudo exportar el GEDCOM';
}

export function GedcomExportButton() {
  const treeId = useWorkspaceStore((state) => state.tree?.id ?? null);
  const [busy, setBusy] = useState(false);

  async function handleExport() {
    if (!treeId || busy) return;
    setBusy(true);
    try {
      const response = await exportGedcom(treeId);
      downloadGedcomFile(response);
      toast.success('GEDCOM exportado');
    } catch (caught) {
      toast.error(exportErrorMessage(caught), {
        id: 'gedcom-export-button-error',
        action: {
          label: 'Reintentar',
          onClick: () => {
            void handleExport();
          },
        },
      });
    } finally {
      setBusy(false);
    }
  }

  return (
    <button
      type="button"
      data-testid="export-gedcom-button"
      aria-label="Exportar GEDCOM"
      title={treeId ? 'Exportar árbol a archivo GEDCOM (.ged)' : 'Cargando tu árbol…'}
      disabled={!treeId || busy}
      onClick={() => {
        void handleExport();
      }}
      className="inline-flex items-center gap-1.5 rounded-full border border-stone-200/90 bg-white/90 px-3 py-1.5 text-xs font-medium text-stone-600 shadow-sm backdrop-blur-sm transition-colors hover:bg-white hover:text-stone-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400 disabled:cursor-not-allowed disabled:opacity-50"
    >
      {busy ? (
        <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
      ) : (
        <Download className="size-3.5" aria-hidden="true" />
      )}
      <span>Exportar</span>
    </button>
  );
}
