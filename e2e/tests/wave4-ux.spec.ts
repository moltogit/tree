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

async function clickNodeInterior(page: Page, locator: Locator): Promise<void> {
  const box = await locator.boundingBox();
  if (!box) throw new Error('Missing bounding box');
  await page.mouse.click(box.x + box.width * 0.25, box.y + box.height - 16);
}

test.describe.serial('Wave 4 analytics and extensions', () => {
  test('Shift+Clic highlights the exact kinship path and shows the relationship pill', async ({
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

    async function ensurePerson(name: string): Promise<string> {
      const subRes = await request.get(`${API_URL}/trees/${treeId}/subgraph`);
      const sub = (await subRes.json()) as {
        persons: { id: string; display_name: string }[];
      };
      const existing = sub.persons.find((item) => item.display_name === name);
      if (existing) return existing.id;
      const created = await request.post(`${API_URL}/trees/${treeId}/persons/quick`, {
        data: { display_name: name },
      });
      expect(created.ok()).toBeTruthy();
      return ((await created.json()) as { person: { id: string } }).person.id;
    }

    async function ensureParentChild(parentId: string, childId: string): Promise<void> {
      const subRes = await request.get(`${API_URL}/trees/${treeId}/subgraph`);
      const sub = (await subRes.json()) as {
        links: { kind: string; source_person_id: string; target_person_id: string }[];
      };
      const exists = sub.links.some(
        (link) =>
          link.kind === 'parent_child' &&
          link.source_person_id === parentId &&
          link.target_person_id === childId,
      );
      if (exists) return;
      const response = await request.post(`${API_URL}/trees/${treeId}/links`, {
        data: { kind: 'parent_child', person_id: parentId, other_person_id: childId },
      });
      expect(response.ok()).toBeTruthy();
    }

    const grandmaId = await ensurePerson('Kin Abuela');
    const fatherId = await ensurePerson('Kin Padre');
    const childId = await ensurePerson('Kin Hija');
    await request.patch(`${API_URL}/persons/${grandmaId}`, { data: { gender: 'female' } });
    await request.patch(`${API_URL}/persons/${fatherId}`, { data: { gender: 'male' } });
    await request.patch(`${API_URL}/persons/${childId}`, { data: { gender: 'female' } });
    await ensureParentChild(grandmaId, fatherId);
    await ensureParentChild(fatherId, childId);

    await page.goto('/');
    await waitForCanvas(page);
    await fitView(page);

    const grandma = personNode(page, 'Kin Abuela');
    const child = personNode(page, 'Kin Hija');
    await expect(grandma).toBeVisible();
    await expect(child).toBeVisible();

    const grandmaBox = await grandma.boundingBox();
    const childBox = await child.boundingBox();
    if (!grandmaBox || !childBox) throw new Error('Missing node boxes');

    await page.keyboard.down('Shift');
    await page.mouse.click(
      grandmaBox.x + grandmaBox.width * 0.25,
      grandmaBox.y + grandmaBox.height - 16,
    );
    await page.keyboard.up('Shift');
    await expect(grandma).toHaveAttribute('data-kinship-start', 'true');

    await page.keyboard.down('Shift');
    await page.mouse.click(
      childBox.x + childBox.width * 0.25,
      childBox.y + childBox.height - 16,
    );
    await page.keyboard.up('Shift');

    const pill = page.getByTestId('kinship-pill');
    await expect(pill).toBeVisible({ timeout: 10_000 });
    await expect(page.getByTestId('kinship-relationship')).toContainText(/nieta/i);
    const description = page.getByTestId('kinship-description');
    await expect(description).toContainText('Kin Abuela');
    await expect(description).toContainText('Kin Padre');
    await expect(description).toContainText('Kin Hija');

    await expect(
      page.locator('[data-person-name="Kin Abuela"][data-kinship-highlight="true"]'),
    ).toBeVisible();
    await expect(
      page.locator('[data-person-name="Kin Padre"][data-kinship-highlight="true"]'),
    ).toBeVisible();
    await expect(
      page.locator('[data-person-name="Kin Hija"][data-kinship-highlight="true"]'),
    ).toBeVisible();

    await page.getByTestId('close-kinship-pill').click();
    await expect(pill).toHaveCount(0);
    await expect(
      page.locator('[data-kinship-highlight="true"]'),
    ).toHaveCount(0);
  });

  test('Timeline and Origins views are one click away and show aggregated data', async ({
    page,
    request,
  }) => {
    const treesResponse = await request.get(`${API_URL}/trees`);
    const treesBody = (await treesResponse.json()) as { trees: { id: string }[] };
    const treeId = treesBody.trees[0]?.id;
    if (!treeId) throw new Error('Tree must exist');

    async function ensurePerson(name: string): Promise<string> {
      const subRes = await request.get(`${API_URL}/trees/${treeId}/subgraph`);
      const sub = (await subRes.json()) as {
        persons: { id: string; display_name: string }[];
      };
      const existing = sub.persons.find((item) => item.display_name === name);
      if (existing) return existing.id;
      const created = await request.post(`${API_URL}/trees/${treeId}/persons/quick`, {
        data: { display_name: name },
      });
      expect(created.ok()).toBeTruthy();
      return ((await created.json()) as { person: { id: string } }).person.id;
    }

    const bornId = await ensurePerson('Linea Nacida');
    const deadId = await ensurePerson('Linea Fallecida');
    const bornPatch = await request.patch(`${API_URL}/persons/${bornId}`, {
      data: { birth_date: { raw: '1920' }, birth_place: 'Villa Timeline Única' },
    });
    expect(bornPatch.ok()).toBeTruthy();
    const deadPatch = await request.patch(`${API_URL}/persons/${deadId}`, {
      data: {
        birth_date: { raw: '1900' },
        death_date: { raw: '1970' },
        birth_place: 'villa timeline unica',
      },
    });
    expect(deadPatch.ok()).toBeTruthy();

    await page.goto('/');
    await waitForCanvas(page);

    const switcher = page.getByTestId('view-switcher');
    await expect(switcher).toBeVisible();
    await page.getByTestId('view-timeline').click();
    await expect(page.getByTestId('view-timeline')).toHaveAttribute('aria-pressed', 'true');
    const timeline = page.getByTestId('timeline-view');
    await expect(timeline).toBeVisible();
    await expect(timeline.getByTestId('timeline-event').first()).toBeVisible({
      timeout: 10_000,
    });
    await expect(timeline).toContainText('Nacimiento de Linea Nacida');
    await expect(timeline).toContainText('Fallecimiento de Linea Fallecida');

    await page.getByTestId('view-origins').click();
    await expect(page.getByTestId('view-origins')).toHaveAttribute('aria-pressed', 'true');
    const origins = page.getByTestId('origins-view');
    await expect(origins).toBeVisible();
    await expect(origins.getByTestId('origins-total')).toBeVisible({ timeout: 10_000 });
    const originItem = origins
      .locator('[data-testid="origin-item"]')
      .filter({ hasText: /villa timeline [uú]nica/i })
      .first();
    await expect(originItem).toBeVisible({ timeout: 10_000 });
    const count = Number(await originItem.getAttribute('data-count'));
    expect(count).toBeGreaterThanOrEqual(2);

    await page.getByTestId('view-canvas').click();
    await expect(page.getByTestId('view-canvas')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByTestId('canvas-page')).toBeVisible();
  });
});
