import { toast } from 'sonner';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import { ApiError } from '@/shared/api/http';
import { getSubgraph, importGedcom } from '@/shared/api/treeApi';
import { resetCanvasHistory } from '@/features/canvas/history';
import { notifyHistoryChanged } from '@/features/history/events';
import { notifyMediaChanged } from '@/features/media/events';

export function isGedcomFile(file: File): boolean {
  const name = file.name.toLowerCase();
  return (
    name.endsWith('.ged') ||
    file.type === 'text/x-gedcom' ||
    file.type === 'application/x-gedcom'
  );
}

export function getDataTransferFiles(dataTransfer: DataTransfer | null): File[] {
  if (!dataTransfer) return [];
  const files: File[] = [];
  if (dataTransfer.files && dataTransfer.files.length > 0) {
    for (const file of Array.from(dataTransfer.files)) {
      files.push(file);
    }
  } else if (dataTransfer.items && dataTransfer.items.length > 0) {
    for (const item of Array.from(dataTransfer.items)) {
      if (item.kind !== 'file') continue;
      const file = item.getAsFile();
      if (file) files.push(file);
    }
  }
  return files;
}

export function dataTransferHasGedcom(dataTransfer: DataTransfer | null): boolean {
  if (!dataTransfer) return false;
  const files = getDataTransferFiles(dataTransfer);
  if (files.length > 0) return files.some(isGedcomFile);
  if (dataTransfer.items && dataTransfer.items.length > 0) {
    for (const item of Array.from(dataTransfer.items)) {
      if (item.kind !== 'file') continue;
      if (item.type === 'text/x-gedcom' || item.type === 'application/x-gedcom') return true;
    }
  }
  return false;
}

export function getFirstGedcomFile(files: Iterable<File>): File | null {
  for (const file of files) {
    if (isGedcomFile(file)) return file;
  }
  return null;
}

async function readFileText(file: File): Promise<string> {
  if (typeof file.text === 'function') {
    return file.text();
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(typeof reader.result === 'string' ? reader.result : '');
    reader.onerror = () => reject(new Error('No se pudo leer el archivo'));
    reader.readAsText(file);
  });
}

function gedcomErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.detail ?? error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

export async function importGedcomFile(file: File): Promise<boolean> {
  if (!isGedcomFile(file)) return false;
  const treeId = useWorkspaceStore.getState().tree?.id ?? null;
  if (!treeId) {
    toast.error('El árbol todavía no está listo para importar');
    return false;
  }
  try {
    const gedcom = await readFileText(file);
    const response = await importGedcom(treeId, {
      gedcom,
      filename: file.name,
      mode: 'merge',
    });
    toast.success(
      `Árbol importado: ${response.imported_persons} personas, ${response.imported_unions} uniones`,
    );
    const subgraph = await getSubgraph(treeId);
    useWorkspaceStore.getState().setGraph(subgraph);
    resetCanvasHistory();
    notifyHistoryChanged();
    notifyMediaChanged();
    return true;
  } catch (caught) {
    toast.error(gedcomErrorMessage(caught, 'No se pudo importar el archivo GEDCOM'), {
      id: 'gedcom-import-error',
      action: {
        label: 'Reintentar',
        onClick: () => {
          void importGedcomFile(file);
        },
      },
    });
    return false;
  }
}

export function handleGedcomDropFiles(files: Iterable<File>): Promise<boolean> | null {
  const file = getFirstGedcomFile(files);
  if (!file) return null;
  return importGedcomFile(file);
}
