import { readFileSync } from 'node:fs';
import { basename, join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { isDeepStrictEqual } from 'node:util';
import { Bm25Index, f03Retriever, sha256, validatePassages } from '../retrieval.mjs';

const calibration = JSON.parse(readFileSync(new URL('../calibration.json', import.meta.url)));

function readJson(path) {
  return JSON.parse(readFileSync(path, 'utf8'));
}

function check(value, message) {
  if (!value) throw new Error(message);
}

function parseStateTable(bytes) {
  const [header, ...lines] = bytes.toString('utf8').trimEnd().split(/\r?\n/);
  check(header === 'STATE|STUSAB|STATE_NAME|STATENS', 'Unrecognized Census header');
  const keys = header.split('|');
  const states = new Map();
  for (const line of lines) {
    const fields = line.split('|');
    check(fields.length === keys.length && !states.has(fields[0]), 'Invalid or duplicate Census row');
    states.set(fields[0], Object.fromEntries(keys.map((key, i) => [key, fields[i]])));
  }
  return states;
}

// Index a single named release row per card. The native filenames, source hashes
// and observation times accompany citations but are not search terms.
function project(entry, source, meta) {
  if (entry.publisher === 'census') {
    const code = entry.identity.state_fips;
    const row = source.get(code);
    check(row && entry.locator === 'STATE=' + row.STATE, 'Census locator or identity mismatch');
    check(isDeepStrictEqual(entry.identity, { state_fips: row.STATE }), 'Census identity mismatch');
    // Same record-card template as inputs/records/verify.py.
    return {
      title: row.STATE_NAME,
      text: `The Census state or state-equivalent record for ${row.STATE_NAME} has FIPS code ${row.STATE}, postal abbreviation ${row.STUSAB}, and GNIS identifier ${row.STATENS}.`,
    };
  }
  if (entry.publisher === 'worldbank') {
    check(entry.locator === '/1/0', 'Unrecognized World Bank locator');
    const record = source[1][0];
    check(isDeepStrictEqual(entry.identity, { economy_id: record.id }), 'World Bank identity mismatch');
    return { title: record.name, text: 'World Bank economy directory record ' + JSON.stringify(record) };
  }
  check(entry.publisher === 'noaa', 'Unrecognized publisher');
  const rowIndex = /^\/data\/(0|[1-9][0-9]*)$/.exec(entry.locator);
  check(rowIndex, 'Unrecognized NOAA locator');
  const record = source.data[Number(rowIndex[1])];
  check(record, 'Missing NOAA observation');
  const station = { id: source.metadata.id, name: source.metadata.name };
  const month = record.year + '-' + record.month.padStart(2, '0');
  check(isDeepStrictEqual(entry.identity, { station_id: station.id, year_month: month }), 'NOAA identity mismatch');
  const query = new URL(meta.url).searchParams;
  check(query.get('station') === station.id && query.get('product') === entry.product &&
    query.get('datum') === entry.datum && query.get('units') === entry.query_units,
  'NOAA native query mismatch');
  const context = { station, product: entry.product, datum: entry.datum, units: entry.query_units,
    height_unit: entry.height_unit, year_month: month };
  return { title: station.name + ' ' + month,
    text: 'NOAA monthly station observation ' + JSON.stringify({ ...context, record }) };
}

export function buildPassages(directory) {
  const release = readJson(join(directory, 'release.json'));
  const native = new Map();
  const usedRows = new Set();
  const passages = release.index.map(entry => {
    const name = entry.source;
    const meta = release.native_sources[name];
    check(name === basename(name) && meta && meta.observed_utc === entry.observation_utc,
      'Missing source or inconsistent observation time');
    if (!native.has(name)) {
      const bytes = readFileSync(join(directory, 'native', name));
      check(bytes.length === meta.bytes && sha256(bytes) === meta.sha256, 'Native capture differs: ' + name);
      native.set(name, entry.publisher === 'census' ? parseStateTable(bytes) : JSON.parse(bytes));
    }
    const rowKey = JSON.stringify([name, entry.locator]);
    check(!usedRows.has(rowKey), 'Duplicate indexed row: ' + rowKey);
    usedRows.add(rowKey);
    const { title, text } = project(entry, native.get(name), meta);
    const provenance = { source: name, locator: entry.locator, identity: entry.identity, publisher: entry.publisher,
      observation_utc: entry.observation_utc, native_sha256: meta.sha256 };
    return { id: entry.id, title, text, source: entry.publisher, url: meta.url, sha256: sha256(text), provenance };
  });
  validatePassages(passages);
  return { release_id: release.release_id, passages };
}

export function runBaselines(corpus, requests) {
  const byId = validatePassages(corpus.passages);
  const f03 = f03Retriever(corpus.passages);
  const bm25 = new Bm25Index(corpus.passages);
  const addProvenance = decision => {
    if (!decision.citation) return decision;
    return { ...decision, citation: { ...decision.citation, ...byId.get(decision.citation.id).provenance } };
  };
  try {
    check(Array.isArray(requests) && requests.length, 'Expected a nonempty request array');
    const seen = new Set();
    const cases = requests.map(({ id, publisher, question }) => {
      check(typeof id === 'string' && id.trim() && !seen.has(id), 'Missing or duplicate request ID');
      check(typeof publisher === 'string' && publisher.trim(), 'Missing request publisher');
      seen.add(id);
      // The original methods both take only the unmodified question, search
      // the whole collection, and have no interface for field extraction.
      const lexical = f03(question);
      const ranked = bm25.decide(bm25.rank(question), calibration.threshold);
      return { id, publisher, question, methods: { f03: addProvenance(lexical), bm25: addProvenance(ranked) } };
    });
    const records = [...byId.keys()].sort().map(id => {
      const passage = byId.get(id);
      return { id, url: passage.url, ...passage.provenance };
    });
    return { release_id: corpus.release_id, bm25_threshold: calibration.threshold, records, cases };
  } finally {
    bm25.close();
  }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const [directory, requestFile, reverse, ...extra] = process.argv.slice(2);
  check(directory && requestFile && (!reverse || reverse === '--reverse-index') && !extra.length,
    'Usage: node baselines.mjs RELEASE_DIRECTORY REQUESTS_JSON [--reverse-index]');
  const corpus = buildPassages(directory);
  if (reverse) corpus.passages.reverse();
  console.log(JSON.stringify(runBaselines(corpus, readJson(requestFile)), null, 2));
}
