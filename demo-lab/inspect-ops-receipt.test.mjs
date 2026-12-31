import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { inspectStoredReceipt, parseInspectionArgs } from './inspect-ops-receipt.mjs';
import { reliabilityDesk } from './reliability.mjs';

const command = fileURLToPath(new URL('./inspect-ops-receipt.mjs', import.meta.url));
const hash = file => createHash('sha256').update(readFileSync(file)).digest('hex');
const run = args => spawnSync(process.execPath, [command, ...args], { encoding: 'utf8', timeout: 10000, windowsHide: true });

function setup(t, outcome = 'success') {
  const directory = mkdtempSync(join(tmpdir(), 'ops-inspect-test-'));
  t.after(() => rmSync(directory, { recursive: true, force: true }));
  const file = join(directory, 'saved lab.sqlite');
  const db = new DatabaseSync(file);
  const desk = reliabilityDesk(db);
  const id = desk.submit('OPS-01', { projectId: 'OPS-01', eventId: 'saved-receipt', storageConsent: true,
    contact: { email: 'private-fixture@example.test', firstName: 'Private synthetic name' } }).receiptId;
  desk.review(id, 'Private fixture reviewer');
  if (outcome) desk.execute(id, outcome);
  db.close();
  return { directory, file, id, args: ['--database', file, '--receipt', id] };
}

test('CLI inspects a completed saved receipt without changing the database or disclosing its payload', t => {
  const x = setup(t), before = hash(x.file);
  const result = run(x.args);
  assert.equal(result.status, 0, result.stderr);
  const report = JSON.parse(result.stdout);
  assert.equal(report.receiptId, x.id);
  assert.equal(report.status, 'completed');
  assert.equal(report.valid, true);
  assert.equal(report.mode, 'read_only');
  assert.equal(report.effect.status, 'matches_receipt');
  assert.equal(report.history.inferredAttempts, 1);
  assert.equal(hash(x.file), before);
  assert.doesNotMatch(result.stdout + result.stderr, /private-fixture|Private synthetic name|Private fixture reviewer|saved lab/);
  assert.match(report.scope, /Not completion.*No recovery action/);
});

test('uncertain and reviewed states remain consistent without triggering reconciliation or execution', async t => {
  for (const outcome of ['timeout_after', null]) await t.test(String(outcome), t => {
    const x = setup(t, outcome), before = hash(x.file);
    const result = run(['--receipt', x.id, '--database', x.file]);
    assert.equal(result.status, 0, result.stderr);
    const report = JSON.parse(result.stdout);
    assert.equal(report.status, outcome ? 'uncertain' : 'reviewed');
    assert.equal(report.history.eventCount, outcome ? 3 : 2);
    assert.equal(report.history.inferredAttempts, outcome ? 1 : 0);
    assert.equal(report.effect.present, Boolean(outcome));
    assert.equal(hash(x.file), before);
  });
});

test('corruption returns an invalid report and exit one while retaining the exact saved bytes', async t => {
  for (const mutation of ['altered', 'missing', 'history']) await t.test(mutation, t => {
    const x = setup(t), db = new DatabaseSync(x.file);
    if (mutation === 'altered') db.prepare("UPDATE reliability_effects SET payload='{}' WHERE intent_id=?").run(x.id);
    if (mutation === 'missing') db.prepare('DELETE FROM reliability_effects WHERE intent_id=?').run(x.id);
    if (mutation === 'history') db.prepare("UPDATE reliability_events SET detail='[' WHERE intent_id=? AND kind='reviewed'").run(x.id);
    db.close();
    const before = hash(x.file), result = run(x.args);
    assert.equal(result.status, 1, result.stderr);
    const report = JSON.parse(result.stdout);
    assert.equal(report.valid, false);
    assert.deepEqual(report.findings.map(item => item.code), [mutation === 'altered' ? 'effect_payload_mismatch' : mutation === 'missing' ? 'effect_missing' : 'invalid_history_event']);
    assert.equal(hash(x.file), before);
    assert.doesNotMatch(result.stdout + result.stderr, /private-fixture|Private synthetic|saved lab/);
  });
});

test('missing, non-SQLite and unrelated databases fail without initializing or creating a file', async t => {
  for (const kind of ['missing', 'empty', 'non-sqlite', 'unrelated']) await t.test(kind, t => {
    const x = setup(t), file = join(x.directory, 'sensitive-path.sqlite');
    if (kind === 'empty') writeFileSync(file, '');
    if (kind === 'non-sqlite') writeFileSync(file, 'private-fixture@example.test');
    if (kind === 'unrelated') { const db = new DatabaseSync(file); db.exec('CREATE TABLE unrelated(value TEXT)'); db.close(); }
    const before = existsSync(file) ? hash(file) : null;
    const result = run(['--database', file, '--receipt', x.id]);
    assert.equal(result.status, 2);
    assert.equal(result.stdout, '');
    assert.match(result.stderr, /Cannot verify this existing database/);
    assert.doesNotMatch(result.stderr, /sensitive-path|private-fixture|no such table|not a database/);
    assert.equal(existsSync(file) ? hash(file) : null, before);
  });
});

test('unknown receipt is a read error, not a valid or inconsistent receipt', t => {
  const x = setup(t), before = hash(x.file);
  const result = run(['--database', x.file, '--receipt', '0'.repeat(64)]);
  assert.equal(result.status, 2);
  assert.equal(result.stdout, '');
  assert.match(result.stderr, /No matching local reliability receipt/);
  assert.equal(hash(x.file), before);
});

test('CLI accepts explicit arguments only and validates before opening a database', t => {
  const x = setup(t), absent = join(x.directory, 'do-not-create.sqlite');
  for (const args of [[], ['--database', absent], ['--receipt', x.id], ['--database', absent, '--receipt', 'bad'],
    ['--database', absent, '--receipt', x.id, '--execute', 'success'],
    ['--database', absent, '--database', absent, '--receipt', x.id], ['--help', '--receipt', x.id],
    ['--database', '--receipt', x.id], ['positional', absent, '--receipt', x.id]]) {
    const result = run(args);
    assert.equal(result.status, 2, JSON.stringify(args));
    assert.equal(result.stdout, '');
    assert.match(result.stderr, /Usage:/);
    assert.equal(existsSync(absent), false);
  }
  const help = run(['--help']);
  assert.equal(help.status, 0); assert.match(help.stdout, /existing lab SQLite/);
  assert.deepEqual(parseInspectionArgs(x.args), { database:x.file, receiptId:x.id });
  assert.throws(() => inspectStoredReceipt(absent, 'BAD'), /Usage:/);
  assert.throws(() => inspectStoredReceipt(absent, BigInt('1'.repeat(64))), /Usage:/);
  assert.equal(existsSync(absent), false);
});
