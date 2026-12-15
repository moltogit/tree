import { useEffect, useRef, useState } from 'react';
import { FileUp } from 'lucide-react';
import {
  dataTransferHasGedcom,
  getDataTransferFiles,
  getFirstGedcomFile,
  importGedcomFile,
} from './actions';

export function GedcomDropzone() {
  const [active, setActive] = useState(false);
  const depthRef = useRef(0);

  useEffect(() => {
    const onDragEnter = (event: DragEvent) => {
      if (!dataTransferHasGedcom(event.dataTransfer)) return;
      event.preventDefault();
      depthRef.current += 1;
      setActive(true);
    };

    const onDragOver = (event: DragEvent) => {
      if (!dataTransferHasGedcom(event.dataTransfer)) return;
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = 'copy';
      setActive(true);
    };

    const onDragLeave = () => {
      if (depthRef.current <= 0) return;
      depthRef.current -= 1;
      if (depthRef.current === 0) setActive(false);
    };

    const onDrop = (event: DragEvent) => {
      const files = getDataTransferFiles(event.dataTransfer);
      const file = getFirstGedcomFile(files);
      depthRef.current = 0;
      setActive(false);
      if (!file) return;
      event.preventDefault();
      void importGedcomFile(file);
    };

    window.addEventListener('dragenter', onDragEnter);
    window.addEventListener('dragover', onDragOver);
    window.addEventListener('dragleave', onDragLeave);
    window.addEventListener('drop', onDrop);
    return () => {
      window.removeEventListener('dragenter', onDragEnter);
      window.removeEventListener('dragover', onDragOver);
      window.removeEventListener('dragleave', onDragLeave);
      window.removeEventListener('drop', onDrop);
    };
  }, []);

  if (!active) return null;

  return (
    <div
      data-testid="gedcom-dropzone"
      role="status"
      aria-live="polite"
      className="pointer-events-none fixed inset-0 z-[60] flex items-center justify-center bg-stone-900/5 p-6"
    >
      <div className="flex flex-col items-center gap-2 rounded-2xl border-2 border-dashed border-stone-400 bg-white/95 px-8 py-6 text-center shadow-[0_18px_48px_rgba(28,25,23,0.16)] backdrop-blur-sm">
        <FileUp className="size-6 text-stone-500" aria-hidden="true" />
        <p className="text-sm font-semibold tracking-tight text-stone-700">
          Soltá tu archivo .ged para importar
        </p>
        <p className="text-[11px] text-stone-400">
          Se fusionará con tu árbol actual y se creará un snapshot previo.
        </p>
      </div>
    </div>
  );
}
