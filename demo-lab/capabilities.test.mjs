import { test } from 'node:test';
import assert from 'node:assert/strict';
import { DatabaseSync } from 'node:sqlite';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { createLabServer } from './server.mjs';
import report from '../reports/billing-recovery.json' with {type:'json'};

test('coverage maturity, catalog destinations and public evidence agree', async t => {
  const db = new DatabaseSync(':memory:');
  const app = createLabServer(db);
  await new Promise(resolve => app.listen(0,'127.0.0.1',resolve));
  t.after(() => { app.close(); db.close(); });
  const get = path => fetch('http://127.0.0.1:' + app.address().port + path);
  const { rows, projects } = await (await get('/api/capabilities')).json();
  assert.equal(projects.length,73);
  assert.equal(new Set(rows.map(row => row.title)).size,rows.length);
  const links = new Set(['reports/billing-recovery.json']);
  for (const row of rows) {
    assert.ok(['Applications','Portfolio','Expansion'].includes(row.group));
    assert.ok(['Runnable','Simulator','Design','Uncovered'].includes(row.state));
    assert.ok(row.roles.length && row.technology && row.next && row.scope);
    assert.equal(Boolean(row.check), ['Runnable','Simulator'].includes(row.state));
    assert.equal(Boolean(row.artifact), row.state !== 'Uncovered');
    if (row.artifact) {
      assert.ok(projects.some(p => p.id === row.project));
      links.add(row.artifact);
    }
    if (row.check) links.add(row.check);
  }
  for (const path of links) {
    assert.doesNotMatch(path,/(^\/|\.\.|\\|[?#])/);
    const result = await get('/evidence/' + path);
    assert.equal(result.status,200,path);
    assert.equal(await result.text(),readFileSync(new URL('../'+path,import.meta.url),'utf8'));
  }
  assert.equal((await get('/evidence/package.json')).status,404);
});

test('recorded billing smoke refers to this implementation and fixture', () => {
  for (const [path,hash] of Object.entries(report.sha256)) {
    const data = readFileSync(new URL('../'+path,import.meta.url));
    assert.equal(createHash('sha256').update(data).digest('hex'),hash,path);
  }
  assert.equal(report.case.receipt.localEffects,1);
  assert.equal(report.case.deliveries,2);
});
