import { memo } from 'react';
import { Scissors } from 'lucide-react';
import {
  BaseEdge,
  EdgeLabelRenderer,
  getSmoothStepPath,
  type Edge,
  type EdgeProps,
} from '@xyflow/react';
import { useWorkspaceStore, type Link } from '@/core/state/workspaceStore';
import { unlinkLinkAction } from './actions';

export type RelationEdgeData = {
  link: Link;
};

export type RelationFlowEdge = Edge<RelationEdgeData, 'relation'>;

function RelationEdgeComponent({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  selected,
  data,
}: EdgeProps<RelationFlowEdge>) {
  const [edgePath, labelX, labelY] = getSmoothStepPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
    borderRadius: 18,
  });

  const kinshipHighlight = useWorkspaceStore((state) => state.kinshipHighlight);
  const isKinshipHighlighted = kinshipHighlight?.pathLinkIds.includes(id) ?? false;
  const isPartner = data?.link.kind === 'partner';
  const stroke = isKinshipHighlighted
    ? '#4f46e5'
    : selected
      ? '#1c1917'
      : isPartner
        ? '#a8a29e'
        : '#b8b2ab';
  const strokeWidth = isKinshipHighlighted ? 3 : selected ? 2.6 : isPartner ? 1.8 : 1.5;

  return (
    <>
      <BaseEdge
        id={id}
        path={edgePath}
        interactionWidth={26}
        style={{
          stroke,
          strokeWidth,
          ...(isPartner ? { strokeDasharray: '7 5' } : {}),
        }}
      />
      {selected ? (
        <EdgeLabelRenderer>
          <div
            className="nodrag nopan"
            style={{
              position: 'absolute',
              zIndex: 3000,
              transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
              pointerEvents: 'all',
            }}
          >
            <button
              type="button"
              data-testid="unlink-button"
              aria-label="Desvincular"
              title="Desvincular"
              onMouseDown={(event) => event.stopPropagation()}
              onClick={(event) => {
                event.stopPropagation();
                void unlinkLinkAction(id);
              }}
              className="inline-flex items-center gap-1 rounded-full border border-stone-300 bg-white px-2.5 py-1 text-[11px] font-medium text-stone-700 shadow-[0_4px_12px_rgba(28,25,23,0.12)] transition-colors hover:border-rose-300 hover:bg-rose-50 hover:text-rose-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-stone-400"
            >
              <Scissors className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Desvincular</span>
            </button>
          </div>
        </EdgeLabelRenderer>
      ) : null}
    </>
  );
}

export const RelationEdge = memo(RelationEdgeComponent);
