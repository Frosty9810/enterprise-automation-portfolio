import { DatabaseSync } from 'node:sqlite';
import { pathToFileURL } from 'node:url';
import { verifyReliabilityReceipt } from './ops-receipt-integrity.mjs';

const usage = 'Usage: node demo-lab/inspect-ops-receipt.mjs --database <existing lab SQLite file> --receipt <64 lowercase hex characters>';
const receiptPattern = /^[a-f0-9]{64}$/u;

export function parseInspectionArgs(args) {
  if (args.length === 1 && args[0] === '--help') return { help: true };
  const options = {};
  for (let index = 0; index < args.length; index += 2) {
    const flag = args[index], value = args[index + 1];
    if (!['--database', '--receipt'].includes(flag) || Object.hasOwn(options, flag) ||
        typeof value !== 'string' || !value.trim() || value.startsWith('--')) throw Error(usage);
    options[flag] = value;
  }
  if (!options['--database'] || !receiptPattern.test(options['--receipt'] ?? '')) throw Error(usage);
  return { database: options['--database'], receiptId: options['--receipt'] };
}

export function inspectStoredReceipt(database, receiptId) {
  // Validate before opening anything; readOnly prevents accidental creation or
  // receipt/effect writes. Do not initialize a desk or execute recovery here.
  if (typeof database !== 'string' || !database.trim() || typeof receiptId !== 'string' || !receiptPattern.test(receiptId)) throw Error(usage);
  let db;
  try {
    db = new DatabaseSync(database, { readOnly: true });
    return {
      format: 'portfolio-reliability-integrity/v1',
      mode: 'read_only',
      ...verifyReliabilityReceipt(db, receiptId),
      scope: 'Internal consistency of one saved local receipt, history and effect. Not completion, current source attestation, operator authentication or provider delivery. No recovery action performed.',
    };
  } catch (error) {
    if (error.message === 'Unknown local reliability receipt.')
      throw Error('No matching local reliability receipt was found.');
    // Keep database paths, driver details and saved contact data out of output.
    throw Error('Cannot verify this existing database. Supply a readable lab SQLite file with the local reliability schema.');
  } finally {
    if (db?.isOpen) db.close();
  }
}

export function main(args = process.argv.slice(2)) {
  try {
    const options = parseInspectionArgs(args);
    if (options.help) { console.log(usage); return 0; }
    const report = inspectStoredReceipt(options.database, options.receiptId);
    console.log(JSON.stringify(report, null, 2));
    return report.valid ? 0 : 1;
  } catch (error) {
    console.error(error.message);
    return 2;
  }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) process.exitCode = main();
