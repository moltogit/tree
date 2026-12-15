import { useRef, useState } from 'react';
import { Loader2, Upload } from 'lucide-react';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { importGedcomFile } from './actions';

export function GedcomImportButton() {
  const treeId = useWorkspaceStore((state) => state.tree?.id ?? null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleFile(file: File | undefined) {
    if (!file || busy) return;
    setBusy(true);
    try {
      await importGedcomFile(file);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button
        type="button"
        aria-label="Importar GEDCOM"
        title={treeId ? 'Importar archivo GEDCOM (.ged)' : 'Cargando tu árbol…'}
        disabled={!treeId || busy}
        onClick={() => inputRef.current?.click()}
        className="inline-flex items-center gap-1.5 rounded-full border border-stone-200/90 bg-white/90 px-3 py-1.5 text-xs font-medium text-stone-600 shadow-sm backdrop-blur-sm transition-colors hover:bg-white hover:text-stone-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-400 disabled:cursor-not-allowed disabled:opacity-50"
      >
        {busy ? (
          <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
        ) : (
          <Upload className="size-3.5" aria-hidden="true" />
        )}
        <span>Importar</span>
      </button>
      <input
        ref={inputRef}
        data-testid="gedcom-file-input"
        type="file"
        accept=".ged,text/x-gedcom"
        aria-label="Importar archivo GEDCOM"
        className="hidden"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = '';
          void handleFile(file);
        }}
      />
    </>
  );
}
