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
  const box = await node.boundingBox();
  if (!box) throw new Error(`No bounding box for ${name}`);
  await page.mouse.click(box.x + box.width * 0.25, box.y + box.height - 16);
  await expect(page.getByTestId('node-toolbar')).toBeVisible();
}

test.describe.serial('Wave 3 Graph-RAG and semantic dedup', () => {
  test('inline note edit is indexed by outbox/worker and AI chat streams cited answer focusing canvas', async ({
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

    async function ensureStandalonePerson(name: string): Promise<string> {
      const subRes = await request.get(`${API_URL}/trees/${treeId}/subgraph`);
      const sub = (await subRes.json()) as { persons: { id: string; display_name: string }[] };
      const existing = sub.persons.find((item) => item.display_name === name);
      if (existing) return existing.id;
      const created = await request.post(`${API_URL}/trees/${treeId}/persons/quick`, {
        data: { display_name: name },
      });
      expect(created.ok()).toBeTruthy();
      return ((await created.json()) as { person: { id: string } }).person.id;
    }

    const ragPersonId = await ensureStandalonePerson('Rag Persona');
    await ensureStandalonePerson('Otra Persona Distinta');

    await page.goto('/');
    await waitForCanvas(page);
    await fitView(page);

    // Edit the note inline through the inspector (autosave, no Save button).
    await selectPerson(page, 'Rag Persona');
    await page.getByTestId('details-button').click();
    const drawer = page.getByTestId('inspector-drawer');
    await expect(drawer).toBeVisible();
    const moreToggle = page.getByTestId('toggle-more-details');
    if ((await moreToggle.count()) > 0) {
      await moreToggle.click();
    }
    const notes = page.getByTestId('inspector-notes');
    await notes.fill('Nota RAG unica: fundó la biblioteca en 1920');
    await expect(page.getByTestId('autosave-status')).toContainText('Guardado', {
      timeout: 6_000,
    });
    await page.getByTestId('close-inspector').click();

    // Wait until the outbox relay indexed the updated note (poll SSE API).
    let indexedAnswer = '';
    await expect
      .poll(
        async () => {
          const response = await request.post(`${API_URL}/trees/${treeId}/ai/query`, {
            data: { question: '¿Qué información hay sobre Rag Persona y la biblioteca?' },
          });
          if (!response.ok()) return '';
          indexedAnswer = await response.text();
          return indexedAnswer;
        },
        { timeout: 25_000, intervals: [1000, 1500, 2000] },
      )
      .toContain('fundó la biblioteca');
    expect(indexedAnswer).toContain(ragPersonId);

    // Use the streaming chat UI.
    await page.getByTestId('ai-chat-button').click();
    await expect(page.getByTestId('ai-chat-drawer')).toBeVisible();
    await page.getByTestId('ai-chat-input').fill('¿Qué sabés de Rag Persona?');
    await page.getByTestId('ai-chat-send').click();

    await expect(page.getByTestId('ai-chat-assistant-message').last()).toBeVisible({
      timeout: 15_000,
    });
    await expect
      .poll(
        async () => page.getByTestId('ai-chat-assistant-message').last().innerText(),
        { timeout: 15_000 },
      )
      .toContain('biblioteca');

    const citation = page.getByTestId(`ai-citation-${ragPersonId}`);
    await expect(citation).toBeVisible({ timeout: 10_000 });
    await citation.click();
    await expect(page.getByTestId('node-toolbar')).toHaveAttribute(
      'aria-label',
      'Acciones para Rag Persona',
      { timeout: 8_000 },
    );
    await page.getByTestId('close-ai-chat').click();
  });

  test('duplicate candidates merge in one click preserving relationships and Ctrl+Z reverts', async ({
    page,
    request,
  }) => {
    const treesResponse = await request.get(`${API_URL}/trees`);
    const treesBody = (await treesResponse.json()) as { trees: { id: string }[] };
    const treeId = treesBody.trees[0]?.id;
    if (!treeId) throw new Error('Tree must exist from previous test');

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

    const primaryId = await ensurePerson('Duplicado Fénix');
    const secondaryId = await ensurePerson('Duplicado Fenix');
    const childId = await ensurePerson('Duplicado Hijo');

    for (const id of [primaryId, secondaryId]) {
      const patched = await request.patch(`${API_URL}/persons/${id}`, {
        data: {
          birth_date: { raw: '1999-09-09' },
          birth_place: 'Rosario',
        },
      });
      expect(patched.ok()).toBeTruthy();
    }

    // Link child to the secondary duplicate so merge must preserve the relationship.
    const subRes = await request.get(`${API_URL}/trees/${treeId}/subgraph`);
    const sub = (await subRes.json()) as {
      links: { kind: string; source_person_id: string; target_person_id: string }[];
    };
    const alreadyLinked = sub.links.some(
      (link) =>
        link.kind === 'parent_child' &&
        link.source_person_id === secondaryId &&
        link.target_person_id === childId,
    );
    if (!alreadyLinked) {
      const linked = await request.post(`${API_URL}/trees/${treeId}/links`, {
        data: {
          kind: 'parent_child',
          person_id: secondaryId,
          other_person_id: childId,
        },
      });
      expect(linked.ok()).toBeTruthy();
    }

    // Wait until embeddings are indexed and the duplicate pair is proposed.
    await expect
      .poll(
        async () => {
          const response = await request.get(
            `${API_URL}/trees/${treeId}/resolution/candidates?threshold=0.75&limit=20`,
          );
          if (!response.ok()) return false;
          const body = (await response.json()) as {
            candidates: { person_a: { id: string }; person_b: { id: string } }[];
          };
          return body.candidates.some((candidate) => {
            const ids = [candidate.person_a.id, candidate.person_b.id];
            return ids.includes(primaryId) && ids.includes(secondaryId);
          });
        },
        { timeout: 25_000, intervals: [1000, 1500, 2000] },
      )
      .toBe(true);

    await page.goto('/');
    await waitForCanvas(page);
    await fitView(page);

    const badge = page.getByTestId('dedup-badge');
    await expect(badge).toBeVisible({ timeout: 15_000 });
    await badge.click();
    const panel = page.getByTestId('dedup-panel');
    await expect(panel).toBeVisible();
    const candidate = panel
      .locator('[data-testid^="dedup-candidate-"]')
      .filter({ hasText: 'Duplicado Fénix' })
      .filter({ hasText: 'Duplicado Fenix' })
      .first();
    await expect(candidate).toBeVisible({ timeout: 10_000 });
    await candidate.locator('[data-testid^="merge-candidate-"]').click();

    await expect(page.getByText('Perfiles fusionados')).toBeVisible({ timeout: 15_000 });
    await expect
      .poll(
        async () =>
          (await page.locator('[data-person-name="Duplicado Fénix"], [data-person-name="Duplicado Fenix"]').count()),
        { timeout: 10_000 },
      )
      .toBe(1);
    await expect(personNode(page, 'Duplicado Hijo')).toBeVisible();

    // Integrity: one duplicate remains active with preserved relationship.
    const mergedSubgraph = await (
      await request.get(`${API_URL}/trees/${treeId}/subgraph`)
    ).json() as {
      persons: { id: string; display_name: string }[];
      links: { kind: string; source_person_id: string; target_person_id: string }[];
    };
    const activeDuplicates = mergedSubgraph.persons.filter((person) =>
      ['Duplicado Fénix', 'Duplicado Fenix'].includes(person.display_name),
    );
    expect(activeDuplicates).toHaveLength(1);
    const survivingId = activeDuplicates[0]?.id;
    expect(
      mergedSubgraph.links.some(
        (link) =>
          link.kind === 'parent_child' &&
          link.source_person_id === survivingId &&
          link.target_person_id === childId,
      ),
    ).toBe(true);

    // Ctrl+Z restores both duplicate profiles and the previous graph.
    await page.keyboard.press('Control+z');
    await expect
      .poll(
        async () =>
          (await page.locator('[data-person-name="Duplicado Fénix"], [data-person-name="Duplicado Fenix"]').count()),
        { timeout: 12_000 },
      )
      .toBe(2);
    const restoredSubgraph = await (
      await request.get(`${API_URL}/trees/${treeId}/subgraph`)
    ).json() as {
      persons: { id: string; display_name: string }[];
      links: { kind: string; source_person_id: string; target_person_id: string }[];
    };
    expect(
      restoredSubgraph.persons.filter((person) =>
        ['Duplicado Fénix', 'Duplicado Fenix'].includes(person.display_name),
      ),
    ).toHaveLength(2);
    expect(
      restoredSubgraph.links.some(
        (link) =>
          link.kind === 'parent_child' &&
          link.source_person_id === secondaryId &&
          link.target_person_id === childId,
      ),
    ).toBe(true);
  });
});
