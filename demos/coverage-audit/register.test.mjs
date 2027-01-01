import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { areas, loadRegister, root, states, validate } from './register.mjs';

const find = (register, id) => register.capabilities.find(row => row.id === id);

test('the all-zero Git object ID cannot identify a baseline', () => {
  const register = loadRegister();
  register.baseline.revision = '0'.repeat(40);
  assert.throws(() => validate(register), /Invalid register baseline/u);
});

test('the all-zero Git object ID cannot identify a pending revision', () => {
  const register = loadRegister();
  register.pendingPrs[0].revision = '0'.repeat(40);
  assert.throws(() => validate(register), /Invalid or duplicate pending PR/u);
});

test('pending evidence distinguishes PR and path, and rejects repeated pairs within one capability', () => {
  const register = loadRegister();
  const row = find(register, 'fastapi');
  const first = row.pending[0];
  const otherPr = register.pendingPrs.find(candidate => candidate.pr !== first.pr).pr;
  row.pending = [first, { pr: first.pr, path: 'other/example.md' }, { pr: otherPr, path: first.path }];
  assert.doesNotThrow(() => validate(register));
  row.pending.push({ pr: first.pr, path: first.path });
  assert.throws(() => validate(register), /Duplicate pending evidence/u);
});

test('the checked-in register resolves the local evidence and covers each area and maturity', () => {
  const register = loadRegister();
  const checks = validate(register);
  assert.deepEqual(new Set(register.capabilities.map(row => row.area)), new Set(areas));
  assert.deepEqual(new Set(register.capabilities.map(row => row.state)), new Set(states));
  assert.equal(checks.get('billing-recovery').receipt, 'reports/billing-recovery.json');
  assert.equal(checks.get('billing-http').receipt, undefined);
  assert.equal(checks.has('power-bi'), false);
  assert.equal(checks.has('fastapi'), false);
});

test('rejects missing, escaping, unknown catalog and unrelated evidence links', () => {
  const register = loadRegister();
  const row = find(register, 'gtm');
  row.artifacts = ['demo-lab/missing.mjs'];
  assert.throws(() => validate(register), /Missing repository file/u);
  row.artifacts = ['../gtm-agent.mjs'];
  assert.throws(() => validate(register), /Invalid repository path/u);
  row.artifacts = ['demo-lab/crm-handoff-funnel.mjs'];
  assert.throws(() => validate(register), /Test does not reference/u);
  row.project = 'missing-project';
  assert.throws(() => validate(register), /Unknown catalog project/u);
});

test('rejects promotion from design, source and pending PRs without matching local proof', () => {
  const register = loadRegister();
  const design = find(register, 'power-bi');
  const original = structuredClone(design);
  design.state = 'local-runnable';
  design.check = { kind: 'billing-smoke' };
  assert.throws(() => validate(register), /Documentation cannot support implementation/u);
  Object.assign(design, original);
  delete design.check;

  const ddl = find(register, 'postgres');
  ddl.state = 'local-runnable';
  assert.throws(() => validate(register), /Executable check requirement contradicts maturity/u);
  ddl.state = 'source-only';
  const pending = find(register, 'fastapi');
  pending.state = 'local-runnable';
  assert.throws(() => validate(register), /Artifact requirement contradicts maturity/u);
});

for (const [label, createReadme, error] of [
  ['missing', false, /Missing repository file/u],
  ['README-only', true, /Documentation cannot support implementation maturity/u],
]) {
  test(`rejects a local-runnable promotion backed by ${label} evidence`, t => {
    const repo = mkdtempSync(join(tmpdir(), 'coverage-promotion-'));
    t.after(() => rmSync(repo, { recursive: true, force: true }));
    const register = loadRegister();
    const pending = find(register, 'fastapi');
    register.capabilities = [pending];
    for (const path of register.sources) {
      mkdirSync(dirname(join(repo, path)), { recursive: true });
      copyFileSync(join(root, path), join(repo, path));
    }
    const path = 'example/README.md';
    if (createReadme) {
      mkdirSync(dirname(join(repo, path)), { recursive: true });
      writeFileSync(join(repo, path), '# Synthetic-only documentation fixture\n');
    }
    pending.state = 'local-runnable';
    pending.artifacts = [path];
    assert.throws(() => validate(register, repo), error);
  });
}

test('rejects unsupported live and simulator claims', () => {
  const register = loadRegister();
  const row = find(register, 'gtm');
  row.state = 'production-ready';
  assert.throws(() => validate(register), /Unknown area or maturity/u);
  row.state = 'simulator-validated';
  assert.throws(() => validate(register), /Simulator claims require a scoped receipt/u);
});

test('rejects a billing receipt after a bound source changes', t => {
  const repo = mkdtempSync(join(tmpdir(), 'coverage-register-'));
  t.after(() => rmSync(repo, { recursive: true, force: true }));
  const register = loadRegister();
  register.capabilities = [find(register, 'billing-recovery')];
  const receipt = 'reports/billing-recovery.json';
  const result = JSON.parse(readFileSync(join(root, receipt), 'utf8'));
  for (const path of [...register.sources, receipt, ...Object.keys(result.sha256), 'demo-lab/billing/README.md']) {
    mkdirSync(dirname(join(repo, path)), { recursive: true });
    copyFileSync(join(root, path), join(repo, path));
  }
  validate(register, repo);
  writeFileSync(join(repo, 'demo-lab/billing/receiver.mjs'), '// changed\n');
  assert.throws(() => validate(register, repo), /Stale billing receipt input/u);
});

test('a passing flag cannot substitute for Salesforce reconciliation evidence', t => {
  const repo = mkdtempSync(join(tmpdir(), 'coverage-salesforce-'));
  t.after(() => rmSync(repo, { recursive: true, force: true }));
  const register = loadRegister();
  register.capabilities = [find(register, 'salesforce-revenueos')];
  const receipt = 'reports/salesforce-local-acceptance.json';
  for (const path of [...register.sources, receipt, 'demo-lab/salesforce-core.mjs',
    'demo-lab/run-salesforce.mjs', 'demo-lab/SALESFORCE-REVENUEOPS.md']) {
    mkdirSync(dirname(join(repo, path)), { recursive: true });
    copyFileSync(join(root, path), join(repo, path));
  }
  validate(register, repo);
  const result = JSON.parse(readFileSync(join(repo, receipt), 'utf8'));
  result.restartReceipt.localEffects = 2;
  writeFileSync(join(repo, receipt), JSON.stringify(result));
  assert.throws(() => validate(register, repo), /Invalid or stale Salesforce simulator receipt/u);
});

test('CLI runs outside the checkout and labels open-PR links separately', () => {
  const path = fileURLToPath(new URL('./report.mjs', import.meta.url));
  const output = execFileSync(process.execPath, [path], { cwd: tmpdir(), encoding: 'utf8' });
  assert.match(output, /\[demo-lab\/billing\/smoke\.py\]\(\.\/demo-lab\/billing\/smoke\.py\)/u);
  assert.match(output, /\(\.\/14%20SaaS\//u);
  const { revision } = loadRegister().pendingPrs.find(pr => pr.pr === 72);
  assert.ok(output.includes(`Pending (excluded from maturity): [#72: demos/fastapi/README.md](https://github.com/Frosty9810/enterprise-automation-portfolio/blob/${revision}/demos/fastapi/README.md)`));
});
