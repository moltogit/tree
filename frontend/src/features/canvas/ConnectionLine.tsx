import {
  getSmoothStepPath,
  type ConnectionLineComponentProps,
} from '@xyflow/react';
import { useDragFeedback } from './canvasContext';

export function CustomConnectionLine({
  fromX,
  fromY,
  toX,
  toY,
  fromPosition,
  toPosition,
}: ConnectionLineComponentProps) {
  const feedback = useDragFeedback();
  const stroke = !feedback
    ? '#a8a29e'
    : feedback.valid
      ? '#10b981'
      : '#e11d48';
  const [path] = getSmoothStepPath({
    sourceX: fromX,
    sourceY: fromY,
    sourcePosition: fromPosition,
    targetX: toX,
    targetY: toY,
    targetPosition: toPosition,
    borderRadius: 18,
  });
  return (
    <g pointerEvents="none">
      <path
        d={path}
        fill="none"
        stroke={stroke}
        strokeWidth={2}
        strokeDasharray={feedback && !feedback.valid ? '6 4' : undefined}
        className="react-flow__connection-path"
      />
    </g>
  );
}
