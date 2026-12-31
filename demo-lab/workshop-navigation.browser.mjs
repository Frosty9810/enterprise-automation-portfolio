import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createRequire } from 'node:module';
import { createLabServer, openStore } from './server.mjs';
import { portfolioInventory } from './project-inventory.mjs';

const require = createRequire(new URL('../demos/analytics-console/package.json', import.meta.url));
const { chromium, expect } = require('@playwright/test');
const desks = new Map([
  ['PM-01', ['pmClock', 'pmScenario']],
  ['CON-01', ['conClock', 'conContext']],
  ['MED-01', ['refClock', 'refFixture']],
  ['LEGAL-01', ['legalClock', 'legalSource']],
  ['INS-01', ['insClock', 'insEvent']],
  ['EA-01', ['exClock', 'exSource']],
]);

test('workshop links open the selected project in Chromium', async t => {
  const db = openStore(':memory:');
  const server = createLabServer(db);
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(async () => {
    await new Promise(resolve => server.close(resolve));
    db.close();
  });
  const base = 'http://127.0.0.1:' + server.address().port;
  const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH });
  t.after(() => browser.close());
  const projects = portfolioInventory().filter(row => row.collection === 'automation');
  assert.equal(projects.length, 27);
  assert.equal(new Set(projects.map(row => row.id)).size, 27);

  const engineering = portfolioInventory().filter(row => row.collection === 'engineering');
  assert.equal(engineering.length, 9);
  for (const project of engineering) {
    await t.test('one Back from the inventory entry for ' + project.id, async () => {
      const page = await browser.newPage();
      try {
        await page.goto(base + '/projects');
        await page.locator(`a[href="${project.href}"]`).click();
        await expect(page.locator(`[data-project="${project.id}"]`)).toHaveAttribute('aria-pressed', 'true');
        assert.equal(page.url(), base + project.href);
        await page.goBack();
        await expect(page).toHaveURL(base + '/projects');
      } finally {
        await page.close();
      }
    });
  }

  await t.test('sidebar changes support Back and Forward from query and fragment links', async () => {
    const page = await browser.newPage();
    try {
      for (const original of ['/engineering?project=ENG-04', '/engineering#ENG-04']) {
        await page.goto(base + original);
        const initial = page.locator('[data-project="ENG-04"]');
        const next = page.locator('[data-project="ENG-06"]');
        await expect(initial).toHaveAttribute('aria-pressed', 'true');
        await next.click();
        await expect(next).toHaveAttribute('aria-pressed', 'true');
        assert.equal(new URL(page.url()).hash, '#ENG-06');
        await page.goBack();
        await expect(initial).toHaveAttribute('aria-pressed', 'true');
        assert.equal(page.url(), base + original);
        await page.goForward();
        await expect(next).toHaveAttribute('aria-pressed', 'true');
      }
    } finally {
      await page.close();
    }
  });

  const headerLinks = [
    ['GABRIEL ACOSTA / AUTOMATION LAB', '/', 'Gabriel Acosta · Build Studio'],
    ['Product governance', '/product-governance', 'Product Governance · Gabriel Acosta'],
    ['Engineering bench', '/engineering', 'AI Engineering Workbench · Gabriel Acosta'],
  ];
  for (const [name, path, title] of headerLinks) {
    await t.test(name, async () => {
      const page = await browser.newPage();
      try {
        await page.goto(base + '/workshop');
        await expect(page.locator('header a')).toHaveCount(headerLinks.length);
        await page.getByRole('link', { name, exact: true }).click();
        assert.equal(page.url(), base + path);
        await expect(page).toHaveTitle(title);
      } finally {
        await page.close();
      }
    });
  }

  for (const project of projects) {
    await t.test(project.id, async () => {
      const page = await browser.newPage();
      try {
        await page.goto(base + '/workshop');
        const picker = page.locator('#project');
        await expect(picker.locator('option')).toHaveCount(projects.length);
        await picker.selectOption(project.id);
        await page.locator('#domain').click();
        // Check where the real click landed before inspecting the mounted UI.
        assert.equal(page.url(), base + project.href);
        assert.equal(new URL(page.url()).searchParams.get('project'), project.id);
        const desk = desks.get(project.id);
        if (desk) {
          assert.ok((await page.title()).startsWith(project.id + ' |'));
          await expect(page.locator('#' + desk[0])).toHaveText(/fixed|synthetic/i);
          await expect(page.locator('#' + desk[1] + ' option').first()).toBeAttached();
        } else {
          await expect(page.locator('#labShell')).toBeVisible();
          await expect(page.locator('#projectId')).toHaveText(new RegExp('^' + project.id + ' /'));
          await expect(page.locator('#toolContent a[href="/api/artifacts/' + project.id + '/source"]').first()).toBeAttached();
        }
      } finally {
        await page.close();
      }
    });
  }
});
