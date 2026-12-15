/**
 * Reversible command pattern (Undo/Redo) shared across the workspace.
 * Commands encapsulate optimistic store updates, backend calls and snapshots.
 */
export interface Command {
  readonly id: string;
  readonly type: string;
  readonly label: string;
  undo(): Promise<void>;
  redo(): Promise<void>;
}

export interface CommandStack {
  push(command: Command): void;
  undo(): Promise<void>;
  redo(): Promise<void>;
}

export interface HistorySnapshot {
  canUndo: boolean;
  canRedo: boolean;
  undoCount: number;
  redoCount: number;
}

export interface CommandManagerOptions {
  limit?: number;
}

let commandSeq = 0;

export function createCommandId(type: string): string {
  commandSeq += 1;
  return `${type}-${Date.now().toString(36)}-${commandSeq}`;
}

/**
 * Bounded undo/redo stack. Serializes async undo/redo work so two keyboard
 * presses cannot race each other against the backend.
 */
export class CommandManager implements CommandStack {
  private undoStack: Command[] = [];
  private redoStack: Command[] = [];
  private readonly limit: number;
  private readonly listeners = new Set<() => void>();
  private busy = false;
  private snapshot: HistorySnapshot = {
    canUndo: false,
    canRedo: false,
    undoCount: 0,
    redoCount: 0,
  };

  constructor(options: CommandManagerOptions = {}) {
    const limit = options.limit ?? 100;
    this.limit = limit > 0 ? limit : 100;
  }

  getSnapshot = (): HistorySnapshot => this.snapshot;

  peekUndo(): Command | null {
    return this.undoStack[this.undoStack.length - 1] ?? null;
  }

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  private notify(): void {
    this.snapshot = {
      canUndo: this.undoStack.length > 0,
      canRedo: this.redoStack.length > 0,
      undoCount: this.undoStack.length,
      redoCount: this.redoStack.length,
    };
    for (const listener of this.listeners) {
      listener();
    }
  }

  push(command: Command): void {
    this.undoStack.push(command);
    if (this.undoStack.length > this.limit) {
      this.undoStack.shift();
    }
    this.redoStack = [];
    this.notify();
  }

  clear(): void {
    this.undoStack = [];
    this.redoStack = [];
    this.notify();
  }

  async undo(): Promise<void> {
    if (this.busy) return;
    const command = this.undoStack.pop();
    if (!command) return;
    this.busy = true;
    this.notify();
    try {
      await command.undo();
      this.redoStack.push(command);
      this.notify();
    } catch (error) {
      this.undoStack.push(command);
      this.notify();
      throw error;
    } finally {
      this.busy = false;
    }
  }

  async redo(): Promise<void> {
    if (this.busy) return;
    const command = this.redoStack.pop();
    if (!command) return;
    this.busy = true;
    this.notify();
    try {
      await command.redo();
      this.undoStack.push(command);
      if (this.undoStack.length > this.limit) {
        this.undoStack.shift();
      }
      this.notify();
    } catch (error) {
      this.redoStack.push(command);
      this.notify();
      throw error;
    } finally {
      this.busy = false;
    }
  }
}
