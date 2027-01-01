import { createHash } from 'node:crypto';
import { lstatSync, readFileSync, realpathSync } from 'node:fs';
import { isAbsolute, posix, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { portfolioInventory } from '../../demo-lab/project-inventory.mjs';

export const root = fileURLToPath(new URL('../../', import.meta.url));
export const areas = ['CRM', 'Backend', 'Applied AI', 'Data Engineering', 'BI', 'QA', 'Cloud', 'Operational Handover'];
export const states = ['local-runnable', 'simulator-validated', 'source-only', 'design', 'uncovered'];
export const loadRegister = () => JSON.parse(readFileSync(new URL('./register.json', import.meta.url), 'utf8'));

const billing = 'demo-lab/billing/';
const { basename, dirname, extname } = posix;
const billingSmoke = billing + 'smoke.py';
const salesforceCore = 'demo-lab/salesforce-core.mjs';
const gh = 'https://github.com/Frosty9810/enterprise-automation-portfolio';
const encodePath = path => path.split('/').map(part => encodeURIComponent(part)
  .replaceAll('(', '%28').replaceAll(')', '%29')).join('/');
const shellArg = path => "'" + path.replaceAll("'", "'\\''") + "'";
const revision = x => typeof x === 'string' && /^[0-9a-f]{40}$/u.test(x) && x !== '0'.repeat(40);
const words = x => typeof x === 'string' && x.trim().length > 0 && !/[\r\n]/u.test(x);
const json = file => JSON.parse(readFileSync(file, 'utf8'));
const sha256 = file => createHash('sha256').update(readFileSync(file)).digest('hex');

function require(condition, message) {
  if (!condition) throw new Error(message);
}

function fields(object, required, optional = []) {
  require(object && typeof object === 'object' && !Array.isArray(object), 'Expected an object');
  require(required.every(key => Object.hasOwn(object, key)) &&
    Object.keys(object).every(key => required.includes(key) || optional.includes(key)),
  'Unexpected or missing fields: ' + Object.keys(object).join(', '));
}

function checkPath(path) {
  require(words(path) && !/[\\:%?#\u0000-\u001f]/u.test(path) &&
    path.split('/').every(part => part.trim() && (!part.startsWith('.') || part === '.github')),
  'Invalid repository path: ' + path);
}

function fileAt(repo, path) {
  checkPath(path);
  const name = resolve(repo, path);
  const info = lstatSync(name, { throwIfNoEntry: false });
  require(info?.isFile(), 'Missing repository file: ' + path);
  const inside = relative(repo, realpathSync(name));
  require(!isAbsolute(inside) && inside !== '..' && !inside.startsWith('..' + sep),
    'Repository path escapes checkout: ' + path);
  return name;
}

function verifyCheck(row, file) {
  const { check, artifacts, state } = row;
  const kind = check?.kind;
  fields(check, ['kind', ...(['node-test', 'python-test', 'npm-build'].includes(kind) ? ['path'] : [])]);
  if (kind === 'billing-smoke') {
    const accepted = state === 'local-runnable'
      ? ['service.py', 'intake.json', 'metrics.sql']
      : ['event.json', 'receiver.mjs', 'recovery.py'];
    require(artifacts.every(path => accepted.some(name => path === billing + name)), 'Unrelated billing evidence');
    file(billingSmoke);
    const receipt = 'reports/billing-recovery.json';
    if (state === 'simulator-validated') {
      const result = json(file(receipt));
      const counts = result.case?.receipt;
      require(result.case?.status === 'completed' && result.case.deliveries === 2 &&
        counts?.localEffects === 1 && counts.attempts === 1 &&
        counts.history?.some(event => event.kind === 'existing_update_reconciled'), 'Billing receipt lacks reconciliation evidence');
      require(result.sha256 && [...artifacts, billingSmoke, salesforceCore].every(path => Object.hasOwn(result.sha256, path)),
        'Billing receipt lacks input hashes');
      for (const [path, hash] of Object.entries(result.sha256)) {
        require(sha256(file(path)) === hash, 'Stale billing receipt input: ' + path);
      }
    }
    return {
      command: '.venv/bin/python ' + billingSmoke, file: billingSmoke,
      setup: billing + 'README.md',
      receipt: state === 'simulator-validated' ? receipt : undefined,
    };
  }
  if (kind === 'salesforce-acceptance') {
    require(state === 'simulator-validated' && artifacts.length === 1 && artifacts[0] === salesforceCore,
      'Salesforce receipt supports only the simulator');
    const receipt = 'reports/salesforce-local-acceptance.json';
    const result = json(file(receipt));
    const effects = result.fullRun?.results;
    require(result.format === 'salesforce-local-acceptance/v1' && result.passed === true &&
      result.externalActions === 0 && result.fullRun?.passed === true && effects?.length === 3 &&
      effects.every(effect => effect.status === 'completed' && effect.localEffects === 1) &&
      result.restartReceipt?.status === 'completed' && result.restartReceipt.localEffects === 1 &&
      result.checks?.length && result.checks.every(c => c.passed === true) &&
      result.sourceHash === sha256(file(salesforceCore)), 'Invalid or stale Salesforce simulator receipt');
    const path = 'demo-lab/run-salesforce.mjs';
    file(path);
    file('demo-lab/SALESFORCE-REVENUEOPS.md');
    return { command: 'node ' + path, file: path, setup: 'demo-lab/SALESFORCE-REVENUEOPS.md', receipt };
  }
  require(state === 'local-runnable', 'Simulator claims require a scoped receipt');
  const path = check.path;
  const contents = readFileSync(file(path), 'utf8');
  if (kind === 'node-test' || kind === 'python-test') {
    const node = kind === 'node-test';
    require(node ? path.endsWith('.test.mjs') : /^test_.*\.py$/u.test(basename(path)), 'Expected an executable test file');
    require(artifacts.every(artifact => {
      if (!node) return artifact.endsWith('.py') && contents.includes(basename(artifact, extname(artifact)));
      const specifier = posix.relative(dirname(path), artifact).replace(/^(?!\.)/u, './');
      return contents.includes("'" + specifier + "'") || contents.includes('"' + specifier + '"');
    }),
    'Test does not reference the claimed artifact');
    return {
      command: node ? 'node --test ' + shellArg(path) :
        ".venv/bin/python -m unittest discover -s " + shellArg(dirname(path)) + ' -p ' + shellArg(basename(path)),
      file: path,
      setup: node ? 'demo-lab/package.json' : path.startsWith(billing) ? billing + 'README.md' : 'requirements-dev.txt',
    };
  }
  require(kind === 'npm-build' && basename(path) === 'package.json' && words(JSON.parse(contents).scripts?.build),
    'Unknown check or missing package build script');
  require(artifacts.every(artifact => artifact.startsWith(dirname(path) + '/')) &&
    artifacts.includes(dirname(path) + '/package-lock.json'), 'Build evidence must include the package lockfile');
  return { command: 'npm run build --prefix ' + shellArg(dirname(path)), file: path, setup: path };
}

export function validate(register, repoRoot = root) {
  const repo = realpathSync(repoRoot);
  const file = path => fileAt(repo, path);
  fields(register, ['version', 'baseline', 'sources', 'pendingPrs', 'capabilities']);
  fields(register.baseline, ['pr', 'revision']);
  require(register.version === 1 && Number.isSafeInteger(register.baseline.pr) &&
    register.baseline.pr > 0 && revision(register.baseline.revision), 'Invalid register baseline');
  require(Array.isArray(register.sources) && register.sources.length, 'Missing register sources');
  register.sources.forEach(file);
  const prs = new Map();
  require(Array.isArray(register.pendingPrs), 'Expected pending PRs');
  for (const pr of register.pendingPrs) {
    fields(pr, ['pr', 'revision', 'scope']);
    require(Number.isSafeInteger(pr.pr) && pr.pr > 0 && pr.pr !== register.baseline.pr &&
      !prs.has(pr.pr) && revision(pr.revision) && words(pr.scope), 'Invalid or duplicate pending PR');
    prs.set(pr.pr, pr);
  }

  const projects = new Set(portfolioInventory().map(project => project.id));
  const checks = new Map();
  const ids = new Set();
  require(Array.isArray(register.capabilities) && register.capabilities.length, 'Missing capabilities');
  for (const row of register.capabilities) {
    try {
      fields(row, ['id', 'area', 'title', 'state', 'scope', 'next'], ['artifacts', 'project', 'check', 'pending']);
      require(words(row.id) && /^[a-z][a-z0-9-]*$/u.test(row.id) && !ids.has(row.id), 'Invalid or duplicate capability ID');
      ids.add(row.id);
      require(areas.includes(row.area) && states.includes(row.state), 'Unknown area or maturity');
      require([row.title, row.scope, row.next].every(words), 'Missing scope or next acceptance step');
      if (Object.hasOwn(row, 'project')) require(projects.has(row.project), 'Unknown catalog project');
      const hasArtifacts = Object.hasOwn(row, 'artifacts');
      require(hasArtifacts === (row.state !== 'uncovered'), 'Artifact requirement contradicts maturity');
      if (hasArtifacts) {
        require(Array.isArray(row.artifacts) && row.artifacts.length &&
          new Set(row.artifacts).size === row.artifacts.length, 'Expected unique artifact paths');
        row.artifacts.forEach(file);
        if (['source-only', 'local-runnable', 'simulator-validated'].includes(row.state)) {
          require(row.artifacts.some(path => !/\.md$/iu.test(path)), 'Documentation cannot support implementation maturity');
        }
      }
      const runnable = ['local-runnable', 'simulator-validated'].includes(row.state);
      require(Object.hasOwn(row, 'check') === runnable, 'Executable check requirement contradicts maturity');
      if (runnable) {
        const check = verifyCheck(row, file);
        file(check.setup);
        checks.set(row.id, check);
      }
      if (Object.hasOwn(row, 'pending')) {
        require(Array.isArray(row.pending) && row.pending.length, 'Expected pending links');
        const seenLinks = new Set();
        for (const link of row.pending) {
          fields(link, ['pr', 'path']);
          require(prs.has(link.pr), 'Unknown pending PR');
          checkPath(link.path);
          const key = JSON.stringify([link.pr, link.path]);
          require(!seenLinks.has(key), 'Duplicate pending evidence');
          seenLinks.add(key);
        }
      }
    } catch (error) {
      throw new Error(`${row?.id ?? 'Capability'}: ${error.message}`, { cause: error });
    }
  }
  return checks;
}

const md = value => value.replace(/[\\`*_<>[\]|]/gu, '\\$&');
const link = (label, href) => `[${md(label)}](${href})`;
const local = path => link(path, './' + encodePath(path));

export function report(register = loadRegister()) {
  const checks = validate(register);
  const prs = new Map(register.pendingPrs.map(pr => [pr.pr, pr]));
  const { baseline } = register;
  const lines = [
    '# Portfolio evidence coverage', '',
    `Baseline: ${link('PR #' + baseline.pr, gh + '/pull/' + baseline.pr)} at \`${baseline.revision}\`.`, '',
    'This report validates the register and local evidence links. It does not execute the listed commands or assert production acceptance.', '',
    'Inputs: ' + register.sources.map(local).join(', '), '',
    '| Maturity | Capabilities |', '| --- | ---: |',
    ...states.map(state => `| ${state} | ${register.capabilities.filter(row => row.state === state).length} |`), '',
    '## Pending PRs', '',
    ...register.pendingPrs.map(pr => `- ${link('#' + pr.pr, gh + '/pull/' + pr.pr)} at \`${pr.revision}\`: ${md(pr.scope)}`), '',
  ];
  for (const area of areas) {
    lines.push('## ' + area, '');
    for (const row of register.capabilities.filter(row => row.area === area)) {
      const check = checks.get(row.id);
      lines.push(`### ${md(row.title)}`, '',
        `**${row.state}**${row.project ? ' · Catalog: ' + md(row.project) : ''}. ${md(row.scope)}`, '');
      if (row.artifacts) lines.push('Artifacts: ' + row.artifacts.map(local).join(', '), '');
      if (check) {
        lines.push(`Check: ${local(check.file)} · Setup: ${local(check.setup)}`, '', '~~~sh', check.command, '~~~', '');
        if (check.receipt) lines.push('Recorded fixture result: ' + local(check.receipt), '');
      }
      if (row.pending) lines.push('Pending (excluded from maturity): ' + row.pending.map(({ pr, path }) =>
        link(`#${pr}: ${path}`, `${gh}/blob/${prs.get(pr).revision}/${encodePath(path)}`)).join(', '), '');
      lines.push('Next: ' + md(row.next), '');
    }
  }
  return lines.join('\n');
}
