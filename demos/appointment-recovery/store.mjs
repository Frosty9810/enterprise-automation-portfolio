import { DatabaseSync } from 'node:sqlite';

export function openStore(path = ':memory:') {
  const db = new DatabaseSync(path);
  db.exec(`
    CREATE TABLE IF NOT EXISTS receipts (
      id TEXT, revision INTEGER, payload TEXT NOT NULL, PRIMARY KEY(id,revision)
    );
    CREATE TABLE IF NOT EXISTS appointments (
      id TEXT PRIMARY KEY, revision INTEGER, contact TEXT, status TEXT,
      FOREIGN KEY(id,revision) REFERENCES receipts(id,revision)
    );
    CREATE TABLE IF NOT EXISTS outbox (
      id TEXT PRIMARY KEY REFERENCES appointments(id), revision INTEGER,
      contact TEXT, purpose TEXT DEFAULT 'sms:reschedule',
      FOREIGN KEY(id,revision) REFERENCES receipts(id,revision)
    );
  `);
  return db;
}

function apply(db, event) {
  const { id, revision, contactId, appointmentStatus, smsConsent, dnd, propose } = event;
  if (event.locationId !== 'lab' || event.calendarId !== 'consult' ||
      ![id, contactId].every(x => typeof x === 'string' && /^[a-z0-9-]+$/.test(x)) ||
      !Number.isSafeInteger(revision) || revision < 1 ||
      !['confirmed', 'noshow', 'cancelled', 'showed', 'rescheduled'].includes(appointmentStatus)) {
    throw new Error('Invalid calendar event');
  }
  const eligible = appointmentStatus === 'noshow' && smsConsent === true && dnd === false;
  if (propose !== eligible) throw new Error('Unsafe workflow decision');

  const payload = JSON.stringify([contactId, appointmentStatus, smsConsent, dnd]);
  const prior = db.prepare('SELECT payload FROM receipts WHERE id=? AND revision=?').get(id, revision);
  if (prior) {
    if (prior.payload !== payload) throw new Error('Conflicting revision');
    return 'replay';
  }
  const current = db.prepare('SELECT * FROM appointments WHERE id=?').get(id);
  if (current && current.contact !== contactId) throw new Error('Contact changed');
  db.prepare('INSERT INTO receipts VALUES (?,?,?)').run(id, revision, payload);
  if (current && current.revision > revision) return 'stale';

  db.prepare(`INSERT INTO appointments VALUES (?,?,?,?)
    ON CONFLICT(id) DO UPDATE SET revision=excluded.revision, status=excluded.status`)
    .run(id, revision, contactId, appointmentStatus);
  db.prepare('DELETE FROM outbox WHERE id=?').run(id);
  if (!eligible) return 'held';
  db.prepare('INSERT INTO outbox(id,revision,contact) VALUES (?,?,?)').run(id, revision, contactId);
  return 'proposed';
}

export function reconcile(db, events, reservations) {
  db.exec('BEGIN IMMEDIATE');
  try {
    const decisions = events.map(event => apply(db, event));
    // Check the independent booking snapshot even on exact feed replays.
    for (const row of db.prepare('SELECT id, contact FROM outbox').all()) {
      const booking = reservations.get(row.id);
      if (booking?.contactId !== row.contact || booking.status !== 'active') {
        db.prepare('DELETE FROM outbox WHERE id=?').run(row.id);
      }
    }
    db.exec('COMMIT');
    return decisions;
  } catch (error) {
    db.exec('ROLLBACK');
    throw error;
  }
}
