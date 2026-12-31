import { expect, test } from '@playwright/test';

test('searches the capability map and clears the search', async ({ page }) => {
  await page.goto('/capabilities');
  const cards = page.getByRole('article');
  const billing = page.getByRole('heading', { name: 'Python REST · GraphQL · event webhooks' });
  const salesforce = page.getByRole('heading', { name: 'Salesforce · RevOps', exact: true });
  await expect(billing).toBeVisible();
  await expect(salesforce).toBeVisible();

  await page.getByRole('searchbox').fill('GraphQL');
  await expect(billing).toBeVisible();
  await expect(salesforce).toHaveCount(0);
  const source = cards.filter({ has: billing }).getByRole('link', { name: 'Source' });
  await expect(source).toHaveAttribute('href', '/evidence/demo-lab/billing/service.py');

  await page.getByRole('button', { name: 'Clear' }).click();
  await expect(page.getByRole('searchbox')).toHaveValue('');
  await expect(salesforce).toBeVisible();
});
