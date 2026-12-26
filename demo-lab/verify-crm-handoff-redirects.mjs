import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { mkdirSync, mkdtempSync, readFileSync, rmdirSync, unlinkSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { n8nEnvironment } from './server.mjs';

const execute = promisify(execFile);
const cli = fileURLToPath(new URL('./node_modules/n8n/bin/n8n', import.meta.url));
const original = JSON.parse(readFileSync(new URL('./crm-handoff-n8n.json', import.meta.url), 'utf8'));
const requests = original.nodes.filter(node => node.type === 'n8n-nodes-base.httpRequest');
// Kill the native process even if it cannot respond to a graceful signal.
const options = {
  env: n8nEnvironment(), timeout: 90_000, killSignal: 'SIGKILL',
  maxBuffer: 2 * 1024 * 1024, windowsHide: true,
};
const runtime = fileURLToPath(new URL('./.runtime/', import.meta.url));
mkdirSync(runtime, {recursive: true});

const listen = server => new Promise((resolve, reject) => {
  server.once('error', reject);
  server.listen(0, '127.0.0.1', resolve);
});
const close = server => new Promise((resolve, reject) => {
  if (!server.listening) return resolve();
  server.close(error => error ? reject(error) : resolve());
});

function removeFixture(path, directory) {
  for (const [operation, remove, ownedPath] of [
    ['file removal', unlinkSync, path],
    ['directory removal', rmdirSync, directory],
  ]) {
    try {
      remove(ownedPath);
    } catch (error) {
      if (error.code === 'ENOENT') continue;
      const code = typeof error.code === 'string' && /^E[A-Z0-9_]{1,31}$/.test(error.code)
        ? error.code : 'UNKNOWN';
      console.error(`CRM redirect fixture cleanup failed: ${operation} (${code}).`);
      process.exitCode = 1;
    }
  }
}

let redirectRequests = 0, sourceRequests = 0;
const target = createServer((request, response) => {
  redirectRequests++;
  request.resume();
  response.writeHead(200, {'Content-Type': 'application/json'});
  response.end('{}');
});
const source = createServer((request, response) => {
  sourceRequests++;
  request.resume();
  response.writeHead(307, {Location: `http://127.0.0.1:${target.address().port}/redirect-target`});
  response.end();
});

try {
  assert.equal(requests.length, 2);
  await listen(target);
  await listen(source);
  const results = [];
  for (const [index, node] of requests.entries()) {
    // Retain the actual node parameters. Only relocate its URL to an owned
    // ephemeral loopback listener, and isolate it behind the manual trigger.
    const tested = structuredClone(node);
    tested.parameters.url = `http://127.0.0.1:${source.address().port}/redirect-source`;
    const fixture = {
      id: 'PortfolioCrmRedirect' + index,
      name: 'Synthetic CRM redirect rejection ' + index,
      active: false,
      settings: original.settings,
      nodes: [structuredClone(original.nodes.find(item => item.type === 'n8n-nodes-base.manualTrigger')), tested],
      connections: {'Manual Trigger': {main: [[{node: tested.name, type: 'main', index: 0}]]}},
    };
    const directory = mkdtempSync(join(runtime, 'crm-redirect-'));
    const path = join(directory, 'workflow-' + randomUUID() + '.json');
    const before = sourceRequests;
    try {
      writeFileSync(path, JSON.stringify(fixture), {flag: 'wx'});
      await execute(process.execPath, [cli, 'import:workflow', '--input=' + path], options);
      let failure;
      try { await execute(process.execPath, [cli, 'execute', '--id=' + fixture.id, '--rawOutput'], options); }
      catch (error) { failure = error; }
      assert.ok(failure, 'A redirected CRM request unexpectedly succeeded.');
      assert.equal(failure.killed, false, 'The native runtime timed out instead of rejecting the redirect.');
      assert.ok((failure.stdout + failure.stderr).includes('307'), 'The native failure did not identify the redirect response.');
      assert.equal(sourceRequests - before, 1);
      assert.equal(redirectRequests, 0, 'The redirect target must receive no request.');
      results.push({node: node.name, upstreamRequests: 1, redirectTargetRequests: 0, rejectedStatus: 307});
    } finally {
      // Delete only the fixture file and its fresh owned directory.
      removeFixture(path, directory);
    }
  }
  if (!process.exitCode) {
    console.log(JSON.stringify({engine: 'native pinned n8n', results,
      scope: 'Actual CRM HTTP node settings against owned ephemeral loopback redirect fixtures; no external provider'}, null, 2));
  }
} catch (error) {
  // Native failure objects can include runtime metadata. Keep the public output bounded.
  console.error(error instanceof assert.AssertionError ? error.message
    : 'CRM native redirect acceptance failed. Check the workflow guards and installed local n8n runtime.');
  process.exitCode = 1;
} finally {
  await Promise.all([close(source), close(target)]);
}
