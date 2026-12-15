import { describe, expect, it, vi } from 'vitest';
import { CommandManager, type Command } from './index';

function fakeCommand(
  id: string,
  type: string,
  log: string[],
  options: { failUndo?: boolean; failRedo?: boolean } = {},
): Command {
  return {
    id,
    type,
    label: type,
    undo: vi.fn(async () => {
      log.push(`undo:${id}`);
      if (options.failUndo) throw new Error('undo failed');
    }),
    redo: vi.fn(async () => {
      log.push(`redo:${id}`);
      if (options.failRedo) throw new Error('redo failed');
    }),
  };
}

describe('CommandManager (undo/redo history)', () => {
  it('pushes commands and undoes/redoes in LIFO order', async () => {
    const manager = new CommandManager();
    const log: string[] = [];
    manager.push(fakeCommand('a', 'create', log));
    manager.push(fakeCommand('b', 'link', log));

    expect(manager.getSnapshot()).toMatchObject({
      canUndo: true,
      canRedo: false,
      undoCount: 2,
    });

    await manager.undo();
    expect(log).toEqual(['undo:b']);
    expect(manager.getSnapshot()).toMatchObject({
      undoCount: 1,
      redoCount: 1,
      canRedo: true,
    });

    await manager.undo();
    expect(log).toEqual(['undo:b', 'undo:a']);
    expect(manager.getSnapshot().canUndo).toBe(false);

    await manager.redo();
    expect(log).toEqual(['undo:b', 'undo:a', 'redo:a']);

    await manager.redo();
    expect(log).toEqual(['undo:b', 'undo:a', 'redo:a', 'redo:b']);
    expect(manager.getSnapshot()).toMatchObject({
      undoCount: 2,
      redoCount: 0,
      canRedo: false,
    });
  });

  it('clears the redo stack when a new command is pushed', async () => {
    const manager = new CommandManager();
    const log: string[] = [];
    manager.push(fakeCommand('a', 'create', log));
    await manager.undo();
    expect(manager.getSnapshot().canRedo).toBe(true);

    manager.push(fakeCommand('b', 'unlink', log));
    expect(manager.getSnapshot()).toMatchObject({
      undoCount: 1,
      redoCount: 0,
      canRedo: false,
    });
  });

  it('enforces the configured history limit', async () => {
    const manager = new CommandManager({ limit: 2 });
    const log: string[] = [];
    manager.push(fakeCommand('a', 'one', log));
    manager.push(fakeCommand('b', 'two', log));
    manager.push(fakeCommand('c', 'three', log));

    expect(manager.getSnapshot().undoCount).toBe(2);
    await manager.undo();
    await manager.undo();
    expect(log).toEqual(['undo:c', 'undo:b']);
    expect(manager.getSnapshot().canUndo).toBe(false);
  });

  it('keeps a command on the undo stack when its undo fails', async () => {
    const manager = new CommandManager();
    const log: string[] = [];
    manager.push(fakeCommand('a', 'create', log, { failUndo: true }));

    await expect(manager.undo()).rejects.toThrow('undo failed');
    expect(manager.getSnapshot()).toMatchObject({
      undoCount: 1,
      redoCount: 0,
      canUndo: true,
    });
  });

  it('notifies subscribers and exposes stable snapshots', async () => {
    const manager = new CommandManager();
    const listener = vi.fn();
    const unsubscribe = manager.subscribe(listener);
    const initial = manager.getSnapshot();
    expect(initial).toMatchObject({ canUndo: false, canRedo: false });

    manager.push(fakeCommand('a', 'rename', []));
    expect(listener).toHaveBeenCalledTimes(1);
    expect(manager.getSnapshot()).not.toBe(initial);
    unsubscribe();
    manager.clear();
    expect(listener).toHaveBeenCalledTimes(1);
  });
});
