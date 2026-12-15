import { expect, test, type Locator, type Page } from '@playwright/test';

const API_URL = process.env.E2E_API_URL ?? 'http://localhost:8000/api/v1';
const BASE_URL = process.env.E2E_BASE_URL ?? 'http://localhost:5173';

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

async function dispatchFileDropOnLocator(
  page: Page,
  locator: Locator,
  filename: string,
  bytesBase64: string,
  contentType: string,
): Promise<void> {
  await locator.evaluate(
    (element, payload) => {
      const binary = atob(payload.bytesBase64);
      const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
      const file = new File([bytes], payload.filename, { type: payload.contentType });
      const dataTransfer = new DataTransfer();
      dataTransfer.items.add(file);
      for (const type of ['dragenter', 'dragover', 'drop']) {
        element.dispatchEvent(
          new DragEvent(type, {
            bubbles: true,
            cancelable: true,
            dataTransfer,
          }),
        );
      }
    },
    { filename, bytesBase64, contentType },
  );
  void page;
}

const SAMPLE_GEDCOM = [
  '0 HEAD',
  '1 GEDC',
  '2 VERS 5.5.1',
  '1 CHAR UTF-8',
  '0 @I1@ INDI',
  '1 NAME GED Uno',
  '1 SEX M',
  '1 BIRT',
  '2 DATE 1940',
  '0 @I2@ INDI',
  '1 NAME GED Dos',
  '1 SEX F',
  '1 BIRT',
  '2 DATE 1945',
  '0 @I3@ INDI',
  '1 NAME GED Tres',
  '1 SEX M',
  '1 BIRT',
  '2 DATE 1970',
  '0 @F1@ FAM',
  '1 HUSB @I1@',
  '1 WIFE @I2@',
  '1 CHIL @I3@',
  '0 TRLR',
  '',
].join('\n');

test.describe.serial('Wave 2 collaboration, media, GEDCOM and history', () => {
  test('Compartir en 1 clic copia enlace seguro y la vista incognita redacta personas vivas', async ({
    page,
    browser,
    request,
  }) => {
    // Seed deterministic people through the public API.
    const treesResponse = await request.get(`${API_URL}/trees`);
    expect(treesResponse.ok()).toBeTruthy();
    const treesBody = (await treesResponse.json()) as { trees: { id: string }[] };
    let treeId = treesBody.trees[0]?.id;
    if (!treeId) {
      const created = await request.post(`${API_URL}/trees`, { data: {} });
      expect(created.ok()).toBeTruthy();
      treeId = ((await created.json()) as { tree: { id: string } }).tree.id;
    }

    async function ensureStandalonePerson(name: string): Promise<string> {
      const subgraphResponse = await request.get(`${API_URL}/trees/${treeId}/subgraph`);
      const subgraph = (await subgraphResponse.json()) as {
        persons: { id: string; display_name: string }[];
      };
      const existing = subgraph.persons.find((person) => person.display_name === name);
      if (existing) return existing.id;
      const created = await request.post(`${API_URL}/trees/${treeId}/persons/quick`, {
        data: { display_name: name },
      });
      expect(created.ok()).toBeTruthy();
      return ((await created.json()) as { person: { id: string } }).person.id;
    }

    const livingId = await ensureStandalonePerson('Viva Compartida');
    const deceasedId = await ensureStandalonePerson('Fallecida Compartida');

    const livingPatch = await request.patch(`${API_URL}/persons/${livingId}`, {
      data: {
        birth_date: { raw: '1990-01-02' },
        birth_place: 'Capital Viva',
        notes: 'Nota secreta viva',
      },
    });
    expect(livingPatch.ok()).toBeTruthy();
    const deceasedPatch = await request.patch(`${API_URL}/persons/${deceasedId}`, {
      data: {
        birth_date: { raw: '1940' },
        death_date: { raw: '2020' },
        birth_place: 'Rosario',
        notes: 'Dato publico fallecido',
      },
    });
    expect(deceasedPatch.ok()).toBeTruthy();

    await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
    await page.goto('/');
    await waitForCanvas(page);
    await fitView(page);

    const shareButton = page.getByTestId('share-button');
    await expect(shareButton).toBeEnabled({ timeout: 10_000 });
    await shareButton.click();

    const popover = page.getByTestId('share-popover');
    await expect(popover).toBeVisible();
    const urlInput = page.getByTestId('share-url-input');
    await expect(urlInput).toHaveValue(/\/share\/[A-Za-z0-9_-]{8,}/, { timeout: 10_000 });

    const viewerUrl = await urlInput.inputValue();
    expect(viewerUrl).toContain('/share/');
    await expect(page.getByTestId('share-redact-living')).toBeChecked();
    await expect(page.getByTestId('share-role-viewer')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByText('Enlace copiado')).toBeVisible();
    await expect
      .poll(async () => page.evaluate(() => navigator.clipboard.readText()))
      .toBe(viewerUrl);

    // Switching role creates a fresh editor link.
    await page.getByTestId('share-role-editor').click();
    await expect(page.getByTestId('share-role-editor')).toHaveAttribute('aria-pressed', 'true');
    await expect.poll(async () => urlInput.inputValue()).not.toBe(viewerUrl);
    const editorUrl = await urlInput.inputValue();
    expect(editorUrl).not.toBe(viewerUrl);

    await page.getByTestId('share-role-viewer').click();
    await expect(page.getByTestId('share-role-viewer')).toHaveAttribute('aria-pressed', 'true');
    await expect.poll(async () => urlInput.inputValue()).not.toBe(editorUrl);
    const finalViewerUrl = await urlInput.inputValue();
    await page.getByTestId('close-share-popover').click();
    await expect(popover).toHaveCount(0);

    // Open the share link in an incognito context (no cookies, no workspace state).
    const incognito = await browser.newContext();
    const publicPage = await incognito.newPage();
    const sharePath = new URL(finalViewerUrl).pathname;
    await publicPage.goto(`${BASE_URL}${sharePath}`);

    await expect(publicPage.getByTestId('shared-tree-page')).toBeVisible({ timeout: 15_000 });
    await expect(publicPage.getByTestId('shared-role-badge')).toContainText('Solo lectura');
    await expect(publicPage.getByTestId('shared-redaction-badge')).toBeVisible();

    const livingCard = publicPage.locator('[data-person-name="Viva Compartida"]');
    await expect(livingCard).toBeVisible();
    await expect(
      livingCard.locator('[data-testid^="shared-person-private-"]'),
    ).toBeVisible();
    await expect(livingCard).not.toContainText('1990-01-02');
    await expect(livingCard).not.toContainText('Capital Viva');
    await expect(livingCard).not.toContainText('Nota secreta viva');

    const deceasedCard = publicPage.locator('[data-person-name="Fallecida Compartida"]');
    await expect(deceasedCard).toBeVisible();
    await expect(deceasedCard).toContainText('1940');
    await expect(deceasedCard).toContainText('2020');
    await expect(deceasedCard).toContainText('Dato publico fallecido');

    await publicPage.goto(`${BASE_URL}/share/token-invalido-inexistente`);
    await expect(publicPage.getByTestId('shared-tree-error')).toBeVisible({ timeout: 10_000 });
    await incognito.close();
  });

  test('drop .ged on canvas imports the tree, creates snapshot and persists media drops', async ({
    page,
  }) => {
    await page.goto('/');
    await waitForCanvas(page);
    await fitView(page);

    // Show the .ged drop overlay.
    await page.evaluate((gedcom) => {
      const file = new File([gedcom], 'familia.ged', { type: 'text/x-gedcom' });
      const dataTransfer = new DataTransfer();
      dataTransfer.items.add(file);
      (window as unknown as { __treeDt?: DataTransfer }).__treeDt = dataTransfer;
      for (const type of ['dragenter', 'dragover']) {
        window.dispatchEvent(
          new DragEvent(type, { bubbles: true, cancelable: true, dataTransfer }),
        );
      }
    }, SAMPLE_GEDCOM);
    await expect(page.getByTestId('gedcom-dropzone')).toBeVisible();
    await page.evaluate(() => {
      const dataTransfer = (window as unknown as { __treeDt?: DataTransfer }).__treeDt;
      if (dataTransfer) {
        window.dispatchEvent(
          new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer }),
        );
      }
    });

    await expect(page.getByText(/Árbol importado: 3 personas, 1 uniones/)).toBeVisible({
      timeout: 15_000,
    });
    await fitView(page);
    await expect(personNode(page, 'GED Uno')).toBeVisible({ timeout: 10_000 });
    await expect(personNode(page, 'GED Dos')).toBeVisible();
    await expect(personNode(page, 'GED Tres')).toBeVisible();

    // Automatic pre-import snapshot is visible in history.
    await page.getByTestId('history-button').click();
    await expect(page.getByTestId('history-drawer')).toBeVisible();
    await expect(page.getByTestId('history-drawer')).toContainText(
      'Antes de importar GEDCOM',
      { timeout: 10_000 },
    );
    await page.getByTestId('close-history').click();

    // Drop a PNG onto GED Uno -> avatar.
    const pngBase64 =
      'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=';
    await dispatchFileDropOnLocator(
      page,
      page.locator('[data-person-name="GED Uno"][data-testid^="person-node-"]'),
      'foto.png',
      pngBase64,
      'image/png',
    );
    await expect(page.getByText('Foto actualizada')).toBeVisible({ timeout: 20_000 });
    const avatar = personNode(page, 'GED Uno').locator('[data-testid^="person-avatar-"]');
    await expect(avatar).toBeVisible({ timeout: 10_000 });
    await expect
      .poll(async () =>
        avatar.evaluate((img) => {
          const image = img as HTMLImageElement;
          return image.complete && image.naturalWidth > 0;
        }),
      )
      .toBe(true);

    // Drop a PDF onto GED Dos -> document/source.
    const pdfBase64 = Buffer.from(
      '%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n',
      'utf8',
    ).toString('base64');
    await dispatchFileDropOnLocator(
      page,
      page.locator('[data-person-name="GED Dos"][data-testid^="person-node-"]'),
      'acta.pdf',
      pdfBase64,
      'application/pdf',
    );
    await expect(page.getByText('Acta adjuntada')).toBeVisible({ timeout: 20_000 });
    await expect(
      personNode(page, 'GED Dos').locator('[data-testid^="person-doc-"]'),
    ).toBeVisible({ timeout: 10_000 });

    // Reload: media and source attachments persist via MediaSync.
    await page.reload();
    await waitForCanvas(page);
    await fitView(page);
    await expect(
      personNode(page, 'GED Uno').locator('[data-testid^="person-avatar-"]'),
    ).toBeVisible({ timeout: 10_000 });
    await expect(
      personNode(page, 'GED Dos').locator('[data-testid^="person-doc-"]'),
    ).toBeVisible();
  });

  test('create snapshot, delete a person and restore the branch from history', async ({
    page,
  }) => {
    await page.goto('/');
    await waitForCanvas(page);
    await fitView(page);
    await expect(personNode(page, 'GED Uno')).toBeVisible();

    await page.getByTestId('history-button').click();
    const drawer = page.getByTestId('history-drawer');
    await expect(drawer).toBeVisible();
    const snapshotItems = drawer.locator('[data-testid^="snapshot-item-"]');
    await expect(snapshotItems.first()).toBeVisible({ timeout: 10_000 });
    const beforeCount = await snapshotItems.count();

    await page.getByTestId('create-snapshot-button').click();
    await expect(page.getByText('Snapshot creado')).toBeVisible({ timeout: 10_000 });
    await expect(snapshotItems).toHaveCount(beforeCount + 1, { timeout: 10_000 });
    await page.getByTestId('close-history').click();

    await selectPerson(page, 'GED Uno');
    await page.keyboard.press('Delete');
    await expect(personNode(page, 'GED Uno')).toHaveCount(0);
    await expect(page.getByText('Persona eliminada')).toBeVisible();

    await page.getByTestId('history-button').click();
    await expect(drawer).toBeVisible();
    const manualItem = drawer
      .locator('[data-testid^="snapshot-item-"]', { hasText: 'Manual' })
      .first();
    await expect(manualItem).toBeVisible({ timeout: 10_000 });
    await manualItem.locator('[data-testid^="restore-snapshot-"]').click();
    await expect(page.getByText('Snapshot restaurado')).toBeVisible({ timeout: 15_000 });
    await page.getByTestId('close-history').click();

    await expect(personNode(page, 'GED Uno')).toBeVisible({ timeout: 10_000 });
    await page.reload();
    await waitForCanvas(page);
    await expect(personNode(page, 'GED Uno')).toBeVisible({ timeout: 10_000 });
  });
});
