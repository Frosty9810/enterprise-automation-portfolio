import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import test from 'node:test';
import { portfolioInventory } from './project-inventory.mjs';
import { createLabServer, openStore } from './server.mjs';

const require = createRequire(new URL('../demos/analytics-console/package.json', import.meta.url));
const { chromium } = require('@playwright/test');

test('automation routes retain in-viewport navigation across header breakpoints', async t => {
  const db = openStore(':memory:');
  const server = createLabServer(db);
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(async () => {
    await new Promise(resolve => server.close(resolve));
    db.close();
  });
  const browser = await chromium.launch({executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH});
  t.after(() => browser.close());
  const page = await browser.newPage();
  const base = 'http://127.0.0.1:' + server.address().port;
  const entries = portfolioInventory().filter(project => project.collection === 'automation');
  assert.equal(entries.length, 27);
  for (const width of [390, 650, 651, 1280]) {
    await t.test(width + 'px viewport', async () => {
      await page.setViewportSize({width, height: 800});
      let sharedHeaders = 0;
      for (const project of entries) {
        const response = await page.goto(base + project.href);
        assert.equal(response.status(), 200, project.id);
        const layout = await page.evaluate(() => {
          const nav = document.querySelector('header .portfolio-nav');
          const controls = Array.from(nav?.querySelectorAll('a,button') || []);
          return {
            overflowing: document.documentElement.scrollWidth > innerWidth,
            hasSharedNav: Boolean(nav),
            controlCount: controls.length,
            inaccessible: controls.filter(control => {
              const box = control.getBoundingClientRect();
              return control.tabIndex < 0 || control.disabled || !box.height || !box.width ||
                box.left < -0.5 || box.right > innerWidth + 0.5;
            }).map(control => control.textContent.trim()),
          };
        });
        assert.equal(layout.overflowing, false, project.id);
        if (layout.hasSharedNav) {
          sharedHeaders++;
          assert.equal(layout.controlCount, 11, project.id);
          assert.deepEqual(layout.inaccessible, [], project.id);
        }
      }
      assert.equal(sharedHeaders, 21);
    });
  }
});
