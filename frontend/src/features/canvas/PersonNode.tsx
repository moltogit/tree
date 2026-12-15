import { memo, useEffect, useMemo, useRef, useState, type DragEvent } from 'react';
import {
  Baby,
  Heart,
  Info,
  Loader2,
  Paperclip,
  Trash2,
  UserPlus,
} from 'lucide-react';
import { toast } from 'sonner';
import { Handle, NodeToolbar, Position, type Node, type NodeProps } from '@xyflow/react';
import { useMediaStore } from '@/core/state/mediaStore';
import { useWorkspaceStore } from '@/core/state/workspaceStore';
import {
  dataTransferHasGedcom,
  getDataTransferFiles,
  isGedcomFile,
} from '@/features/gedcom';
import { mediaContentUrl } from '@/shared/api/treeApi';
import { uploadPersonFile } from '@/features/media';
import { renamePersonInline } from './actions';
import { PersonQuickFields } from './PersonQuickFields';
import { useCanvasActions, useDragFeedback, type PersonNodeData } from './canvasContext';

export type PersonFlowNode = Node<PersonNodeData, 'person'>;

const ROOT_PLACEHOLDER = 'Empezá acá — escribí un nombre';
const DEFAULT_NAME = 'Sin nombre';

const HANDLE_STYLE = {
  width: 12,
  height: 12,
  background: '#d6d3d1',
  border: '2px solid #ffffff',
  boxShadow: '0 1px 3px rgba(28,25,23,0.25)',
} as const;

const TOOLBAR_BUTTON_CLASS =
  'nodrag nopan inline-flex items-center gap-1 rounded-lg px-2 py-1.5 text-[11px] font-medium text-stone-600 transition-colors hover:bg-stone-100 hover:text-stone-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-stone-400';

interface PersonNameEditorProps {
  personId: string;
  initialValue: string;
  isRoot: boolean;
}

function PersonNameEditor({ personId, initialValue, isRoot }: PersonNameEditorProps) {
  const [draft, setDraft] = useState(initialValue);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const cancelledRef = useRef(false);
  const committedRef = useRef(false);

  useEffect(() => {
    let cancelled = false;
    const timers: number[] = [];

    const focusInput = (): void => {
      if (cancelled) return;
      if (useWorkspaceStore.getState().editingPersonId !== personId) return;
      const input = inputRef.current;
      if (!input || document.activeElement === input) return;
      const active = document.activeElement;
      if (
        active instanceof HTMLElement &&
        active !== document.body &&
        (active.tagName === 'INPUT' ||
          active.tagName === 'TEXTAREA' ||
          active.tagName === 'SELECT' ||
          active.isContentEditable)
      ) {
        return;
      }
      input.focus({ preventScroll: true });
      input.select();
    };

    focusInput();
    for (const delay of [40, 120, 260, 420]) {
      timers.push(window.setTimeout(focusInput, delay));
    }
    return () => {
      cancelled = true;
      for (const timer of timers) window.clearTimeout(timer);
    };
  }, [personId]);

  function finishEditing(value: string): void {
    if (committedRef.current || cancelledRef.current) return;
    committedRef.current = true;
    useWorkspaceStore.getState().stopEditing();
    const trimmed = value.trim();
    if (trimmed) {
      const current = useWorkspaceStore.getState().persons[personId]?.display_name;
      if (trimmed !== current) {
        void renamePersonInline(personId, trimmed);
      }
    }
  }

  function cancelEditing(): void {
    cancelledRef.current = true;
    useWorkspaceStore.getState().stopEditing();
  }

  return (
    <input
      ref={inputRef}
      data-testid="person-name-input"
      aria-label={isRoot ? 'Nombre de la persona raíz' : 'Nombre de la persona'}
      value={draft}
      placeholder={isRoot ? ROOT_PLACEHOLDER : DEFAULT_NAME}
      autoFocus
      maxLength={200}
      onChange={(event) => setDraft(event.target.value)}
      onClick={(event) => event.stopPropagation()}
      onDoubleClick={(event) => event.stopPropagation()}
      onKeyDown={(event) => {
        if (event.key === 'Enter') {
          event.preventDefault();
          event.stopPropagation();
          finishEditing(draft);
        } else if (event.key === 'Escape') {
          event.preventDefault();
          event.stopPropagation();
          cancelEditing();
        }
      }}
      onBlur={(event) => {
        const next = event.relatedTarget as HTMLElement | null;
        const focusStolen =
          next === null ||
          next === document.body ||
          Boolean(next.closest('.react-flow'));
        if (focusStolen) {
          window.setTimeout(() => {
            const store = useWorkspaceStore.getState();
            if (store.editingPersonId !== personId) return;
            if (!isRoot && store.selectedPersonId !== personId) {
              finishEditing(draft);
              return;
            }
            const input = inputRef.current;
            if (input) {
              input.focus({ preventScroll: true });
              if (draft.trim() === '') input.select();
            }
          }, 0);
          return;
        }
        finishEditing(draft);
      }}
      className="nodrag nopan w-full rounded-md border border-stone-300 bg-white px-1.5 py-0.5 text-sm font-medium tracking-tight text-stone-900 outline-none placeholder:font-normal placeholder:text-stone-400 focus:border-stone-500 focus:ring-2 focus:ring-stone-200"
    />
  );
}

function dragHasFiles(dataTransfer: DataTransfer | null): boolean {
  if (!dataTransfer) return false;
  if (getDataTransferFiles(dataTransfer).length > 0) return true;
  const types = Array.from(dataTransfer.types ?? []);
  return types.includes('Files');
}

function PersonNodeComponent({ id, data, selected }: NodeProps<PersonFlowNode>) {
  const { person, isRoot, isEditing } = data;
  const actions = useCanvasActions();
  const dragFeedback = useDragFeedback();
  const media = useMediaStore((state) => state.media);
  const sources = useMediaStore((state) => state.sources);
  const kinshipHighlight = useWorkspaceStore((state) => state.kinshipHighlight);
  const kinshipStartPersonId = useWorkspaceStore((state) => state.kinshipStartPersonId);
  const isKinshipHighlighted = kinshipHighlight?.pathPersonIds.includes(id) ?? false;
  const isKinshipStart = kinshipStartPersonId === id;
  const [fileDropActive, setFileDropActive] = useState(false);
  const [uploading, setUploading] = useState(false);

  const avatar = useMemo(() => {
    let chosen: (typeof media)[number] | null = null;
    for (const item of media) {
      if (item.person_id !== id || item.role !== 'avatar') continue;
      if (!chosen || item.created_at >= chosen.created_at) chosen = item;
    }
    return chosen;
  }, [media, id]);

  const hasDocument = useMemo(
    () =>
      sources.some((source) => source.person_id === id) ||
      media.some((item) => item.person_id === id && item.role === 'document'),
    [sources, media, id],
  );

  const isTarget = dragFeedback?.targetId === id;
  const isValidTarget = isTarget && dragFeedback?.valid === true;
  const isInvalidTarget = isTarget && dragFeedback?.valid === false;

  const isEmptyName = person.display_name === DEFAULT_NAME || person.display_name.trim() === '';
  const initialDraft = isEmptyName ? '' : person.display_name;

  const cardClasses = [
    'relative flex min-h-[92px] w-56 flex-col justify-center rounded-2xl border bg-white/95 px-3.5 py-2.5 text-left shadow-[0_1px_2px_rgba(28,25,23,0.04),0_8px_24px_rgba(28,25,23,0.06)] transition-[box-shadow,border-color,background-color] backdrop-blur-sm',
    selected
      ? 'border-stone-500 ring-2 ring-stone-400/60 shadow-[0_2px_4px_rgba(28,25,23,0.08),0_12px_32px_rgba(28,25,23,0.12)]'
      : 'border-stone-200/90 hover:border-stone-300',
    isKinshipHighlighted
      ? '!border-indigo-400 !bg-indigo-50/70 ring-2 ring-indigo-500/70 shadow-[0_2px_4px_rgba(79,70,229,0.12),0_12px_32px_rgba(79,70,229,0.18)]'
      : '',
    isKinshipStart ? '!border-indigo-400 ring-2 ring-indigo-400/60' : '',
    isValidTarget ? '!border-emerald-500 !bg-emerald-50/90 ring-2 ring-emerald-400/70' : '',
    isInvalidTarget ? '!border-rose-500 !bg-rose-50/90 ring-2 ring-rose-400/70' : '',
    fileDropActive ? '!border-sky-400 !bg-sky-50/90 ring-2 ring-sky-300/70' : '',
  ]
    .filter(Boolean)
    .join(' ');

  async function handleFileDrop(file: File) {
    const treeId = useWorkspaceStore.getState().tree?.id ?? null;
    if (!treeId) {
      toast.error('El árbol todavía no está listo');
      return;
    }
    setUploading(true);
    try {
      await uploadPersonFile(treeId, id, file);
    } finally {
      setUploading(false);
    }
  }

  function handleDragOver(event: DragEvent<HTMLDivElement>) {
    if (!dragHasFiles(event.dataTransfer)) return;
    if (dataTransferHasGedcom(event.dataTransfer)) {
      setFileDropActive(false);
      return;
    }
    event.preventDefault();
    event.stopPropagation();
    if (event.dataTransfer) event.dataTransfer.dropEffect = 'copy';
    setFileDropActive(true);
  }

  function handleDragLeave(event: DragEvent<HTMLDivElement>) {
    const related = event.relatedTarget;
    if (related instanceof Node && event.currentTarget.contains(related)) return;
    setFileDropActive(false);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    const files = getDataTransferFiles(event.dataTransfer);
    const file = files[0];
    setFileDropActive(false);
    if (!file) return;
    if (isGedcomFile(file)) return;
    event.preventDefault();
    event.stopPropagation();
    void handleFileDrop(file);
  }

  const isPlaceholderShown = isRoot && isEmptyName && !isEditing;

  const content = (
    <>
      <div className="flex min-w-0 items-center gap-2.5">
        {avatar ? (
          <img
            data-testid={`person-avatar-${person.id}`}
            src={mediaContentUrl(avatar.id)}
            alt={`Foto de ${person.display_name || DEFAULT_NAME}`}
            className="size-9 shrink-0 rounded-full border border-stone-200 object-cover"
          />
        ) : null}
        <div className="min-w-0 flex-1">
          {isEditing ? (
            <PersonNameEditor
              key={id}
              personId={id}
              initialValue={initialDraft}
              isRoot={isRoot}
            />
          ) : (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={(event) => {
                  if (event.shiftKey) return;
                  event.stopPropagation();
                  actions.onStartEditing(id);
                }}
                className={`nodrag block min-w-0 max-w-full truncate rounded text-left text-sm font-medium tracking-tight focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-stone-300 ${
                  isPlaceholderShown || isEmptyName
                    ? 'text-stone-400'
                    : 'cursor-text text-stone-800 hover:text-stone-950'
                }`}
                title="Editar nombre"
              >
                {isPlaceholderShown
                  ? ROOT_PLACEHOLDER
                  : isEmptyName
                    ? DEFAULT_NAME
                    : person.display_name}
              </button>
              {hasDocument ? (
                <span
                  data-testid={`person-doc-${person.id}`}
                  aria-label="Documentos adjuntos"
                  title="Documentos adjuntos"
                  className="inline-flex shrink-0 items-center text-stone-400"
                >
                  <Paperclip className="size-3" aria-hidden="true" />
                </span>
              ) : null}
            </div>
          )}
        </div>
      </div>
      {!isEditing ? <PersonQuickFields person={person} /> : null}
      {isInvalidTarget && dragFeedback?.reason ? (
        <div
          role="tooltip"
          className="pointer-events-none absolute -top-9 left-1/2 z-20 -translate-x-1/2 whitespace-nowrap rounded-md bg-rose-600 px-2 py-1 text-[11px] font-medium text-white shadow-md"
        >
          {dragFeedback.reason}
        </div>
      ) : null}
      {isValidTarget ? (
        <div
          role="tooltip"
          className="pointer-events-none absolute -top-9 left-1/2 z-20 -translate-x-1/2 whitespace-nowrap rounded-md bg-emerald-600 px-2 py-1 text-[11px] font-medium text-white shadow-md"
        >
          Soltar para vincular
        </div>
      ) : null}
      {uploading ? (
        <span
          data-testid={`person-uploading-${person.id}`}
          className="pointer-events-none absolute bottom-1.5 right-2 text-stone-400"
          aria-label="Subiendo archivo"
        >
          <Loader2 className="size-3 animate-spin" aria-hidden="true" />
        </span>
      ) : null}
    </>
  );

  return (
    <div
      data-testid={`person-node-${id}`}
      data-person-name={person.display_name}
      data-kinship-highlight={isKinshipHighlighted ? 'true' : undefined}
      data-kinship-start={isKinshipStart ? 'true' : undefined}
      data-link-feedback={isValidTarget ? 'valid' : isInvalidTarget ? 'invalid' : undefined}
      data-file-dropzone={fileDropActive ? 'active' : undefined}
      className="relative w-56"
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
    >
      {isRoot ? (
        <div data-testid="root-card" className={cardClasses}>
          {content}
          <span className="pointer-events-none absolute right-2 top-1.5 text-[9px] font-semibold uppercase tracking-[0.16em] text-stone-300">
            Raíz
          </span>
        </div>
      ) : (
        <div className={cardClasses}>{content}</div>
      )}

      <Handle
        id="top"
        type="source"
        position={Position.Top}
        data-testid={`handle-top-${id}`}
        aria-label="Conector superior: agregar padre o madre"
        style={HANDLE_STYLE}
      />
      <Handle
        id="right"
        type="source"
        position={Position.Right}
        data-testid={`handle-right-${id}`}
        aria-label="Conector derecho: agregar pareja"
        style={HANDLE_STYLE}
      />
      <Handle
        id="bottom"
        type="source"
        position={Position.Bottom}
        data-testid={`handle-bottom-${id}`}
        aria-label="Conector inferior: agregar hijo o hija"
        style={HANDLE_STYLE}
      />
      <Handle
        id="left"
        type="source"
        position={Position.Left}
        data-testid={`handle-left-${id}`}
        aria-label="Conector izquierdo: agregar pareja"
        style={HANDLE_STYLE}
      />

      <NodeToolbar
        nodeId={id}
        isVisible={Boolean(selected)}
        position={Position.Top}
        offset={14}
      >
        <div
          data-testid="node-toolbar"
          role="toolbar"
          aria-label={`Acciones para ${person.display_name || DEFAULT_NAME}`}
          className="nodrag nopan flex items-center gap-0.5 rounded-xl border border-stone-200/90 bg-white/95 p-1 shadow-[0_4px_16px_rgba(28,25,23,0.12)] backdrop-blur-sm"
        >
          <button
            type="button"
            data-testid="add-parent"
            aria-label="Agregar padre o madre"
            title="Agregar padre o madre"
            className={TOOLBAR_BUTTON_CLASS}
            onClick={(event) => {
              event.stopPropagation();
              actions.onAddRelative(id, 'parent');
            }}
          >
            <UserPlus className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Padre/Madre</span>
          </button>
          <button
            type="button"
            data-testid="add-partner"
            aria-label="Agregar pareja"
            title="Agregar pareja"
            className={TOOLBAR_BUTTON_CLASS}
            onClick={(event) => {
              event.stopPropagation();
              actions.onAddRelative(id, 'partner');
            }}
          >
            <Heart className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Pareja</span>
          </button>
          <button
            type="button"
            data-testid="add-child"
            aria-label="Agregar hijo o hija"
            title="Agregar hijo o hija"
            className={TOOLBAR_BUTTON_CLASS}
            onClick={(event) => {
              event.stopPropagation();
              actions.onAddRelative(id, 'child');
            }}
          >
            <Baby className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Hijo/a</span>
          </button>
          <button
            type="button"
            data-testid="details-button"
            aria-label="Ver detalles"
            title="Ver detalles"
            className={TOOLBAR_BUTTON_CLASS}
            onClick={(event) => {
              event.stopPropagation();
              actions.onOpenInspector(id);
            }}
          >
            <Info className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Detalles</span>
          </button>
          <button
            type="button"
            data-testid="delete-person-button"
            aria-label="Eliminar persona"
            title="Eliminar persona"
            className={`${TOOLBAR_BUTTON_CLASS} hover:bg-rose-50 hover:text-rose-700`}
            onClick={(event) => {
              event.stopPropagation();
              actions.onDeletePerson(id);
            }}
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Eliminar</span>
          </button>
        </div>
      </NodeToolbar>
    </div>
  );
}

export const PersonNode = memo(PersonNodeComponent);
