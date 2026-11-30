import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

test('CRM workflow keeps both requests on fixed loopback endpoints without redirects or credentials', () => {
  const workflow = JSON.parse(readFileSync(new URL('./crm-handoff-n8n.json', import.meta.url), 'utf8'));
  const requests = workflow.nodes.filter(node => node.type === 'n8n-nodes-base.httpRequest');
  assert.deepEqual(requests.map(node => node.parameters.url), [
    'http://127.0.0.1:5680/api/crm-funnel/ingest',
    'http://127.0.0.1:5680/api/crm-funnel/report',
  ]);
  for (const node of workflow.nodes) assert.equal(Object.hasOwn(node, 'credentials'), false);
  for (const node of requests) {
    assert.equal(node.parameters.method, 'POST');
    assert.equal(node.parameters.specifyBody, 'json');
    assert.equal(node.parameters.options.timeout, 5000);
    assert.deepEqual(node.parameters.options.redirect, { redirect: { followRedirects: false } });
    assert.deepEqual(node.parameters.headerParameters.parameters, [{name: 'X-Demo-Client', value: 'local-showcase'}]);
  }
});
