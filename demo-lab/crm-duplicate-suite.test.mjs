import assert from 'node:assert/strict';
import { DatabaseSync } from 'node:sqlite';
import test from 'node:test';
import { flagshipSuite } from './flagship-suite.mjs';
import { crmDuplicateReviewFixture } from './crm-duplicate-fixture.mjs';
import { createLabServer } from './server.mjs';

function setup(t) {
  const db = new DatabaseSync(':memory:');
  t.after(() => db.close());
  return {db, suite: flagshipSuite(db)};
}

test('F07 batch triage retains a source-bound reviewed analysis without changing CRM records', async t => {
  const {db, suite} = setup(t);
  const input = structuredClone(crmDuplicateReviewFixture);
  const before = structuredClone(input);
  const receipt = await suite.evaluate('F07', input);
  assert.deepEqual(input, before);
  assert.deepEqual(receipt.input, before);
  assert.equal(receipt.result.action, 'duplicate_review_queue');
  assert.equal(receipt.result.candidatePairs, 1);
  assert.equal(receipt.result.holds, 2);
  assert.equal(receipt.result.localWrites, 0);
  assert.equal(receipt.result.externalActions, 0);
  assert.doesNotMatch(JSON.stringify(receipt.result.queue), /example.test|Synthetic Assets|other-demo/);
  assert.equal(db.prepare('SELECT COUNT(*) AS n FROM flagship_receipts').get().n, 1);
  assert.throws(() => suite.export(receipt.receiptId), /acknowledgement/);
  suite.review(receipt.receiptId, 'Synthetic analyst');
  const exported = suite.export(receipt.receiptId);
  assert.equal(exported.input.records.length, 10);
  assert.ok(exported.input.records.some(record => record.tenant === 'other-demo'));
  assert.equal(exported.result.localWrites, 0);
  assert.match(receipt.sourceHash, /^[a-f0-9]{64}$/);
  const paths = suite.catalog().find(project => project.id === 'F07').sources.map(source => source.path);
  for (const path of ['crm-duplicate-review.mjs', 'crm-duplicate-fixture.mjs', 'crm-duplicate-suite.test.mjs', 'crm-duplicate-ui.test.mjs'])
    assert.ok(paths.includes(path), path);
});

test('F07 rejects malformed batch tails and extra pair controls without saving partial receipts', async t => {
  const {db, suite} = setup(t);
  for (const mutate of [
    input => { input.records.at(-1).revision = true; },
    input => { input.records.at(-1).id = input.records[0].id; },
    input => { input.keepId = input.records[0].id; },
    input => { input.acknowledged = true; },
  ]) {
    const input = structuredClone(crmDuplicateReviewFixture); mutate(input);
    await assert.rejects(suite.evaluate('F07', input));
    assert.equal(db.prepare('SELECT COUNT(*) AS n FROM flagship_receipts').get().n, 0);
  }
});

test('legacy F07 pair simulation remains the default and separate from read-only batch review', async t => {
  const {suite} = setup(t);
  const input = suite.example('F07');
  assert.equal(input.mode, 'simulate_apply_undo');
  const receipt = await suite.evaluate('F07', input);
  assert.equal(receipt.result.action, 'simulated_merge_reversed');
  assert.equal(receipt.result.undoAllowed, true);
  assert.deepEqual(receipt.result.restored, receipt.result.before);
});

test('HTTP batch triage, portable fixture and pair preview retain the normal source/review boundaries', async t => {
  const db = new DatabaseSync(':memory:');
  const server = createLabServer(db);
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
  t.after(async () => { await new Promise(resolve => server.close(resolve)); db.close(); });
  const base = 'http://127.0.0.1:' + server.address().port;
  const post = (operation, body, headers = {}) => fetch(base + '/api/flagships/' + operation, {
    method: 'POST', headers: {'Content-Type': 'application/json', 'X-Demo-Client': 'local-showcase', ...headers},
    body: JSON.stringify(body),
  });
  const fixture = await fetch(base + '/crm-duplicate-fixture.mjs');
  assert.equal(fixture.status, 200);
  assert.match(fixture.headers.get('content-type'), /javascript/);
  assert.equal(fixture.headers.get('x-content-type-options'), 'nosniff');
  assert.match(await fixture.text(), /crmDuplicateReviewFixture/);
  const body = {toolId: 'F07', input: structuredClone(crmDuplicateReviewFixture)};
  assert.equal((await post('evaluate', body, {Origin: 'https://foreign.invalid'})).status, 403);
  const response = await post('evaluate', body);
  assert.equal(response.status, 200);
  const batch = await response.json();
  assert.equal(batch.result.queue.length, 3);
  assert.equal((await post('export', {receiptId: batch.receiptId})).status, 400);
  const row = batch.result.queue.find(item => item.action === 'merge_preview');
  const records = row.recordIds.map(id => batch.input.records.find(record => record.id === id));
  const pairResponse = await post('evaluate', {toolId: 'F07', input: {
    tenant: batch.input.tenant, records, keepId: row.recordIds[0], duplicateId: row.recordIds[1], mode: 'preview',
  }});
  const pair = await pairResponse.json();
  assert.equal(pairResponse.status, 200);
  assert.equal(pair.result.action, 'merge_preview');
  assert.equal(pair.review, null);
  assert.equal(pair.result.externalActions, 0);
  assert.equal((await post('review', {receiptId: batch.receiptId, actor: 'HTTP fixture analyst'})).status, 200);
  const exported = await (await post('export', {receiptId: batch.receiptId})).json();
  assert.equal(exported.input.records.length, 10);
  assert.equal((await post('export', {receiptId: pair.receiptId})).status, 400);
});
