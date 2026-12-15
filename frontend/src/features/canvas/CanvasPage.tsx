import '@xyflow/react/dist/style.css';
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type Dispatch,
  type RefObject,
  type SetStateAction,
} from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  Background,
  BackgroundVariant,
  ConnectionMode,
  Controls,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useConnection,
  useReactFlow,
  type Connection,
  type ConnectionLineComponent,
  type EdgeMouseHandler,
  type FinalConnectionState,
  type NodeChangeset,
  type NodeMouseHandler,
  type OnConnectEnd,
  type OnConnectStart,
  type OnNodeDrag,
  type XYPosition,
} from '@xyflow/react';
import { Loader2 } from 'lucide-react';
import { toast } from 'sonner';
import {
  inferDropSide,
  relationKindFromDropPosition,
  validateDrop,
  type DropSide,
} from '@/core/commands/relations';
import { useWorkspaceStore, type Link } from '@/core/state/workspaceStore';
import { KinshipPill } from '@/features/analytics/KinshipPill';
import {
  cancelKinshipLookup,
  handleKinshipShiftClick,
} from '@/features/analytics/kinship';
import {
  addRelative,
  bootstrapWorkspace,
  connectPeople,
  deletePersonAction,
  persistLayoutPositions,
  persistPersonPosition,
} from './actions';
import {
  CanvasActionsContext,
  DragFeedbackContext,
  type CanvasActionHandlers,
  type DragFeedback,
} from './canvasContext';
import { CanvasToolbar } from './CanvasToolbar';
import { CustomConnectionLine } from './ConnectionLine';
import { resetCanvasHistory } from './history';
import {
  computeLayout,
  layoutPersons,
  PERSON_NODE_HEIGHT,
  PERSON_NODE_WIDTH,
  setRenderedPositions,
  type LayoutMode,
  type PositionMap,
} from './layout';
import { PersonNode, type PersonFlowNode } from './PersonNode';
import { RelationEdge, type RelationFlowEdge } from './RelationEdge';
import { useCanvasShortcuts } from './useCanvasShortcuts';

const FIT_VIEW_PADDING = {
  top: '18%',
  right: '10%',
  bottom: '10%',
  left: '10%',
} as const;

const nodeTypes = { person: PersonNode };
const edgeTypes = { relation: RelationEdge };

interface ResolvedDropTarget {
  targetId: string;
  targetHandle: string | null;
  dropSide: DropSide | null;
}

function sameFeedback(a: DragFeedback | null, b: DragFeedback | null): boolean {
  if (a === b) return true;
  if (!a || !b) return false;
  return (
    a.sourceId === b.sourceId &&
    a.sourceHandle === b.sourceHandle &&
    a.targetId === b.targetId &&
    a.valid === b.valid &&
    a.reason === b.reason
  );
}

function getClientPoint(event: MouseEvent | TouchEvent): XYPosition | null {
  if ('changedTouches' in event) {
    const touch = event.changedTouches[0];
    if (touch) return { x: touch.clientX, y: touch.clientY };
  }
  if ('clientX' in event) {
    return { x: event.clientX, y: event.clientY };
  }
  return null;
}

function findNodeElementAt(clientX: number, clientY: number): HTMLElement | null {
  const elements =
    typeof document.elementsFromPoint === 'function'
      ? document.elementsFromPoint(clientX, clientY)
      : [document.elementFromPoint(clientX, clientY)].filter(
          (element): element is Element => element !== null,
        );
  for (const element of elements) {
    const nodeElement = element.closest('.react-flow__node');
    if (nodeElement instanceof HTMLElement && nodeElement.getAttribute('data-id')) {
      return nodeElement;
    }
  }
  return null;
}

function resolveTargetFromPoint(clientX: number, clientY: number): ResolvedDropTarget | null {
  let nodeElement: HTMLElement | null = null;
  let targetHandle: string | null = null;
  const elementAtPoint = document.elementFromPoint(clientX, clientY);
  const handleElement = elementAtPoint?.closest('.react-flow__handle');
  if (handleElement instanceof HTMLElement) {
    targetHandle = handleElement.getAttribute('data-handleid');
    const closestNode = handleElement.closest('.react-flow__node');
    if (closestNode instanceof HTMLElement) {
      nodeElement = closestNode;
    }
  }
  if (!nodeElement) {
    nodeElement = findNodeElementAt(clientX, clientY);
  }
  if (!nodeElement) return null;
  const targetId = nodeElement.getAttribute('data-id');
  if (!targetId) return null;
  const rect = nodeElement.getBoundingClientRect();
  const center = { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
  const dx = Math.abs(clientX - center.x);
  const dy = Math.abs(clientY - center.y);
  const outsideDeadZone =
    dx > Math.max(rect.width * 0.15, 14) || dy > Math.max(rect.height * 0.15, 8);
  const dropSide = outsideDeadZone
    ? inferDropSide({ x: clientX, y: clientY }, center)
    : null;
  return { targetId, targetHandle, dropSide };
}

function resolveTargetFromConnection(
  connectionState: FinalConnectionState,
  clientPoint: XYPosition | null,
): ResolvedDropTarget | null {
  const toHandle = connectionState.toHandle;
  if (toHandle && toHandle.nodeId) {
    return {
      targetId: toHandle.nodeId,
      targetHandle: toHandle.id ?? null,
      dropSide: null,
    };
  }
  if (!clientPoint) return null;
  return resolveTargetFromPoint(clientPoint.x, clientPoint.y);
}

function resolveConnectionTarget(
  connection: { toHandle: { nodeId: string; id?: string | null } | null },
  pointer: XYPosition,
  container: HTMLElement | null,
): ResolvedDropTarget | null {
  if (connection.toHandle?.nodeId) {
    return {
      targetId: connection.toHandle.nodeId,
      targetHandle: connection.toHandle.id ?? null,
      dropSide: null,
    };
  }
  if (!container) return null;
  const rect = container.getBoundingClientRect();
  return resolveTargetFromPoint(rect.left + pointer.x, rect.top + pointer.y);
}

const canvasActions: CanvasActionHandlers = {
  onStartEditing: (personId) => {
    useWorkspaceStore.getState().startEditing(personId);
  },
  onOpenInspector: (personId) => {
    useWorkspaceStore.getState().openInspector(personId);
  },
  onAddRelative: (personId, relationKind) => {
    void addRelative(personId, relationKind);
  },
  onDeletePerson: (personId) => {
    void deletePersonAction(personId);
  },
};

function CanvasLoading() {
  return (
    <div
      data-testid="canvas-loading"
      role="status"
      aria-live="polite"
      className="pointer-events-none absolute inset-0 flex items-center justify-center"
    >
      <div className="flex items-center gap-2 rounded-full border border-stone-200/80 bg-white/80 px-3 py-1.5 text-xs font-medium text-stone-500 shadow-sm backdrop-blur-sm">
        <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
        <span>Cargando tu árbol…</span>
      </div>
    </div>
  );
}

function CanvasError({ onRetry }: { onRetry: () => void }) {
  return (
    <div
      data-testid="canvas-error"
      role="alert"
      className="absolute inset-0 flex items-center justify-center p-6"
    >
      <div className="flex flex-col items-center gap-3 rounded-2xl border border-stone-200 bg-white/90 px-6 py-5 text-center shadow-sm">
        <p className="text-sm font-medium text-stone-700">No se pudo cargar el árbol</p>
        <button
          type="button"
          onClick={onRetry}
          data-testid="retry-bootstrap"
          className="rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs font-medium text-stone-700 transition-colors hover:bg-stone-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-stone-400"
        >
          Reintentar
        </button>
      </div>
    </div>
  );
}

function CanvasBootstrap() {
  const previousTreeIdRef = useRef<string | null>(null);
  const { data, isError, isPending, refetch } = useQuery({
    queryKey: ['workspace', 'bootstrap'],
    queryFn: bootstrapWorkspace,
    // Always fetch a fresh subgraph on remount (e.g. returning from Timeline):
    // a cached stale snapshot must never overwrite edits made on the canvas.
    staleTime: 0,
    gcTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: false,
    retry: false,
  });

  useEffect(() => {
    if (!data) return;
    if (previousTreeIdRef.current && previousTreeIdRef.current !== data.tree.id) {
      resetCanvasHistory();
    }
    previousTreeIdRef.current = data.tree.id;
    useWorkspaceStore.getState().setGraph(data);
  }, [data]);

  useEffect(() => {
    if (!isError) return;
    toast.error('No se pudo cargar el árbol', {
      id: 'workspace-bootstrap-error',
      action: {
        label: 'Reintentar',
        onClick: () => {
          void refetch();
        },
      },
    });
  }, [isError, refetch]);

  if (isPending) return <CanvasLoading />;
  if (isError) {
    return (
      <CanvasError
        onRetry={() => {
          void refetch();
        }}
      />
    );
  }
  if (!data) {
    return <CanvasLoading />;
  }
  return <CanvasFlow />;
}

interface DragTrackerProps {
  dragSourceRef: RefObject<{ nodeId: string; handleId: string | null } | null>;
  containerRef: RefObject<HTMLDivElement | null>;
  links: Record<string, Link>;
  setFeedback: Dispatch<SetStateAction<DragFeedback | null>>;
}

function DragTracker({
  dragSourceRef,
  containerRef,
  links,
  setFeedback,
}: DragTrackerProps) {
  const connection = useConnection<PersonFlowNode>();

  useEffect(() => {
    const source = dragSourceRef.current;
    if (!connection.inProgress || !source) {
      setFeedback((previous) => (previous === null ? previous : null));
      return;
    }
    let target = resolveConnectionTarget(
      { toHandle: connection.toHandle },
      connection.pointer,
      containerRef.current,
    );
    if (target && target.targetId === source.nodeId) {
      target = null;
    }
    if (!target) {
      setFeedback((previous) => (previous === null ? previous : null));
      return;
    }
    const validation = validateDrop(links, {
      sourceId: source.nodeId,
      sourceHandle: source.handleId,
      targetId: target.targetId,
      targetHandle: target.targetHandle,
      dropSide: target.dropSide,
    });
    const next: DragFeedback = {
      sourceId: source.nodeId,
      sourceHandle: source.handleId,
      targetId: target.targetId,
      valid: validation.valid,
      reason: validation.valid ? null : validation.reason ?? 'Relación inválida',
    };
    setFeedback((previous) => (sameFeedback(previous, next) ? previous : next));
  }, [
    connection.inProgress,
    connection.pointer,
    connection.toHandle,
    links,
    dragSourceRef,
    containerRef,
    setFeedback,
  ]);

  return null;
}

function CanvasFlow() {
  const reactFlow = useReactFlow<PersonFlowNode, RelationFlowEdge>();
  const containerRef = useRef<HTMLDivElement | null>(null);
  const dragSourceRef = useRef<{ nodeId: string; handleId: string | null } | null>(null);

  const persons = useWorkspaceStore((state) => state.persons);
  const links = useWorkspaceStore((state) => state.links);
  const selectedPersonId = useWorkspaceStore((state) => state.selectedPersonId);
  const selectedLinkId = useWorkspaceStore((state) => state.selectedLinkId);
  const editingPersonId = useWorkspaceStore((state) => state.editingPersonId);
  const focusRequest = useWorkspaceStore((state) => state.focusRequest);
  const treeId = useWorkspaceStore((state) => state.tree?.id ?? null);

  const [layoutResult, setLayoutResult] = useState<{
    key: string;
    positions: PositionMap;
  } | null>(null);
  const [dragPositions, setDragPositions] = useState<Record<string, XYPosition>>({});
  const [dragFeedback, setDragFeedback] = useState<DragFeedback | null>(null);
  const [layoutBusy, setLayoutBusy] = useState(false);
  const didInitialFitRef = useRef<string | null>(null);

  const personsList = useMemo(() => Object.values(persons), [persons]);
  const linksList = useMemo(() => Object.values(links), [links]);

  const missingKey = useMemo(
    () =>
      personsList
        .filter((person) => !person.position)
        .map((person) => person.id)
        .sort()
        .join(','),
    [personsList],
  );
  const linksKey = useMemo(
    () =>
      linksList
        .map((link) => `${link.id}:${link.source_person_id}>${link.target_person_id}:${link.kind}`)
        .join('|'),
    [linksList],
  );

  const layoutKey = `${missingKey}::${linksKey}`;
  const layoutPositions = useMemo<PositionMap>(
    () => layoutResult?.positions ?? {},
    [layoutResult],
  );
  const layoutReady = !missingKey || layoutResult?.key === layoutKey;

  useEffect(() => {
    let cancelled = false;
    if (!missingKey) {
      return () => {
        cancelled = true;
      };
    }
    const current = useWorkspaceStore.getState();
    void layoutPersons(Object.values(current.persons), Object.values(current.links)).then(
      (positions) => {
        if (cancelled) return;
        setLayoutResult({ key: layoutKey, positions });
      },
    );
    return () => {
      cancelled = true;
    };
  }, [layoutKey, missingKey]);

  const renderedPositions = useMemo<PositionMap>(() => {
    const map: PositionMap = {};
    personsList.forEach((person, index) => {
      const position = person.position ??
        layoutPositions[person.id] ?? { x: index * 260, y: 0 };
      map[person.id] = { x: position.x, y: position.y };
    });
    return map;
  }, [personsList, layoutPositions]);

  useEffect(() => {
    setRenderedPositions(renderedPositions);
  }, [renderedPositions]);

  const rootPersonId = personsList[0]?.id ?? null;
  const rootPerson = rootPersonId ? persons[rootPersonId] : undefined;
  const rootIsPlaceholder =
    rootPerson !== undefined &&
    (rootPerson.display_name === 'Sin nombre' || rootPerson.display_name.trim() === '');
  const autoEditRootRef = useRef<string | null>(null);

  useEffect(() => {
    if (!rootPerson || !rootIsPlaceholder) return;
    if (autoEditRootRef.current === rootPerson.id) return;
    autoEditRootRef.current = rootPerson.id;
    const store = useWorkspaceStore.getState();
    store.startEditing(rootPerson.id);
    store.selectPerson(null);
  }, [rootPerson, rootIsPlaceholder]);

  const nodes = useMemo<PersonFlowNode[]>(() => {
    // Wait for the initial automatic layout before mounting nodes so React
    // Flow measures them once at their final positions (avoids remounts and
    // stale measurements after an async layout pass).
    if (!layoutReady) return [];
    return personsList.map((person) => {
      const position =
        dragPositions[person.id] ??
        renderedPositions[person.id] ?? { x: 0, y: 0 };
      return {
        id: person.id,
        type: 'person',
        position,
        initialWidth: PERSON_NODE_WIDTH,
        initialHeight: PERSON_NODE_HEIGHT,
        selected: selectedPersonId === person.id,
        data: {
          person,
          isRoot: person.id === rootPersonId,
          isEditing: editingPersonId === person.id,
        },
      };
    });
  }, [
    layoutReady,
    personsList,
    dragPositions,
    renderedPositions,
    selectedPersonId,
    editingPersonId,
    rootPersonId,
  ]);

  const edges = useMemo<RelationFlowEdge[]>(() => {
    if (!layoutReady) return [];
    return linksList.map((link) => {
      const isParentChild = link.kind === 'parent_child';
      let sourceHandle: string;
      let targetHandle: string;
      if (isParentChild) {
        sourceHandle = 'bottom';
        targetHandle = 'top';
      } else {
        const sourcePos =
          dragPositions[link.source_person_id] ??
          renderedPositions[link.source_person_id];
        const targetPos =
          dragPositions[link.target_person_id] ??
          renderedPositions[link.target_person_id];
        const sourceIsLeft =
          !sourcePos || !targetPos || sourcePos.x <= targetPos.x;
        sourceHandle = sourceIsLeft ? 'right' : 'left';
        targetHandle = sourceIsLeft ? 'left' : 'right';
      }
      return {
        id: link.id,
        type: 'relation',
        source: link.source_person_id,
        target: link.target_person_id,
        sourceHandle,
        targetHandle,
        selected: selectedLinkId === link.id,
        data: { link },
        ariaLabel: isParentLinkLabel(isParentChild),
      };
    });
  }, [layoutReady, linksList, selectedLinkId, dragPositions, renderedPositions]);

  const fitAll = () => {
    useWorkspaceStore.setState({ focusRequest: null });
    void reactFlow.fitView({ padding: FIT_VIEW_PADDING, duration: 250, maxZoom: 1.25 });
  };

  const applyAutomaticLayout = (mode: LayoutMode) => {
    if (layoutBusy) return;
    setLayoutBusy(true);
    const store = useWorkspaceStore.getState();
    const personsSnapshot = Object.values(store.persons);
    const linksSnapshot = Object.values(store.links);
    void computeLayout(personsSnapshot, linksSnapshot, mode)
      .then((positions) => {
        if (!positions || Object.keys(positions).length === 0) return;
        useWorkspaceStore.getState().setPositions(positions);
        setRenderedPositions(positions);
        setDragPositions({});
        setLayoutResult(null);
        window.setTimeout(() => {
          void reactFlow.fitView({ padding: FIT_VIEW_PADDING, duration: 300, maxZoom: 1.25 });
        }, 60);
        return persistLayoutPositions(positions).then((saved) => {
          if (saved) {
            const label =
              mode === 'compact'
                ? 'compacta'
                : mode === 'horizontal'
                  ? 'horizontal'
                  : mode === 'hierarchical'
                    ? 'jerárquica amplia'
                    : 'vertical';
            toast.success(`Distribución ${label} aplicada`);
          }
        });
      })
      .catch(() => {
        toast.error('No se pudo ordenar el árbol');
      })
      .finally(() => {
        setLayoutBusy(false);
      });
  };

  useCanvasShortcuts({ fitView: fitAll });

  useEffect(() => {
    return () => {
      cancelKinshipLookup();
    };
  }, []);

  useEffect(() => {
    if (!layoutReady || nodes.length === 0 || !treeId) return;
    if (didInitialFitRef.current === treeId) return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      if (cancelled) return;
      didInitialFitRef.current = treeId;
      void reactFlow.fitView({ padding: FIT_VIEW_PADDING, duration: 250, maxZoom: 1.2 });
    }, 80);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [layoutReady, nodes.length, treeId, reactFlow]);

  useEffect(() => {
    if (!focusRequest) return;
    const currentRequest = useWorkspaceStore.getState().focusRequest;
    if (currentRequest?.nonce !== focusRequest.nonce) return;
    const target = useWorkspaceStore.getState().persons[focusRequest.personId];
    if (!target) return;
    const position =
      dragPositions[focusRequest.personId] ??
      renderedPositions[focusRequest.personId] ??
      target.position;
    if (!position) return;
    const internal = reactFlow.getInternalNode(focusRequest.personId);
    const width = internal?.measured.width ?? PERSON_NODE_WIDTH;
    const height = internal?.measured.height ?? PERSON_NODE_HEIGHT;
    useWorkspaceStore.setState({ focusRequest: null });
    void reactFlow.setCenter(
      position.x + width / 2,
      position.y + height / 2,
      { zoom: Math.max(reactFlow.getZoom(), 0.9), duration: 200 },
    );
    // Only react to new focus requests (nonce), not every position update.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusRequest?.nonce]);

  const handleNodesChange = (changes: NodeChangeset<PersonFlowNode>) => {
    const positionChanges = changes.getByType('position');
    if (positionChanges.length === 0) return;
    setDragPositions((previous) => {
      const next = { ...previous };
      for (const change of positionChanges) {
        if (change.position) {
          next[change.id] = change.position;
        }
      }
      return next;
    });
  };

  const handleNodeDragStart: OnNodeDrag<PersonFlowNode> = (_event, node) => {
    useWorkspaceStore.getState().selectPerson(node.id);
  };

  const handleNodeDragStop: OnNodeDrag<PersonFlowNode> = (_event, node) => {
    setDragPositions((previous) => {
      const next = { ...previous };
      delete next[node.id];
      return next;
    });
    void persistPersonPosition(node.id, node.position);
  };

  const handleNodeClick: NodeMouseHandler<PersonFlowNode> = (event, node) => {
    if (event.shiftKey) {
      event.stopPropagation();
      event.preventDefault();
      void handleKinshipShiftClick(node.id);
      return;
    }
    cancelKinshipLookup();
    const store = useWorkspaceStore.getState();
    store.clearKinshipHighlight();
    store.setKinshipStart(null);
    store.selectPerson(node.id);
  };

  const handleNodeDoubleClick: NodeMouseHandler<PersonFlowNode> = (event, node) => {
    const target = event.target as HTMLElement | null;
    if (target?.closest('[data-testid="node-toolbar"]')) return;
    const store = useWorkspaceStore.getState();
    store.startEditing(node.id);
    store.openInspector(node.id);
  };

  const handleEdgeClick: EdgeMouseHandler<RelationFlowEdge> = (_event, edge) => {
    useWorkspaceStore.getState().selectLink(edge.id);
  };

  const handlePaneClick = () => {
    cancelKinshipLookup();
    const store = useWorkspaceStore.getState();
    store.clearKinshipHighlight();
    store.setKinshipStart(null);
    store.selectPerson(null);
    store.selectLink(null);
  };

  const handleConnectStart: OnConnectStart = (_event, params) => {
    if (!params.nodeId || !params.handleId) return;
    dragSourceRef.current = { nodeId: params.nodeId, handleId: params.handleId };
    setDragFeedback(null);
  };

  const handleConnectEnd: OnConnectEnd = (event, connectionState) => {
    const source = dragSourceRef.current;
    dragSourceRef.current = null;
    setDragFeedback(null);
    if (!source) return;

    const clientPoint = getClientPoint(event);
    const target = resolveTargetFromConnection(connectionState, clientPoint);

    if (!target) {
      if (!clientPoint) return;
      const flowPoint = reactFlow.screenToFlowPosition(clientPoint);
      const sourcePosition =
        renderedPositions[source.nodeId] ??
        useWorkspaceStore.getState().persons[source.nodeId]?.position;
      if (!sourcePosition) return;
      const relationKind = relationKindFromDropPosition(
        sourcePosition,
        flowPoint,
        source.handleId,
      );
      const dropPosition = {
        x: Math.round(flowPoint.x - PERSON_NODE_WIDTH / 2),
        y: Math.round(flowPoint.y - PERSON_NODE_HEIGHT / 2),
      };
      void addRelative(source.nodeId, relationKind, dropPosition);
      return;
    }

    void connectPeople({
      sourceId: source.nodeId,
      sourceHandle: source.handleId,
      targetId: target.targetId,
      targetHandle: target.targetHandle,
      dropSide: target.dropSide,
    });
  };

  const isValidConnection = (connectionToCheck: Connection | RelationFlowEdge): boolean => {
    const sourceHandle =
      'sourceHandle' in connectionToCheck ? connectionToCheck.sourceHandle : null;
    const targetHandle =
      'targetHandle' in connectionToCheck ? connectionToCheck.targetHandle : null;
    if (!connectionToCheck.source || !connectionToCheck.target) return false;
    return validateDrop(useWorkspaceStore.getState().links, {
      sourceId: connectionToCheck.source,
      sourceHandle,
      targetId: connectionToCheck.target,
      targetHandle,
    }).valid;
  };

  return (
    <CanvasActionsContext.Provider value={canvasActions}>
      <DragFeedbackContext.Provider value={dragFeedback}>
        <div ref={containerRef} className="relative h-full w-full">
          <DragTracker
            dragSourceRef={dragSourceRef}
            containerRef={containerRef}
            links={links}
            setFeedback={setDragFeedback}
          />
          <ReactFlow<PersonFlowNode, RelationFlowEdge>
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            edgeTypes={edgeTypes}
            onNodesChange={handleNodesChange}
            onNodeDragStart={handleNodeDragStart}
            onNodeDragStop={handleNodeDragStop}
            onNodeClick={handleNodeClick}
            onNodeDoubleClick={handleNodeDoubleClick}
            onEdgeClick={handleEdgeClick}
            onPaneClick={handlePaneClick}
            onConnectStart={handleConnectStart}
            onConnectEnd={handleConnectEnd}
            isValidConnection={isValidConnection}
            connectionMode={ConnectionMode.Loose}
            connectionLineComponent={CustomConnectionLine as ConnectionLineComponent<PersonFlowNode>}
            connectionRadius={28}
            fitView={false}
            minZoom={0.1}
            maxZoom={2}
            deleteKeyCode={null}
            zoomOnDoubleClick={false}
            panOnDrag
            zoomOnScroll
          >
            <Background
              variant={BackgroundVariant.Dots}
              gap={24}
              size={1}
              color="#d6d3d1"
            />
            <Controls showInteractive={false} position="bottom-left" />
            <MiniMap
              position="bottom-right"
              pannable
              zoomable
              nodeColor="#d6d3d1"
              maskColor="rgba(250, 250, 249, 0.72)"
              className="!bg-white/60"
              style={{ opacity: 0.72 }}
            />
          </ReactFlow>
          {!layoutReady ? <CanvasLoading /> : null}
          <CanvasToolbar onFit={fitAll} onApplyLayout={applyAutomaticLayout} layoutBusy={layoutBusy} />
          {dragFeedback && !dragFeedback.valid ? (
            <span className="sr-only" role="status" aria-live="polite">
              {dragFeedback.reason}
            </span>
          ) : null}
        </div>
      </DragFeedbackContext.Provider>
    </CanvasActionsContext.Provider>
  );
}

function isParentLinkLabel(isParentChild: boolean): string {
  return isParentChild ? 'Filiación' : 'Pareja';
}

export function CanvasPage() {
  return (
    <div
      data-testid="canvas-page"
      className="canvas-grid relative h-dvh w-full overflow-hidden"
    >
      <ReactFlowProvider>
        <CanvasBootstrap />
      </ReactFlowProvider>
      <KinshipPill />
    </div>
  );
}
