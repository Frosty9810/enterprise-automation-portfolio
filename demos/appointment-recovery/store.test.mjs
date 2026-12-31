import assert from 'node:assert/strict';
import { test } from 'node:test';
import { mkdtempSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { openStore, reconcile as processFeed } from './store.mjs';

const bookings = new Map([
  ['a', { contactId: 'p', status: 'active' }],
  ['b', { contactId: 'q', status: 'active' }],
]);
const reconcile = (db, events) => processFeed(db, events, bookings);

const missed = {
  locationId: 'lab', calendarId: 'consult', id: 'a', contactId: 'p',
  revision: 1, appointmentStatus: 'noshow', smsConsent: true, dnd: false, propose: true,
};
const count = (db, table) => db.prepare('SELECT count(*) AS n FROM ' + table).get().n;

test('reopening the file preserves receipts and a single proposal', t => {
  const dir = mkdtempSync(join(tmpdir(), 'outbox-'));
  let db;
  t.after(() => {
    if (db?.isOpen) db.close();
    rmSync(dir, { recursive: true });
  });
  const path = join(dir, 'lab.db');
  db = openStore(path);
  reconcile(db, [missed]);
  db.close();
  db = openStore(path);
  assert.deepEqual(reconcile(db, [missed]), ['replay']);
  assert.equal(count(db, 'outbox'), 1);
  assert.equal(count(db, 'receipts'), 1);
});

for (const appointmentStatus of ['cancelled', 'rescheduled', 'showed']) {
  test(appointmentStatus + ' wins in either delivery order', () => {
    const next = { ...missed, appointmentStatus, revision: 2, propose: false };
    for (const batch of [[missed, next], [next, missed]]) {
      const db = openStore();
      reconcile(db, batch);
      assert.equal(count(db, 'outbox'), 0);
      assert.equal(db.prepare('SELECT status FROM appointments').get().status, appointmentStatus);
      db.close();
    }
  });
}

test('withdrawal, unknown consent and suppression retract only the affected proposal', () => {
  for (const flags of [{ smsConsent: false }, { smsConsent: undefined }, { dnd: true }, { dnd: null }]) {
    const db = openStore();
    reconcile(db, [missed, { ...missed, id: 'b', contactId: 'q' }]);
    reconcile(db, [{ ...missed, ...flags, revision: 2, propose: false }, missed]);
    assert.deepEqual(db.prepare('SELECT contact FROM outbox').all().map(r => r.contact), ['q']);
    db.close();
  }
});

test('conflicts, identity changes and unsafe decisions fail closed', () => {
  const db = openStore();
  reconcile(db, [missed]);
  for (const change of [{ appointmentStatus: 'cancelled', propose: false },
    { revision: 2, contactId: 'q' }, { calendarId: 'other' }, { locationId: 'other' },
    { smsConsent: 'true' }, { dnd: true }, { revision: 0 }]) {
    assert.throws(() => reconcile(db, [{ ...missed, ...change }]), /Invalid|Unsafe|changed|Conflicting/);
  }
  assert.equal(count(db, 'receipts'), 1);
  db.close();
});

test('outbox failure rolls back the entire feed including prior deletion', () => {
  const db = openStore();
  reconcile(db, [missed]);
  db.exec(`CREATE TRIGGER fail BEFORE INSERT ON outbox BEGIN SELECT RAISE(ABORT,'full'); END`);
  const batch = [{ ...missed, revision: 2, dnd: true, propose: false }, { ...missed, id: 'b' }];
  assert.throws(() => reconcile(db, batch), /full/);
  for (const table of ['appointments', 'outbox', 'receipts']) {
    assert.deepEqual(db.prepare('SELECT id,revision FROM ' + table).all().map(r => [r.id,r.revision]), [['a',1]]);
  }
  db.exec('DROP TRIGGER fail');
  assert.deepEqual(reconcile(db, batch), ['held','proposed']);
  db.close();
});

test('an independent booking mismatch blocks proposals even on replay', () => {
  for (const booking of [undefined, { contactId: 'p', status: 'cancelled' },
    { contactId: 'q', status: 'active' }]) {
    const db = openStore();
    reconcile(db, [missed]);
    processFeed(db, [missed], new Map([['a', booking]]));
    assert.equal(count(db, 'outbox'), 0);
    db.close();
  }
});
