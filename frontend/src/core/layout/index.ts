/**
 * Placeholder for the ELK-backed graph layout adapter used from wave 1 on.
 */
export interface LayoutNode {
  readonly id: string;
  readonly x: number;
  readonly y: number;
}

export interface LayoutEngine {
  layout(nodes: readonly LayoutNode[]): Promise<readonly LayoutNode[]>;
}
