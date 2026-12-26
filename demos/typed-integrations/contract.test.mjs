import { execFile } from 'node:child_process';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { startStub } from './stub.mjs';

const jar = fileURLToPath(new URL('./target/billing-client.jar', import.meta.url));
const run = (port) => promisify(execFile)('java', ['-jar', jar, String(port)], { timeout: 8000 });

const event = {
  id: 'evt_contract', type: 'invoice.payment_failed', livemode: false,
  data: { object: {
    object: 'invoice', id: 'in_contract', status: 'open', attempt_count: 2,
    amount_remaining: 725, currency: 'cad', metadata: { case_id: '500000000000002' },
  } },
};

async function provider(t, reply) {
  const requests = [];
  const server = createServer((req, res) => {
    requests.push([req.method, req.url, req.headers.accept]);
    const { status = 200, body, headers = {} } = reply(requests.length);
    res.writeHead(status, { 'Content-Type': 'application/json', ...headers });
    res.end(body === undefined ? undefined : JSON.stringify(body));
  });
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', resolve);
  });
  t.after(() => new Promise((resolve) => server.close(resolve)));
  return { port: server.address().port, requests };
}

function failure(message) {
  return (error) => {
    assert.equal(error.code, 1);
    assert.equal(error.stdout, '');
    assert.match(error.stderr, message);
    return true;
  };
}

test('bundled stub serves the two billing fixtures to the packaged Java client', async (t) => {
  const stub = await startStub();
  t.after(() => new Promise((resolve) => stub.close(resolve)));
  const { stdout } = await run(stub.address().port);
  assert.deepEqual(JSON.parse(stdout), [
    { eventId: 'evt_demo', invoiceId: 'in_demo', caseId: '500000000000001',
      attemptCount: 1, amountRemaining: 4200, currency: 'usd' },
    { eventId: 'evt_demo_second', invoiceId: 'in_demo_second', caseId: '500000000000001',
      attemptCount: 1, amountRemaining: 1800, currency: 'usd' },
  ]);
});

test('independent provider observes cursor round trip and typed values on stdout', async (t) => {
  const { port, requests } = await provider(t, (n) => ({
    body: n === 1 ? { events: [], nextCursor: 'X_7-a' } : { events: [event], nextCursor: null },
  }));
  const { stdout } = await run(port);
  assert.deepEqual(requests, [
    ['GET', '/billing/events', 'application/json'],
    ['GET', '/billing/events?cursor=X_7-a', 'application/json'],
  ]);
  assert.deepEqual(JSON.parse(stdout), [
    { eventId: 'evt_contract', invoiceId: 'in_contract', caseId: '500000000000002',
      attemptCount: 2, amountRemaining: 725, currency: 'cad' },
  ]);
});

test('a string amount on a later page fails without a partial export', async (t) => {
  const bad = structuredClone(event);
  bad.data.object.amount_remaining = '725';
  const { port, requests } = await provider(t, (n) => ({
    body: n === 1 ? { events: [event], nextCursor: 'more' } : { events: [bad], nextCursor: null },
  }));
  await assert.rejects(run(port), failure(/invalid amount_remaining/));
  assert.equal(requests.length, 2);
});

test('repeated cursor stops before another request', async (t) => {
  const { port, requests } = await provider(t, () => ({ body: { events: [], nextCursor: 'again' } }));
  await assert.rejects(run(port), failure(/repeated nextCursor/));
  assert.equal(requests.length, 2);
});

test('fresh cursors cannot extend the page budget', async (t) => {
  const { port, requests } = await provider(t, (n) => ({ body: { events: [], nextCursor: 'p' + n } }));
  await assert.rejects(run(port), failure(/page limit exceeded/));
  assert.equal(requests.length, 10);
});

test('HTTP redirect is returned as a failure without a second request', async (t) => {
  const { port, requests } = await provider(t, () => ({
    status: 302, headers: { Location: '/billing/events?cursor=elsewhere' },
  }));
  await assert.rejects(run(port), failure(/HTTP 302/));
  assert.equal(requests.length, 1);
});

test('a cursor cannot supply another URL or query parameter', async (t) => {
  const { port, requests } = await provider(t, () => ({
    body: { events: [], nextCursor: 'ok&extra=1' },
  }));
  await assert.rejects(run(port), failure(/invalid nextCursor/));
  assert.equal(requests.length, 1);
});

test('an empty successful response fails without producing output', async (t) => {
  const { port } = await provider(t, () => ({}));
  await assert.rejects(run(port), failure(/expected a page object|HTTP or JSON error/));
});
