import { expect, test } from '@playwright/test';

const API_URL = process.env.E2E_API_URL ?? 'http://localhost:8000/api/v1';

test.describe('Tree smoke', () => {
  test('UI shell renders zero-config canvas with focused root card and API health ok', async ({
    page,
  }) => {
    await page.goto('/');

    await expect(page).toHaveTitle(/Tree/i);
    await expect(page.getByTestId('app-shell')).toBeVisible();
    await expect(page.getByTestId('canvas-page')).toBeVisible();
    await expect(page.getByTestId('root-card')).toBeVisible();
    await expect(
      page.getByPlaceholder('Empezá acá — escribí un nombre'),
    ).toBeVisible();
    await expect(page.getByTestId('api-health')).toHaveText(/^\s*ok\s*$/i, {
      timeout: 15_000,
    });
  });

  test('API health endpoint responds ok', async ({ request }) => {
    const response = await request.get(`${API_URL}/health`);

    expect(response.status()).toBe(200);
    const body = (await response.json()) as Record<string, unknown>;
    expect(body.status).toBe('ok');
    expect(body.service).toBe('tree-api');
    expect(body.version).toMatch(/^0\./);
  });
});
