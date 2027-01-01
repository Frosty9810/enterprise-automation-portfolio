import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { Bm25Index, f03Retriever, sha256 } from '../retrieval.mjs';
import { buildPassages, runBaselines } from './baselines.mjs';

function fixture(t) {
  const dir = mkdtempSync(join(tmpdir(), 'field-review-lexical-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  mkdirSync(join(dir, 'native'));
  const observed = '2025-01-10T14:00:00Z';
  const release = { release_id: 'synthetic', index: [], native_sources: {} };
  function add(publisher, name, url, body, rows) {
    writeFileSync(join(dir, 'native', name), body);
    release.native_sources[name] = { url, bytes: Buffer.byteLength(body), sha256: sha256(body), observed_utc: observed };
    for (const row of rows) {
      release.index.push({ source: name, publisher, observation_utc: observed, ...row });
    }
  }
  add('census', 'states.txt', 'https://example.invalid/states',
    'STATE|STUSAB|STATE_NAME|STATENS\n08|EF|East Foothills|00000321\n09|ZZ|Unselected|00000456\n',
    [{ id: 'c.08', locator: 'STATE=08', identity: { state_fips: '08' } }]);
  add('worldbank', 'economy.json', 'https://example.invalid/directory', JSON.stringify([{}, [{
    id: 'TST', name: 'Meridian', region: { id: 'X', value: 'Test district' }, latitude: '',
  }]]), [{ id: 'w.TST', locator: '/1/0', identity: { economy_id: 'TST' } }]);
  add('noaa', 'station.json', 'https://example.invalid/months?station=0010&product=monthly_mean&datum=STND&units=metric',
    JSON.stringify({ metadata: { id: '0010', name: 'Test station', lat: '30.0' },
      data: [{ year: '2011', month: '8', MHHW: '1.230', HWI: '' }, { year: '2011', month: '9', MHHW: '9.999' }] }),
    [{ id: 'n.0010.2011-08', locator: '/data/0', identity: { station_id: '0010', year_month: '2011-08' },
      product: 'monthly_mean', datum: 'STND', query_units: 'metric', height_unit: 'm' }]);
  writeFileSync(join(dir, 'release.json'), JSON.stringify(release));
  return dir;
}

test('projects only listed native rows and preserves text precision, scope and citation identity', t => {
  const dir = fixture(t);
  const { passages } = buildPassages(dir);
  assert.equal(passages.length, 3);
  assert.match(passages[0].text, /FIPS code 08, postal abbreviation EF, and GNIS identifier 00000321/);
  assert.match(passages[1].text, /"latitude":""/);
  assert.match(passages[2].text, /"MHHW":"1\.230"/);
  assert.deepEqual(passages[2].provenance.identity, { station_id: '0010', year_month: '2011-08' });
  assert.doesNotMatch(JSON.stringify(passages), /Unselected|9\.999|30\.0/);
});

test('mismatching native bytes or an index pointing to the wrong month fail before retrieval', t => {
  const dir = fixture(t);
  const file = join(dir, 'release.json');
  const release = JSON.parse(readFileSync(file));
  release.index[2].locator = '/data/1';
  writeFileSync(file, JSON.stringify(release));
  assert.throws(() => buildPassages(dir), /NOAA identity mismatch/);
  writeFileSync(join(dir, 'native', 'states.txt'), 'changed');
  assert.throws(() => buildPassages(dir), /Native capture differs/);
});

test('decisions, raw candidate IDs and abstentions match unmodified retrievers on question text', t => {
  const corpus = buildPassages(fixture(t));
  const requests = ['Meridian', 'postal abbreviation', 'unknownword'].map((question, i) => ({
    id: String(i), question, publisher: 'different', operator: { requested_field: 'Meridian' },
  }));
  const result = runBaselines(corpus, requests);
  const f03 = f03Retriever(corpus.passages);
  const bm25 = new Bm25Index(corpus.passages);
  try {
    for (const row of result.cases) {
      const methods = { f03: f03(row.question), bm25: bm25.decide(bm25.rank(row.question), 8) };
      for (const [method, expected] of Object.entries(methods)) {
        if (expected.citation) {
          const cited = corpus.passages.find(p => p.id === expected.citation.id);
          expected.citation = { ...expected.citation, ...cited.provenance };
        }
        assert.deepEqual(row.methods[method], expected);
      }
    }
    assert.equal(result.cases[0].methods.f03.citation.id, 'w.TST');
    assert.equal(result.cases[0].methods.f03.ranked_ids, null);
    assert.deepEqual(result.cases[1].methods.bm25.ranked_ids, ['c.08']);
    assert.equal(result.cases[1].methods.bm25.status, 'abstain');
    assert.deepEqual(result.cases[2].methods.bm25.ranked_ids, []);
    assert.deepEqual(result, runBaselines({ ...corpus, passages: [...corpus.passages].reverse() }, requests));
  } finally {
    bm25.close();
  }
});

test('an above-cutoff result cites the row and never invents an extracted field', () => {
  const passages = Array.from({ length: 12 }, (_, i) => {
    const id = 'r' + i;
    const text = i === 0 ? 'walnut willow ash heather juniper cedar' : 'different tree in the sample';
    return { id, title: id, text, sha256: sha256(text), source: 'synthetic', url: 'https://example.invalid/',
      provenance: { source: 'trees.json', locator: '/' + i, identity: { tree: id }, publisher: 'synthetic' } };
  });
  const { cases } = runBaselines({ release_id: 'synthetic', passages }, [
    { id: 'test', publisher: 'synthetic', question: passages[0].text },
  ]);
  const bm25 = cases[0].methods.bm25;
  assert.equal(bm25.status, 'answer');
  assert.equal(bm25.citation.id, 'r0');
  assert.equal(bm25.citation.quote, passages[0].text);
  assert.deepEqual(bm25.citation.identity, { tree: 'r0' });
  assert.deepEqual(Object.keys(bm25).sort(), ['citation', 'ranked_ids', 'status']);
});
