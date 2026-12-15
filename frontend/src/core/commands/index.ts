/**
 * Placeholder for the reversible command stack (Undo/Redo) used from wave 1 on.
 * Commands mirror backend operations carrying an optional `undo_token`.
 */
export interface Command<TPayload = unknown> {
  readonly id: string;
  readonly type: string;
  readonly payload: TPayload;
  readonly undoToken?: string;
}

export interface CommandStack {
  push(command: Command): void;
  undo(): Promise<void>;
  redo(): Promise<void>;
}
