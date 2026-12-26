// Dedicated RevenueOS database for one synthetic invoice. Resume by intent ID.
import { DatabaseSync } from 'node:sqlite';
import { salesforceDesk } from '../salesforce-core.mjs';

const [path, action, id, reviewer] = process.argv.slice(2);
const db = new DatabaseSync(path);
const desk = salesforceDesk(db);
function receive() {
  if (action === 'prepare') {
    const run = desk.start();
    return desk.submit(run.runId, desk.event(run.runId, '500000000000001'));
  }
  const intent = db.prepare('SELECT run FROM sf_intents WHERE id=?').get(id);
  const current = desk.state(intent.run).receipts.find(item => item.receiptId === id);
  if (action === 'inspect') return current;
  if (action === 'change') return desk.simulateChange(intent.run, current.recordId);
  if (action === 'reconcile') return desk.reconcile(id);
  if (!['success', 'timeout_after'].includes(action)) throw Error('Unknown command');
  // A previous process may have stopped after RevenueOS committed.
  if (['completed', 'uncertain'].includes(current.status)) return current;
  desk.review(id, reviewer);
  return desk.execute(id, action);
}
try {
  console.log(JSON.stringify(receive()));
} finally {
  db.close();
}
