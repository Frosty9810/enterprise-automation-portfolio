import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';
import { startLab } from './lab.mjs';

const payload = JSON.parse(await readFile(new URL('./handoff.json', import.meta.url), 'utf8'));

test('HubSpot pages normalize names and lifecycle; only GoHighLevel lifecycle changes', async (t) => {
  const lab = await startLab({ throttle: true, timeout: false });
  t.after(lab.close);
  assert.deepEqual(await lab.list(), [
    { id: '101', email: 'ada@example.test', name: 'Ada', lifecycle: 'prospect' },
    { id: '102', email: 'sam@example.test', name: 'Sam Test', lifecycle: 'qualified' },
  ]);
  assert.deepEqual(lab.trace, [['page', null], ['page', 'page-2']]);

  const contactBefore = await lab.read('ghl-a');
  const event = { eventId: 'one', contactId: '101', lifecycle: 'prospect' };
  const [first, second] = await Promise.all([lab.apply(event), lab.apply(event)]);
  assert.equal(first.status, 'updated');
  assert.deepEqual(second, { ...first, replay: true });
  assert.equal((await lab.apply({ ...event, eventId: 'same-state' })).status, 'unchanged');
  assert.deepEqual(lab.trace.filter(([kind]) => kind === 'attempt' || kind === 'write'), [
    ['attempt', 'ghl-a'], ['attempt', 'ghl-a'], ['write', 'ghl-a', 'prospect'],
  ]);
  assert.deepEqual(await lab.read('ghl-a'), {
    ...contactBefore, customFields: [
      { id: 'local_note', value: 'keep me' }, { id: 'demo_hubspot_lifecycle', value: 'prospect' },
    ],
  });
  await assert.rejects(lab.apply({ ...event, lifecycle: 'customer' }), /event ID conflict/);
  assert.equal(lab.trace.filter(([kind]) => kind === 'attempt').length, 2);
});

test('timeout after write reconciles by destination read and does not resend', async (t) => {
  const lab = await startLab();
  t.after(lab.close);
  const first = await lab.apply(payload);
  assert.equal(first.status, 'reconciled');
  assert.deepEqual(await lab.apply(payload), { ...first, replay: true });
  assert.deepEqual(lab.trace.slice(-4), [
    ['read', 'ghl-b'], ['attempt', 'ghl-b'], ['write', 'ghl-b', 'qualified'], ['read', 'ghl-b'],
  ]);
});

test('timeout without visible effect stays uncertain and blocks new events', async (t) => {
  const lab = await startLab({ timeout: 'uncommitted' });
  t.after(lab.close);
  const result = await lab.apply(payload);
  assert.equal(result.status, 'uncertain');
  assert.deepEqual(await lab.apply(payload), result);
  await assert.rejects(lab.apply({ ...payload, eventId: 'other' }), /held for reconciliation/);
  assert.deepEqual(lab.trace.filter(([kind]) => ['attempt', 'write'].includes(kind)), [['attempt', 'ghl-b']]);
});

test('foreign location, caller-specified location, unlinked IDs and stale stage cannot write', async (t) => {
  const lab = await startLab({ wrongLocation: true });
  t.after(lab.close);
  await assert.rejects(lab.apply({ ...payload, locationId: 'other-location' }), /invalid handoff/);
  await assert.rejects(lab.apply({ ...payload, contactId: '999' }), /invalid handoff/);
  await assert.rejects(lab.apply({ ...payload, lifecycle: 'customer' }), /disagrees with HubSpot/);
  await assert.rejects(lab.apply(payload), /destination identity mismatch/);
  assert.equal(lab.trace.some(([kind]) => ['attempt', 'write'].includes(kind)), false);
});

test('documented handoff file can be run from the CLI', async () => {
  const cwd = fileURLToPath(new URL('.', import.meta.url));
  const { stdout } = await promisify(execFile)(process.execPath, ['lab.mjs', 'handoff.json'], { cwd });
  const result = JSON.parse(stdout);
  assert.deepEqual(result.receipts.map(({ status, replay }) => [status, replay ?? false]), [
    ['reconciled', false], ['reconciled', true],
  ]);
  assert.deepEqual(result.trace.filter(([kind]) => kind === 'write'), [['write', 'ghl-b', 'qualified']]);
});
