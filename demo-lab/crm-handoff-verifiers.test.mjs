import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { promisify } from 'node:util';

const run = promisify(execFile);

function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), 'crm-verifiers-'));
  t.after(() => rmSync(root, {recursive: true, force: true}));
  for (const file of ['verify-crm-handoff-n8n.mjs', 'verify-crm-handoff-redirects.mjs', 'crm-handoff-n8n.json']) {
    copyFileSync(new URL(file, import.meta.url), join(root, file));
  }
  const bin = join(root, 'node_modules/n8n/bin');
  mkdirSync(bin, {recursive: true});
  writeFileSync(join(root, 'server.mjs'), `
    export function n8nEnvironment() {
      return { ...process.env, N8N_DIAGNOSTICS_ENABLED: 'false', N8N_USER_FOLDER: process.cwd() };
    }
  `);
  writeFileSync(join(bin, 'n8n'), `
    const fs = require('node:fs');
    const [command, arg] = process.argv.slice(2);
    if (process.env.N8N_DIAGNOSTICS_ENABLED !== 'false' ||
        process.env.N8N_USER_FOLDER !== process.cwd()) process.exit(2);
    if (command === process.env.HANG_COMMAND) {
      process.on('SIGTERM', () => {});
      fs.writeFileSync('native.pid', String(process.pid));
      setTimeout(() => process.exit(99), 5000);
    } else if (command === 'import:workflow' && process.env.CLEANUP_FAIL) {
      fs.copyFileSync(arg.slice('--input='.length), 'imported.json');
    } else if (command === 'execute' && process.env.CLEANUP_FAIL) {
      if (process.env.PRIMARY_FAIL) process.exit(9);
      const workflow = JSON.parse(fs.readFileSync('imported.json', 'utf8'));
      fetch(workflow.nodes[1].parameters.url, {redirect: 'manual'})
        .then(response => { console.error(response.status); process.exit(1); });
    }
  `);
  writeFileSync(join(root, 'preload.mjs'), `
    import childProcess from 'node:child_process';
    import fs from 'node:fs';
    import { syncBuiltinESMExports } from 'node:module';
    import { promisify } from 'node:util';
    const exec = childProcess.execFile;
    childProcess.execFile = (...args) => exec(...args);
    childProcess.execFile[promisify.custom] = (file, args, options) =>
      exec[promisify.custom](file, args, {...options, timeout: Math.min(options.timeout, 1000)});
    if (process.env.CLEANUP_FAIL) {
      fs.unlinkSync = () => { throw Object.assign(Error('private fixture path'), {code: 'EACCES'}); };
      fs.rmdirSync = () => { throw Object.assign(Error('private fixture path'), {code: 'ENOTEMPTY'}); };
    }
    syncBuiltinESMExports();
  `);
  return {
    root,
    runVerifier: (verifier, env) => run(process.execPath, [
      '--import', './preload.mjs', './verify-crm-handoff-' + verifier + '.mjs',
    ], {cwd: root, env: {...process.env, ...env}, timeout: 8000}),
  };
}

for (const verifier of ['n8n', 'redirects']) {
  for (const command of ['import:workflow', 'execute']) {
    test(`${verifier} terminates the native ${command} process at its timeout`, async t => {
      const {root, runVerifier} = fixture(t);
      await assert.rejects(runVerifier(verifier, {HANG_COMMAND: command}), {code: 1, killed: false});
      const pid = Number(readFileSync(join(root, 'native.pid'), 'utf8'));
      assert.ok(pid > 0);
      assert.throws(() => process.kill(pid, 0), {code: 'ESRCH'});
      if (verifier === 'redirects') assert.deepEqual(readdirSync(join(root, '.runtime')), []);
    });
  }
}

for (const primaryFailure of [false, true]) {
  test(`redirect cleanup reports both failures ${primaryFailure ? 'with' : 'after'} the redirect check`, async t => {
    const {runVerifier} = fixture(t);
    await assert.rejects(runVerifier('redirects', {
      CLEANUP_FAIL: '1', PRIMARY_FAIL: primaryFailure ? '1' : '',
    }), error => {
      assert.equal(error.code, 1);
      assert.equal(error.stdout, '');
      assert.doesNotMatch(error.stderr, /private fixture path/);
      assert.match(error.stderr, /fixture cleanup failed: file removal \(EACCES\)/);
      assert.match(error.stderr, /fixture cleanup failed: directory removal \(ENOTEMPTY\)/);
      if (primaryFailure) assert.match(error.stderr, /native failure did not identify the redirect response/);
      else assert.equal(error.stderr.match(/directory removal/g)?.length, 2);
      return true;
    });
  });
}
