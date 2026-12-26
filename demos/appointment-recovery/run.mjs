import { reservationDesk } from '../../demo-lab/reservation-ledger.mjs';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { openStore, reconcile } from './store.mjs';

const folder = mkdtempSync(join(tmpdir(), 'appointment-'));
const here = fileURLToPath(new URL('.', import.meta.url));
function cli(...args) {
  return execFileSync(process.execPath, ['../../demo-lab/node_modules/n8n/bin/n8n', ...args], {
    cwd: here, encoding: 'utf8', timeout: 180000,
    env: {
      PATH: process.env.PATH, HOME: folder, N8N_USER_FOLDER: folder,
      N8N_DIAGNOSTICS_ENABLED: 'false', N8N_VERSION_NOTIFICATIONS_ENABLED: 'false',
      N8N_TEMPLATES_ENABLED: 'false', N8N_PERSONALIZATION_ENABLED: 'false',
      N8N_LISTEN_ADDRESS: '127.0.0.1', N8N_RUNNERS_BROKER_LISTEN_ADDRESS: '127.0.0.1',
    },
  });
}

try {
  cli('import:workflow', '--input=workflow.json');
  const raw = cli('execute', '--id=AppointmentLab01', '--rawOutput');
  const execution = JSON.parse(raw.slice(raw.indexOf('{')));
  const result = execution.data?.resultData ?? execution.resultData;
  const items = result.runData['Classify no-shows'][0].data.main[0];
  const events = items.map(item => item.json);
  const db = openStore(process.argv[2]);
  try {
    // Prelinked local reservation receipts, independent of the feed.
    const desk = reservationDesk(db);
    const bookings = new Map();
    for (const [index, contactId] of ['p', 'q', 'r', 's'].entries()) {
      const id = 'abcd'[index];
      const review = { tenant: 'lab', reviewed: true, reviewerLabel: 'fixture' };
      const { reservation } = desk.reserve({
        ...review, requestId: id, resourceId: 'consult', bufferMinutes: 0,
        asOf: '2026-01-01T08:00:00Z', start: `2026-01-01T1${index}:00:00Z`,
        end: `2026-01-01T1${index}:30:00Z`,
      });
      if (id === 'b') desk.cancel({
        ...review, requestId: 'cancel-b', reservationId: reservation.id, expectedRevision: 1,
      });
      const current = desk.state('lab', 'consult').find(row => row.id === reservation.id);
      bookings.set(id, { contactId, status: current.status });
    }
    const decisions = reconcile(db, events, bookings);
    const proposals = db.prepare('SELECT * FROM outbox ORDER BY id').all();
    if (!process.argv[2]) {
      assert.deepEqual(decisions, ['held','proposed','held','stale','held','held','replay']);
      assert.deepEqual(proposals.map(row => row.id), ['a']);
    }
    console.log(JSON.stringify({ decisions, proposals }, null, 2));
  } finally {
    db.close();
  }
} finally {
  rmSync(folder, { recursive: true, force: true });
}
