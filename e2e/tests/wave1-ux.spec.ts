import { expect, test, type Locator, type Page } from '@playwright/test';

function personNode(page: Page, name: string): Locator {
  return page.locator(`[data-person-name="${name}"]`);
}

async function waitForCanvas(page: Page): Promise<void> {
  await expect(page.getByTestId('canvas-page')).toBeVisible();
  await expect(page.getByTestId('root-card')).toBeVisible({ timeout: 15_000 });
  await waitForNodesInViewport(page);
}

async function waitForNodesInViewport(page: Page): Promise<void> {
  await page.waitForFunction(
    () => {
      const nodes = [...document.querySelectorAll('.react-flow__node')];
      if (nodes.length === 0) return false;
      return nodes.every((node) => {
        const rect = node.getBoundingClientRect();
        return (
          rect.width > 0 &&
          rect.left >= 4 &&
          rect.top >= 4 &&
          rect.right <= window.innerWidth - 4 &&
          rect.bottom <= window.innerHeight - 4
        );
      });
    },
    null,
    { timeout: 12_000 },
  );
  await page.waitForTimeout(350);
}

async function fitView(page: Page): Promise<void> {
  const fitButton = page.getByTestId('fit-button');
  if ((await fitButton.count()) > 0) {
    await fitButton.click({ force: true });
  } else {
    await page.locator('body').click({ position: { x: 5, y: 5 } });
    await page.keyboard.press('f');
  }
  await waitForNodesInViewport(page);
}

async function selectPerson(page: Page, name: string): Promise<void> {
  const node = personNode(page, name);
  await expect(node).toBeVisible();
  const toolbar = page.getByTestId('node-toolbar');
  for (let attempt = 0; attempt < 4; attempt += 1) {
    const box = await node.boundingBox();
    if (!box) throw new Error(`No bounding box for ${name}`);
    // Click the blank right padding of the card: avoids controls, handles and the name button.
    await page.mouse.click(box.x + box.width - 8, box.y + 14);
    try {
      await expect(toolbar).toBeVisible({ timeout: 1200 });
      return;
    } catch {
      await page.waitForTimeout(250);
    }
  }
  await expect(toolbar).toBeVisible();
}

async function startNewRelativeByShortcut(page: Page, key: string, name: string): Promise<void> {
  await page.keyboard.press(key);
  const input = page.getByTestId('person-name-input');
  await expect(input).toBeVisible({ timeout: 10_000 });
  await expect(input).toBeFocused();
  await input.fill(name);
  await input.press('Enter');
  await expect(personNode(page, name)).toBeVisible({ timeout: 10_000 });
  await page.waitForTimeout(400);
}

async function findFreePanePointBelow(
  page: Page,
  sourceY: number,
): Promise<{ x: number; y: number }> {
  const point = await page.evaluate((fromY) => {
    const pane = document.querySelector('.react-flow__pane');
    const rect = pane?.getBoundingClientRect();
    if (!rect) return null;
    const isFree = (cx: number, cy: number): boolean => {
      for (const ox of [-150, 0, 150]) {
        for (const oy of [-80, 0, 80]) {
          const el = document.elementFromPoint(cx + ox, cy + oy);
          if (!el || !el.classList.contains('react-flow__pane')) return false;
        }
      }
      return true;
    };
    for (let y = Math.max(rect.top + 120, Math.min(rect.bottom - 120, fromY + 170)); y < rect.bottom - 100; y += 20) {
      for (let x = rect.left + 180; x < rect.right - 200; x += 40) {
        if (isFree(x, y)) return { x, y };
      }
    }
    return null;
  }, sourceY);
  if (!point) throw new Error('No free pane point found');
  return point;
}

async function dragHandleToPoint(
  page: Page,
  sourceHandle: Locator,
  targetPoint: { x: number; y: number },
): Promise<void> {
  const box = await sourceHandle.boundingBox();
  if (!box) throw new Error('Handle has no bounding box');
  const start = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  await sourceHandle.hover();
  await page.waitForTimeout(40);
  await page.mouse.move(start.x, start.y);
  await page.mouse.down();
  await page.waitForTimeout(60);
  await page.mouse.move(targetPoint.x, targetPoint.y, { steps: 18 });
  await page.waitForTimeout(60);
  await page.mouse.up();
}

async function dragHandleToNode(
  page: Page,
  sourceHandle: Locator,
  target: Locator,
): Promise<void> {
  const src = await sourceHandle.boundingBox();
  const dst = await target.boundingBox();
  if (!src || !dst) throw new Error('Missing bounding box for drag');
  const start = { x: src.x + src.width / 2, y: src.y + src.height / 2 };
  const end = { x: dst.x + dst.width / 2, y: dst.y + dst.height / 2 };
  await sourceHandle.hover();
  await page.waitForTimeout(40);
  await page.mouse.move(start.x, start.y);
  await page.mouse.down();
  await page.waitForTimeout(60);
  await page.mouse.move(end.x, end.y, { steps: 18 });
  await page.waitForTimeout(60);
  await page.mouse.up();
}

test.describe.serial('Wave 1 UX-first canvas', () => {
  test('onboarding zero-config, 3 generations, second marriage and drag-to-empty without modals', async ({
    page,
  }) => {
    await page.goto('/');
    await waitForCanvas(page);

    // Root card is focused immediately with the inline placeholder; no setup wizard/modal.
    const rootInput = page.getByPlaceholder('Empezá acá — escribí un nombre');
    await expect(rootInput).toBeVisible();
    await expect(rootInput).toBeFocused();
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(page.getByRole('button', { name: /guardar/i })).toHaveCount(0);

    await rootInput.fill('Ana');
    await rootInput.press('Enter');
    await expect(personNode(page, 'Ana')).toBeVisible();

    // Partner #1 with Tab.
    await selectPerson(page, 'Ana');
    await startNewRelativeByShortcut(page, 'Tab', 'Luis');

    // Second marriage for Ana (new union, multiple unions allowed).
    await selectPerson(page, 'Ana');
    await startNewRelativeByShortcut(page, 'Tab', 'Marta');

    // Generation 2: child with Enter.
    await selectPerson(page, 'Ana');
    await startNewRelativeByShortcut(page, 'Enter', 'Beto');

    // Generation 3: child of Beto.
    await selectPerson(page, 'Beto');
    await startNewRelativeByShortcut(page, 'Enter', 'Carla');

    // Drag from the bottom handle of Ana to empty canvas creates a child inline.
    await fitView(page);
    await selectPerson(page, 'Ana');
    const bottomHandle = page.locator(
      '[data-person-name="Ana"] [data-testid^="handle-bottom-"]',
    );
    const handleBox = await bottomHandle.boundingBox();
    if (!handleBox) throw new Error('Missing layout box for handle');
    const dropPoint = await findFreePanePointBelow(page, handleBox.y + handleBox.height);
    await dragHandleToPoint(page, bottomHandle, dropPoint);
    const newInput = page.getByTestId('person-name-input');
    await expect(newInput).toBeVisible({ timeout: 10_000 });
    await newInput.fill('Rosa');
    await newInput.press('Enter');
    await expect(personNode(page, 'Rosa')).toBeVisible();

    // Still zero blocked modals/complex forms and zero "Guardar" buttons.
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(page.getByRole('button', { name: /guardar/i })).toHaveCount(0);
    const nodes = page.locator('[data-testid^="person-node-"]');
    expect(await nodes.count()).toBeGreaterThanOrEqual(6);
  });

  test('drag between existing people links them and one click on the edge unlinks', async ({
    page,
  }) => {
    await page.goto('/');
    await waitForCanvas(page);
    await fitView(page);

    const edges = page.locator('.react-flow__edge');
    const beforeCount = await edges.count();

    const sourceHandle = page.locator('[data-person-name="Rosa"] [data-testid^="handle-bottom-"]');
    await dragHandleToNode(page, sourceHandle, personNode(page, 'Luis'));

    await expect(edges).toHaveCount(beforeCount + 1, { timeout: 10_000 });
    // Let the async layout/nodes settle so the edge does not remount mid-click.
    await page.waitForTimeout(700);

    // Click the newly created edge at its real SVG path midpoint and unlink in one click.
    const lastEdgePath = edges.last().locator('.react-flow__edge-path');
    const visiblePoint = await lastEdgePath.evaluate((element) => {
      const path = element as SVGPathElement;
      const length = path.getTotalLength();
      const matrix = path.getScreenCTM();
      if (!matrix) return null;
      for (let step = 1; step < 40; step += 1) {
        const sample = (length * step) / 40;
        const point = path.getPointAtLength(sample);
        const x = point.x * matrix.a + point.y * matrix.c + matrix.e;
        const y = point.x * matrix.b + point.y * matrix.d + matrix.f;
        const hit = document.elementFromPoint(x, y);
        if (
          hit &&
          (hit === path ||
            hit.classList.contains('react-flow__edge-path') ||
            hit.classList.contains('react-flow__edge-interaction'))
        ) {
          return { x, y };
        }
      }
      return null;
    });
    if (!visiblePoint) throw new Error('No visible point on edge path');
    await page.mouse.click(visiblePoint.x, visiblePoint.y);
    const unlink = page.getByTestId('unlink-button');
    await expect(unlink).toBeVisible({ timeout: 5_000 });
    await page.waitForTimeout(300);
    await unlink.click();

    await expect(edges).toHaveCount(beforeCount, { timeout: 10_000 });
    await expect(personNode(page, 'Rosa')).toBeVisible();
    await expect(personNode(page, 'Luis')).toBeVisible();
    await expect(page.locator('[data-sonner-toast] button', { hasText: 'Deshacer' })).toBeVisible();
  });

  test('Delete removes optimistically, shows Undo toast, Ctrl+Z restores and survives reload', async ({
    page,
  }) => {
    await page.goto('/');
    await waitForCanvas(page);
    await fitView(page);

    await selectPerson(page, 'Luis');
    await page.keyboard.press('Delete');

    await expect(personNode(page, 'Luis')).toHaveCount(0);
    await expect(page.getByText('Persona eliminada')).toBeVisible();
    await expect(page.locator('[data-sonner-toast] button', { hasText: 'Deshacer' })).toBeVisible();

    await page.keyboard.press('Control+z');
    await expect(personNode(page, 'Luis')).toBeVisible({ timeout: 10_000 });

    await page.reload();
    await waitForCanvas(page);
    await expect(personNode(page, 'Luis')).toBeVisible({ timeout: 10_000 });
  });

  test('inspector autosaves with debounce without Save button and Ctrl+K focuses a person', async ({
    page,
  }) => {
    await page.goto('/');
    await waitForCanvas(page);
    await fitView(page);

    await selectPerson(page, 'Beto');
    await page.getByTestId('details-button').click();

    const drawer = page.getByTestId('inspector-drawer');
    await expect(drawer).toBeVisible();
    await expect(page.getByRole('button', { name: /guardar/i })).toHaveCount(0);

    const birthInput = page.getByTestId('inspector-birth-date');
    await birthInput.fill('1985-03-14');
    await expect(page.getByTestId('autosave-status')).toContainText('Guardado', {
      timeout: 6_000,
    });

    await page.getByTestId('close-inspector').click();
    await expect(drawer).toHaveCount(0);

    await page.reload();
    await waitForCanvas(page);
    await selectPerson(page, 'Beto');
    await page.getByTestId('details-button').click();
    await expect(page.getByTestId('inspector-birth-date')).toHaveValue('1985-03-14');
    await page.getByTestId('close-inspector').click();

    await page.keyboard.press('Control+k');
    await expect(page.getByTestId('command-palette')).toBeVisible();
    await page.getByTestId('command-palette-input').fill('Carla');
    const option = page.getByTestId(/^command-person-/).first();
    await expect(option).toBeVisible();
    await option.click();

    await expect(page.getByTestId('command-palette')).toHaveCount(0);
    await expect(page.locator('[data-person-name="Carla"]')).toBeVisible();
    await expect(page.getByTestId('node-toolbar')).toHaveAttribute(
      'aria-label',
      'Acciones para Carla',
    );
  });

  test('dragging an invalid ancestry link shows red feedback and does not create a link', async ({
    page,
  }) => {
    await page.goto('/');
    await waitForCanvas(page);
    await fitView(page);

    const edges = page.locator('.react-flow__edge');
    const beforeCount = await edges.count();

    const sourceHandle = page.locator('[data-person-name="Carla"] [data-testid^="handle-bottom-"]');
    const target = personNode(page, 'Ana');
    const src = await sourceHandle.boundingBox();
    const dst = await target.boundingBox();
    if (!src || !dst) throw new Error('Missing boxes');
    const start = { x: src.x + src.width / 2, y: src.y + src.height / 2 };
    const end = { x: dst.x + dst.width / 2, y: dst.y + dst.height / 2 };

    await sourceHandle.hover();
    await page.waitForTimeout(50);
    await page.mouse.move(start.x, start.y);
    await page.mouse.down();
    await page.waitForTimeout(120);
    await page.mouse.move(end.x, end.y, { steps: 20 });
    await page.waitForTimeout(150);
    await expect(target).toHaveAttribute('data-link-feedback', 'invalid', { timeout: 5_000 });
    await expect(page.getByRole('tooltip')).toContainText('Ciclo ancestral');
    await page.mouse.up();

    await expect(edges).toHaveCount(beforeCount);
  });
});
