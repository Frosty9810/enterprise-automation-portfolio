import assert from 'node:assert/strict';
import { existsSync, mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { checkScorecard, checkSplit, runPanel, writeNewFiles } from './evaluate.mjs';
import { Bm25Index, calibrate, f03Retriever, sha256, summarize, validateLabels, validatePassages } from './retrieval.mjs';

function passage(id, title, text) {
  return { id, title, text, source: 'fixture', url: 'https://example.test/' + id, sha256: sha256(text) };
}
const a = passage('a', 'alpha', 'The shared sample records amber and red.');
const b = passage('b', 'beta', 'The shared sample records amber and red.');
const c = passage('c', 'gamma', 'The eastern field is blue.');
const docs = [a, b, c];
const byId = validatePassages(docs);
const label = (id, question, gold_ids) => ({ id, question, answerable: gold_ids.length > 0, gold_ids });
const abstain = ranks => ({ status: 'abstain', citation: null, ranked_ids: ranks });
const answer = (p, ranks) => ({
  status: 'answer', citation: { id: p.id, quote: p.text, url: p.url, sha256: p.sha256 }, ranked_ids: ranks,
});

test('default F03 gives exact evidence and distinguishes its JSON hash from the source hash', () => {
  const lookup = f03Retriever(docs);
  const result = lookup('What is alpha?');
  assert.equal(result.citation.id, a.id);
  assert.equal(result.citation.quote, a.text);
  assert.equal(result.citation.f03_evidence_sha256, sha256(JSON.stringify(a.text)));
  assert.notEqual(result.citation.f03_evidence_sha256, result.citation.sha256);
  assert.deepEqual(lookup('alpha or beta'), abstain(null));
});

test('FTS literal token handling, tie order and cutoff preserve raw candidates', () => {
  const index = new Bm25Index(docs);
  try {
    const rows = index.rank('("AMBER") amber *?');
    assert.deepEqual(rows.map(r => r.id), ['a', 'b']);
    assert.ok(rows[0].relevance > 0);
    assert.equal(rows[0].relevance, rows[1].relevance);
    assert.deepEqual(index.decide(rows, rows[0].relevance).citation.id, 'a');
    assert.deepEqual(index.decide(rows, rows[0].relevance + 1), abstain(['a', 'b']));
    assert.deepEqual(index.rank('!@#$'), []);
    assert.deepEqual(index.rank('unrepresented'), []);
  } finally { index.close(); }
});

test('hand-calculated metrics distinguish a gold identity, a supported excerpt and a false answer', () => {
  const rows = [
    { ...label('q1', 'record', ['a', 'b']), methods: { bm25: answer(a, ['a', 'c']) } },
    { ...label('q2', 'different', ['c']), methods: { bm25: answer(b, ['b', 'c']) } },
    { ...label('q3', 'missing', ['a']), methods: { bm25: abstain([]) } },
    { ...label('q4', 'unsupported', []), methods: { bm25: answer(c, ['c']) } },
  ];
  const metrics = summarize(rows, 'bm25', byId);
  assert.equal(metrics.top1_hits, 1);
  assert.equal(metrics.supported_citations, 1);
  assert.equal(metrics.answers, 3);
  assert.equal(metrics.false_answers, 1);
  assert.equal(metrics.citation_precision, 1 / 3);
  assert.equal(metrics.macro_recall_at_3, (0.5 + 1 + 0) / 3);
  for (const index of [0, 3]) {
    for (const field of ['quote', 'sha256', 'url', 'id']) {
      const forged = structuredClone(rows);
      forged[index].methods.bm25.citation[field] = 'altered';
      assert.throws(() => summarize(forged, 'bm25', byId), /Citation integrity failure/);
    }
  }
  const repeated = structuredClone(rows);
  repeated[0].methods.bm25.ranked_ids = ['a', 'a'];
  assert.throws(() => summarize(repeated, 'bm25', byId), /Invalid BM25 candidate/);
});

test('undefined denominators are null, including macro recall without answerable cases', () => {
  const result = summarize([{ ...label('q', 'unknown', []), methods: { bm25: abstain([]) } }], 'bm25', byId);
  assert.equal(result.first_citation_hit_rate, null);
  assert.equal(result.citation_precision, null);
  assert.equal(result.macro_recall_at_3, null);
  assert.equal(result.unsupported_answer_rate, 0);
});

test('changed text, duplicate passage and stale, duplicate or overlapping labels are rejected', () => {
  assert.throws(() => validatePassages([{ ...a, text: 'edited' }]), /digest mismatch/);
  assert.throws(() => validatePassages([a, a]), /Duplicate passage/);
  const original = label('q', 'question', ['a']);
  assert.throws(() => validateLabels([original, original], byId), /overlapping question ID/);
  assert.throws(() => validateLabels([label('q', 'question', ['other'])], byId), /Unknown gold/);
  assert.throws(() => validateLabels([{ ...original, answerable: false }], byId), /Invalid gold/);
  assert.throws(() => checkSplit([original], [{ ...original, question: 'new?' }]), /overlap/);
  assert.throws(() => checkSplit([original], [{ ...original, id: 'new', question: ' QUESTION ' }]), /overlap/);
});

test('calibration selects the strictest equally good cutoff on development cases', () => {
  const index = new Bm25Index(docs);
  try {
    const result = calibrate(index, [label('p', 'nonexistent', ['a']), label('n', 'absent', [])], [0, 1, 8]);
    assert.equal(result.threshold, 8);
    assert.equal(result.trials.length, 3);
    assert.throws(() => calibrate(index, [label('p', 'alpha', ['a'])], [0]), /both development classes/);
  } finally { index.close(); }
});

test('both methods return identical per-case evidence and metrics after reversing passage order', () => {
  const labels = [label('p', 'amber', ['a', 'b']), label('n', 'unknown', [])];
  const { timings: firstTiming, ...first } = runPanel(docs, labels, 0, 'synthetic');
  const { timings: secondTiming, ...second } = runPanel([...docs].reverse(), labels, 0, 'synthetic');
  assert.equal(firstTiming.queries.length, 2);
  assert.equal(secondTiming.queries.length, 2);
  checkScorecard(first, second);
  assert.deepEqual(first.by_publisher.synthetic, first.metrics);
  const changed = structuredClone(first);
  changed.cases[0].methods.bm25.ranked_ids.reverse();
  assert.throws(() => checkScorecard(changed, first), /differs/);
});

test('transfer publisher must exist and every accepted citation label must belong to it', () => {
  const mixed = [a, { ...b, source: 'other' }];
  const right = { ...label('p', 'alpha', ['a']), publisher: 'fixture' };
  assert.equal(runPanel(mixed, [right], 0, null).by_publisher.fixture.f03.top1_hits, 1);
  assert.throws(() => runPanel(mixed, [{ ...right, gold_ids: ['a', 'b'] }], 0, null), /Publisher label/);
  assert.throws(() => runPanel(mixed, [{ ...label('n', 'no evidence', []), publisher: 'absent' }], 0, null), /Publisher label/);
});

test('an occupied timing path preserves existing evidence and leaves no partial scorecard', t => {
  const dir = mkdtempSync(join(tmpdir(), 'catalog-receipts-'));
  t.after(() => rmSync(dir, { recursive: true }));
  const scorecard = join(dir, 'scorecard.json');
  const timing = join(dir, 'times.json');
  writeFileSync(timing, 'old timing');
  assert.throws(() => writeNewFiles([[scorecard, 'score'], [timing, 'new timing']]), /EEXIST/);
  assert.equal(existsSync(scorecard), false);
  assert.equal(readFileSync(timing, 'utf8'), 'old timing');
});

test('receipt rollback preserves a replacement and removes other owned outputs', t => {
  const dir = mkdtempSync(join(tmpdir(), 'catalog-receipts-'));
  t.after(() => rmSync(dir, { recursive: true }));
  const scorecard = join(dir, 'scorecard.json');
  const extra = join(dir, 'extra.json');
  const timing = join(dir, 'times.json');
  writeFileSync(timing, 'old timing');

  function* destinations() {
    yield [scorecard, 'score'];
    yield [extra, 'extra'];
    renameSync(scorecard, join(dir, 'moved.json'));
    writeFileSync(scorecard, 'replacement');
    yield [timing, 'new timing'];
  }

  assert.throws(() => writeNewFiles(destinations()), { code: 'EEXIST' });
  assert.equal(readFileSync(scorecard, 'utf8'), 'replacement');
  assert.equal(readFileSync(timing, 'utf8'), 'old timing');
  assert.equal(existsSync(extra), false);
});
