import type { GedcomExportResponse } from '@/shared/api/treeApi';

export function downloadGedcomFile(response: GedcomExportResponse): void {
  const filename = response.filename.toLowerCase().endsWith('.ged')
    ? response.filename
    : `${response.filename || 'arbol'}.ged`;
  const blob = new Blob([response.gedcom], { type: 'text/x-gedcom;charset=utf-8' });
  if (
    typeof URL === 'undefined' ||
    typeof URL.createObjectURL !== 'function' ||
    typeof document === 'undefined'
  ) {
    return;
  }
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.style.display = 'none';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  if (typeof URL.revokeObjectURL === 'function') {
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  }
}
