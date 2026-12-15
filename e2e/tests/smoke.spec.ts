import { expect, test } from '@playwright/test';

const API_URL = process.env.E2E_API_URL ?? 'http://localhost:8000/api/v1';

test.describe('Tree smoke', () => {
  test('UI shell renders root card and reaches API health ok', async ({ page }) => {
    await page.goto('/');

    await expect(page).toHaveTitle(/Tree/i);
    await expect(page.getByTestId('app-shell')).toBeVisible();
    await expect(page.getByTestId('root-card')).toContainText(
      'Empezá acá — escribí un nombre',
    );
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
    expect(body.version).toBe('0.0.1');
  });
});
