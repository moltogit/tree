import { expect, test, type Locator, type Page } from '@playwright/test';

const API_URL = process.env.E2E_API_URL ?? 'http://localhost:8000/api/v1';

function personNode(page: Page, name: string): Locator {
  return page.locator(`[data-person-name="${name}"]`);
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

async function waitForCanvas(page: Page): Promise<void> {
  await expect(page.getByTestId('canvas-page')).toBeVisible();
  await expect(page.getByTestId('root-card')).toBeVisible({ timeout: 15_000 });
  await waitForNodesInViewport(page);
}

async function fitView(page: Page): Promise<void> {
  await page.getByTestId('fit-button').click({ force: true });
  await waitForNodesInViewport(page);
}

async function selectPerson(page: Page, name: string): Promise<void> {
  const node = personNode(page, name);
  await expect(node).toBeVisible();
  const toolbar = page.getByTestId('node-toolbar');
  for (let attempt = 0; attempt < 4; attempt += 1) {
    const box = await node.boundingBox();
    if (!box) throw new Error(`No bounding box for ${name}`);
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

test.describe.serial('Wave 5 card quick fields, view persistence and auto-layout', () => {
  test('card gender icons start unmarked and inline birth/death dates persist with one click', async ({
    page,
    request,
  }) => {
    const treesResponse = await request.get(`${API_URL}/trees`);
    const treesBody = (await treesResponse.json()) as { trees: { id: string }[] };
    let treeId = treesBody.trees[0]?.id;
    if (!treeId) {
      const created = await request.post(`${API_URL}/trees`, { data: {} });
      treeId = ((await created.json()) as { tree: { id: string } }).tree.id;
    }

    const subgraphResponse = await request.get(`${API_URL}/trees/${treeId}/subgraph`);
    const subgraph = (await subgraphResponse.json()) as {
      persons: { id: string; display_name: string }[];
    };
    let personId = subgraph.persons.find((p) => p.display_name === 'Ficha Visual')?.id;
    if (!personId) {
      const created = await request.post(`${API_URL}/trees/${treeId}/persons/quick`, {
        data: { display_name: 'Ficha Visual' },
      });
      expect(created.ok()).toBeTruthy();
      personId = ((await created.json()) as { person: { id: string } }).person.id;
    }
    const reset = await request.patch(`${API_URL}/persons/${personId}`, {
      data: { gender: 'unknown', birth_date: null, death_date: null },
    });
    expect(reset.ok()).toBeTruthy();

    await page.goto('/');
    await waitForCanvas(page);
    await fitView(page);

    const male = page.getByTestId(`gender-male-${personId}`);
    const female = page.getByTestId(`gender-female-${personId}`);
    await expect(male).toHaveAttribute('aria-pressed', 'false');
    await expect(female).toHaveAttribute('aria-pressed', 'false');
    await expect(page.getByTestId(`birth-date-button-${personId}`)).toContainText('Nacimiento');
    await expect(page.getByTestId(`death-date-button-${personId}`)).toContainText(
      'Fallecimiento',
    );

    await female.click();
    await expect(female).toHaveAttribute('aria-pressed', 'true');
    await expect
      .poll(async () => {
        const person = (await (
          await request.get(`${API_URL}/persons/${personId}`)
        ).json()) as { gender: string };
        return person.gender;
      })
      .toBe('female');

    await male.click();
    await expect(male).toHaveAttribute('aria-pressed', 'true');
    await expect(female).toHaveAttribute('aria-pressed', 'false');
    await expect
      .poll(async () => {
        const person = (await (
          await request.get(`${API_URL}/persons/${personId}`)
        ).json()) as { gender: string };
        return person.gender;
      })
      .toBe('male');

    await page.getByTestId(`birth-date-button-${personId}`).click();
    const birthInput = page.getByTestId(`birth-date-input-${personId}`);
    await expect(birthInput).toBeVisible();
    await birthInput.fill('ABT 1905');
    await birthInput.press('Enter');
    await expect(page.getByTestId(`birth-date-button-${personId}`)).toContainText('ABT 1905');
    await expect
      .poll(async () => {
        const person = (await (
          await request.get(`${API_URL}/persons/${personId}`)
        ).json()) as { birth_date: { raw: string } | null };
        return person.birth_date?.raw;
      })
      .toBe('ABT 1905');

    await page.getByTestId(`death-date-button-${personId}`).click();
    const deathInput = page.getByTestId(`death-date-input-${personId}`);
    await expect(deathInput).toBeVisible();
    await deathInput.fill('1980-05-12');
    await deathInput.press('Enter');
    await expect(page.getByTestId(`death-date-button-${personId}`)).toContainText(
      '1980-05-12',
    );

    await page.reload();
    await waitForCanvas(page);
    await fitView(page);
    await expect(page.getByTestId(`gender-male-${personId}`)).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await expect(page.getByTestId(`birth-date-button-${personId}`)).toContainText('ABT 1905');
    await expect(page.getByTestId(`death-date-button-${personId}`)).toContainText(
      '1980-05-12',
    );
  });

  test('a person created on the canvas survives switching to Timeline/Origins and back', async ({
    page,
  }) => {
    await page.goto('/');
    await waitForCanvas(page);
    await fitView(page);
    await selectPerson(page, 'Ficha Visual');

    await page.keyboard.press('Enter');
    const input = page.getByTestId('person-name-input');
    await expect(input).toBeVisible({ timeout: 10_000 });
    await input.fill('Hijo Timeline');
    await input.press('Enter');
    await expect(personNode(page, 'Hijo Timeline')).toBeVisible({ timeout: 10_000 });
    await page.waitForTimeout(400);

    await page.getByTestId('view-timeline').click();
    await expect(page.getByTestId('timeline-view')).toBeVisible();
    await expect(page.getByTestId('canvas-page')).toHaveCount(0);

    await page.getByTestId('view-canvas').click();
    await expect(page.getByTestId('canvas-page')).toBeVisible();
    await waitForCanvas(page);
    await fitView(page);
    await expect(personNode(page, 'Hijo Timeline')).toBeVisible({ timeout: 10_000 });
    await expect(personNode(page, 'Ficha Visual')).toBeVisible();

    await page.getByTestId('view-origins').click();
    await expect(page.getByTestId('origins-view')).toBeVisible();
    await page.getByTestId('view-canvas').click();
    await expect(page.getByTestId('canvas-page')).toBeVisible();
    await waitForCanvas(page);
    await expect(personNode(page, 'Hijo Timeline')).toBeVisible({ timeout: 10_000 });
  });

  test('auto-layout menu offers vertical, horizontal and compact distributions and persists them', async ({
    page,
    request,
  }) => {
    const treesResponse = await request.get(`${API_URL}/trees`);
    const treesBody = (await treesResponse.json()) as { trees: { id: string }[] };
    const treeId = treesBody.trees[0]?.id;
    if (!treeId) throw new Error('Tree must exist');

    async function getPositions(): Promise<Record<string, { x: number; y: number } | null>> {
      const sub = (await (
        await request.get(`${API_URL}/trees/${treeId}/subgraph`)
      ).json()) as { persons: { id: string; position: { x: number; y: number } | null }[] };
      return Object.fromEntries(sub.persons.map((p) => [p.id, p.position]));
    }

    await page.goto('/');
    await waitForCanvas(page);
    await fitView(page);

    const initial = await getPositions();
    const layoutButton = page.getByTestId('layout-menu-button');
    await expect(layoutButton).toBeVisible();

    await layoutButton.click();
    const menu = page.getByTestId('layout-menu');
    await expect(menu).toBeVisible();
    await expect(page.getByTestId('layout-option-hierarchical')).toBeVisible();
    await expect(page.getByTestId('layout-option-vertical')).toBeVisible();
    await expect(page.getByTestId('layout-option-horizontal')).toBeVisible();
    await expect(page.getByTestId('layout-option-compact')).toBeVisible();

    await page.getByTestId('layout-option-hierarchical').click();
    await expect(page.getByText('Distribución jerárquica amplia aplicada')).toBeVisible({
      timeout: 15_000,
    });
    await expect
      .poll(async () => JSON.stringify(await getPositions()))
      .not.toBe(JSON.stringify(initial));
    await waitForNodesInViewport(page);
    const hierarchical = await getPositions();

    await layoutButton.click();
    await page.getByTestId('layout-option-horizontal').click();
    await expect(page.getByText('Distribución horizontal aplicada')).toBeVisible({
      timeout: 15_000,
    });
    await expect
      .poll(async () => JSON.stringify(await getPositions()))
      .not.toBe(JSON.stringify(hierarchical));
    await waitForNodesInViewport(page);
    const horizontal = await getPositions();

    await layoutButton.click();
    await page.getByTestId('layout-option-compact').click();
    await expect(page.getByText('Distribución compacta aplicada')).toBeVisible({
      timeout: 15_000,
    });
    await expect
      .poll(async () => JSON.stringify(await getPositions()))
      .not.toBe(JSON.stringify(horizontal));
    await waitForNodesInViewport(page);
    const compact = await getPositions();

    await layoutButton.click();
    await page.getByTestId('layout-option-vertical').click();
    await expect(page.getByText('Distribución vertical aplicada')).toBeVisible({
      timeout: 15_000,
    });
    await expect
      .poll(async () => JSON.stringify(await getPositions()))
      .not.toBe(JSON.stringify(compact));
    await waitForNodesInViewport(page);
    const vertical = await getPositions();

    for (const position of Object.values(vertical)) {
      expect(position).not.toBeNull();
    }
    await page.reload();
    await waitForCanvas(page);
    await expect
      .poll(async () => JSON.stringify(await getPositions()))
      .toBe(JSON.stringify(vertical));
  });

  test('header export button downloads the tree as a GEDCOM file', async ({ page }) => {
    await page.goto('/');
    await waitForCanvas(page);

    const exportButton = page.getByTestId('export-gedcom-button');
    await expect(exportButton).toBeVisible();
    await expect(exportButton).toContainText('Exportar');

    const downloadPromise = page.waitForEvent('download');
    await exportButton.click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toMatch(/\.ged$/i);
  });
});
