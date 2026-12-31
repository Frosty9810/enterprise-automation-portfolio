import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const root = new URL('./', import.meta.url);
const load = path => readFileSync(new URL(path, root));
const source = JSON.parse(load('SOURCE.json'));
const controls = [
  'protocol.json', 'inputs/usgs/corpus.json', 'inputs/usgs/sources.json',
  'inputs/usgs/receipt.json', 'inputs/usgs/development-labels.json',
  'inputs/usgs/evaluation-labels.json', 'inputs/usgs/snapshots/api.html',
  'inputs/usgs/snapshots/comcat.html', 'inputs/records/corpus.json',
  'inputs/records/evaluation-labels.json', 'inputs/records/expected-rows.json',
  'inputs/records/captures/capture.json', 'inputs/records/captures/census.txt',
  'inputs/records/captures/treasury.json', 'inputs/records/captures/ecb-2025-01-06.csv',
  'inputs/records/captures/ecb-2025-06-30.csv',
];

function verify(files, read) {
  assert.deepEqual(Object.keys(files).sort(), [...controls].sort(), 'incomplete input lock');
  for (const path of controls) {
    const actual = createHash('sha256').update(read(path)).digest('hex');
    assert.equal(actual, files[path], `frozen input differs: ${path}`);
  }
}

test('the public source captures, projected records, labels and protocol match the freeze', () => {
  verify(source.files, load);
});

test('removing a label from the manifest or changing its bytes is detected', () => {
  const label = 'inputs/records/evaluation-labels.json';
  const partial = { ...source.files };
  delete partial[label];
  assert.throws(() => verify(partial, load), /incomplete input lock/);
  assert.throws(() => verify(source.files, path => {
    const bytes = load(path);
    if (path === label) bytes[0] ^= 1;
    return bytes;
  }), /frozen input differs: inputs\/records\/evaluation-labels/);
});
