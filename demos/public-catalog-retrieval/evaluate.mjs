import { closeSync, fstatSync, lstatSync, openSync, readFileSync, unlinkSync, writeFileSync } from 'node:fs';
import { performance } from 'node:perf_hooks';
import { pathToFileURL } from 'node:url';
import { isDeepStrictEqual } from 'node:util';
import { Bm25Index, calibrate, f03Retriever, sha256, summarize, validateLabels, validatePassages } from './retrieval.mjs';

const file = name => new URL(name, import.meta.url);
const encode = value => JSON.stringify(value, null, 2) + '\n';

function loadJson(name) {
  const bytes = readFileSync(file(name));
  return { data: JSON.parse(bytes), hash: sha256(bytes) };
}

function fitDevelopment() {
  const protocol = loadJson('protocol.json');
  const corpus = loadJson('inputs/usgs/corpus.json');
  const labels = loadJson('inputs/usgs/development-labels.json');
  const index = new Bm25Index(corpus.data.passages);
  try {
    validateLabels(labels.data, index.byId);
    return {
      version: 1, protocol_sha256: protocol.hash, corpus_sha256: corpus.hash, development_sha256: labels.hash,
      development_questions: labels.data.length, ...calibrate(index, labels.data, protocol.data.threshold.candidates),
    };
  } finally {
    index.close();
  }
}

export function checkSplit(development, evaluation) {
  const ids = new Set(development.map(label => label.id));
  const questions = new Set(development.map(label => label.question.trim().toLowerCase()));
  for (const label of evaluation) {
    if (ids.has(label.id) || questions.has(label.question.trim().toLowerCase())) {
      throw new Error(`Development/evaluation overlap: ${label.id}`);
    }
  }
}

export function runPanel(passages, labels, threshold, defaultPublisher) {
  const byId = validatePassages(passages);
  validateLabels(labels, byId);
  const sources = new Set(passages.map(p => p.source));
  if (!defaultPublisher) {
    for (const label of labels) {
      if (!sources.has(label.publisher) || label.gold_ids.some(id => byId.get(id).source !== label.publisher)) {
        throw new Error(`Publisher label does not match the corpus evidence: ${label.id}`);
      }
    }
  }
  const startIndex = performance.now();
  const f03 = f03Retriever(passages);
  const bm25 = new Bm25Index(passages);
  const timings = { initialization_ms: performance.now() - startIndex, queries: [] };
  try {
    const cases = labels.map(label => {
      const publisher = label.publisher ?? defaultPublisher;
      if (typeof publisher !== 'string' || !publisher) throw new Error(`Missing publisher label: ${label.id}`);
      const t0 = performance.now();
      const lexical = f03(label.question);
      const t1 = performance.now();
      const ranked = bm25.decide(bm25.rank(label.question), threshold);
      const t2 = performance.now();
      timings.queries.push({ id: label.id, f03_ms: t1 - t0, bm25_ms: t2 - t1 });
      return {
        id: label.id, question: label.question, publisher, answerable: label.answerable, gold_ids: label.gold_ids,
        methods: { f03: lexical, bm25: ranked },
      };
    });
    const summarizeBoth = rows => ({ f03: summarize(rows, 'f03', byId), bm25: summarize(rows, 'bm25', byId) });
    const publishers = [...new Set(cases.map(row => row.publisher))].sort();
    return { cases, metrics: summarizeBoth(cases),
      by_publisher: Object.fromEntries(publishers.map(p => [p, summarizeBoth(cases.filter(row => row.publisher === p))])),
      timings };
  } finally {
    bm25.close();
  }
}

function evaluateLocked(calibration, reversePassages = false) {
  const saved = loadJson('calibration.json').data;
  if (!isDeepStrictEqual(saved, calibration)) throw new Error('Development calibration differs from its committed lock');
  const previousQuestions = [...loadJson('inputs/usgs/development-labels.json').data];
  const timing = { node: process.version, sqlite: process.versions.sqlite, sqlite_fts5: true,
    external_calls: 0, panels: {} };
  const scorecard = {
    version: 1, protocol_sha256: calibration.protocol_sha256, development_sha256: calibration.development_sha256,
    bm25_threshold: calibration.threshold, calibration, external_calls: 0, panels: {},
  };
  for (const panel of ['usgs', 'records']) {
    const corpus = loadJson(`inputs/${panel}/corpus.json`);
    const labels = loadJson(`inputs/${panel}/evaluation-labels.json`);
    checkSplit(previousQuestions, labels.data);
    previousQuestions.push(...labels.data);
    const passages = reversePassages ? [...corpus.data.passages].reverse() : corpus.data.passages;
    const { timings, ...results } = runPanel(passages, labels.data, calibration.threshold, panel === 'usgs' ? 'usgs' : null);
    scorecard.panels[panel] = { corpus_sha256: corpus.hash, evaluation_sha256: labels.hash, ...results };
    timing.panels[panel] = timings;
  }
  return { scorecard, timing };
}

export function checkScorecard(actual, recorded) {
  if (!isDeepStrictEqual(actual, recorded)) throw new Error('Recomputed scorecard differs from the committed first run');
}

// Open every new destination exclusively before writing any part of the receipt.
export function writeNewFiles(files) {
  const opened = [];
  try {
    for (const [destination, value] of files) {
      opened.push({ destination, fd: openSync(destination, 'wx'), value });
    }
    for (const entry of opened) writeFileSync(entry.fd, entry.value);
  } catch (error) {
    const cleanupErrors = [];
    for (const { destination, fd } of opened) {
      try {
        // Keep the descriptor open so the original file's identity cannot be reused.
        const original = fstatSync(fd, { bigint: true });
        const current = lstatSync(destination, { bigint: true });
        if (current.dev === original.dev && current.ino === original.ino) unlinkSync(destination);
      } catch (cleanupError) {
        if (cleanupError.code !== 'ENOENT') cleanupErrors.push(cleanupError);
      } finally {
        try {
          closeSync(fd);
        } catch (closeError) {
          cleanupErrors.push(closeError);
        }
      }
    }
    if (cleanupErrors.length) {
      throw new AggregateError([error, ...cleanupErrors], 'Receipt publication and rollback failed');
    }
    throw error;
  }
  for (const entry of opened) closeSync(entry.fd);
}

function main(args) {
  const [mode, ...extra] = args;
  if (!['--fit', '--lock', '--record', '--verify'].includes(mode) ||
      !(extra.length === 0 || (['--record', '--verify'].includes(mode) && extra.length === 2 && extra[0] === '--timings'))) {
    throw new Error('Use --fit, --lock, --record or --verify. With --record or --verify, --timings PATH writes a new timing receipt.');
  }
  const calibration = fitDevelopment();
  if (mode === '--fit' || mode === '--lock') {
    if (mode === '--lock') writeFileSync(file('calibration.json'), encode(calibration), { flag: 'wx' });
    console.log(encode(calibration));
    return;
  }
  const { scorecard, timing } = evaluateLocked(calibration);
  if (mode === '--verify') {
    checkScorecard(scorecard, loadJson('scorecard.json').data);
    checkScorecard(evaluateLocked(calibration, true).scorecard, scorecard);
  }
  const files = [];
  if (mode === '--record') files.push([file('scorecard.json'), encode(scorecard)]);
  if (extra.length) files.push([extra[1], encode(timing)]);
  writeNewFiles(files);
  for (const [name, panel] of Object.entries(scorecard.panels)) {
    const elapsed = timing.panels[name].queries.reduce((totals, q) => [totals[0] + q.f03_ms, totals[1] + q.bm25_ms], [0, 0]);
    console.log(`${name}: ${panel.cases.length} questions, F03 ${elapsed[0].toFixed(3)} ms and BM25 ${elapsed[1].toFixed(3)} ms total query time`);
    console.log(JSON.stringify(panel.metrics));
  }
  console.log(`SQLite ${timing.sqlite}, FTS5 active, zero provider calls. Scorecard ${mode === '--record' ? 'recorded' : 'verified'}.`);
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) main(process.argv.slice(2));
