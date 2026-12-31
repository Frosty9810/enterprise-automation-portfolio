import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { pathToFileURL } from 'node:url';

const inputs = ['baseline.mjs', 'candidate.mjs', 'acceptance.mjs'];
const unusualPaths = [['apostrophe, space and URL characters', "checkout-marker's # percent%"]];
if (process.platform !== 'win32') {
  unusualPaths.push(['a literal tab', 'checkout-marker\tseparator'],
                    ['both quote types', `checkout-marker's "quoted" directory`],
                    ['a line break', 'checkout-marker\nseparator']);
}

for (const [description, path] of unusualPaths) {
  test('the real repair receipt preserves relative diagnostics from a checkout containing ' + description, async t => {
    const root = mkdtempSync(join(tmpdir(), 'repair-receipt-'));
    t.after(() => rmSync(root, { recursive: true, force: true }));
    const lab = join(root, path);
    mkdirSync(join(lab, 'repair-example'), { recursive: true });
    for (const file of ['verify-repair.mjs', 'repair-tap.mjs', ...inputs.map(name => 'repair-example/' + name)]) {
      copyFileSync(new URL(file, import.meta.url), join(lab, file));
    }

    const env = { ...process.env };
    delete env.NODE_TEST_CONTEXT; // Run the same standalone CLI an operator would.
    const run = spawnSync(process.execPath, ['verify-repair.mjs'], { cwd: lab, env, encoding: 'utf8', timeout: 15000 });
    assert.equal(run.status, 0, run.error?.message ?? run.stderr + run.stdout);
    const { default: evidence } = await import(pathToFileURL(join(lab, 'repair-evidence.mjs')).href);
    assert.equal(evidence.verified, true);
    assert.deepEqual(evidence.runs.map(row => row.exitCode), [1, 0]);
    for (const file of inputs) {
      const bytes = readFileSync(join(lab, 'repair-example', file));
      assert.equal(evidence.sourceHashes[file], createHash('sha256').update(bytes).digest('hex'));
      assert.equal(evidence.sources[file], bytes.toString('utf8'));
    }

    const [baseline, candidate] = evidence.runs.map(row => row.output);
    assert.match(baseline, /not ok 1 - duplicate event deducts stock once/);
    assert.match(baseline, /# pass 2\b/);
    assert.match(baseline, /# fail 3\b/);
    assert.match(candidate, /# pass 5\b/);
    assert.match(candidate, /# fail 0\b/);
    const locations = baseline.match(/^ +location: .*$/gm) ?? [];
    assert.equal(locations.length, 3);
    for (const location of locations) assert.match(location, /^ +location: '\.\/acceptance\.mjs:\d+:\d+'$/);
    assert.match(baseline, /\(\.\/acceptance\.mjs:\d+:\d+\)/);
    assert.doesNotMatch(baseline + candidate, /checkout-marker/);
  });
}
