import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import test from 'node:test';
import { salesforceDesk } from './salesforce-core.mjs';

const workflow = JSON.parse(readFileSync(new URL('./salesforce-revenueos-n8n.json', import.meta.url), 'utf8'));
function code(name, input, prior = {}) {
  const node = workflow.nodes.find(item => item.name === name);
  const execute = new Function('$input', '$', node.parameters.jsCode);
  return execute({first:() => input[0], all:() => input}, name => ({all:() => prior[name]}));
}
function setup(t, scenario = 'normal') {
  const db = new DatabaseSync(':memory:');
  t.after(() => db.close());
  const desk = salesforceDesk(db);
  const state = desk.start(scenario);
  const requests = code('Build normalized events', [{json:state}]);
  return {db, desk, state, requests};
}
function prepare(desk, requests) {
  return requests.map(item => ({json:desk.submit(item.json.request.runId, item.json.request.event)}));
}

test('native Salesforce workflow normalizes current records and replays three zero-effect proposals', t => {
  const {db, desk, state, requests} = setup(t);
  const before = structuredClone(state);
  const first = prepare(desk, requests);
  const retained = code('Keep replay evidence', first, {'Build normalized events':requests});
  const replay = prepare(desk, requests);
  const result = code('Verify proposal replay', replay, {'Keep replay evidence':retained});
  assert.deepEqual(state, before);
  assert.deepEqual(result.map(item => item.json.object).sort(), ['Case','Lead','Opportunity']);
  for (const item of result) {
    assert.equal(item.json.status, 'pending_review');
    assert.equal(item.json.sameReceipt, true);
    assert.equal(item.json.localEffects, 0);
    assert.equal(item.json.sourceHash, state.sourceHash);
    assert.equal(item.json.expectedRevision, 1);
  }
  assert.equal(db.prepare('SELECT COUNT(*) AS n FROM sf_intents').get().n, 3);
  assert.equal(db.prepare('SELECT COUNT(*) AS n FROM sf_effects').get().n, 0);
  assert.equal(db.prepare('SELECT COUNT(*) AS n FROM sf_audit').get().n, 3);
});

test('normalization requires one fresh source-bound run with unique authoritative record IDs', t => {
  const {state} = setup(t);
  for (const mutate of [
    value => { delete value.sourceHash; },
    value => { value.sourceHash = [state.sourceHash]; },
    value => { value.receipts = [{receiptId:'prior'}]; },
    value => { value.records[1].id = value.records[0].id; },
    value => { value.records[0].run = 'other-run'; },
    value => { value.records[0].data.id = 'foreign-record'; },
    value => { value.records[0].data.object = 'Account'; },
  ]) {
    const changed = structuredClone(state); mutate(changed);
    assert.throws(() => code('Build normalized events', [{json:changed}]), /Unexpected|Expected/);
  }
  for (const input of [[], [{json:state},{json:state}]])
    assert.throws(() => code('Build normalized events', input), /Unexpected/);
});

test('first proposal batch rejects omitted, repeated, extra and reordered identities', t => {
  const {desk, requests} = setup(t);
  const first = prepare(desk, requests);
  for (const rows of [[], first.slice(1), [...first,first[0]], [first[0],first[0],first[2]], [...first].reverse()])
    assert.throws(() => code('Keep replay evidence', rows, {'Build normalized events':requests}), /does not match/);
  const duplicate = structuredClone(first);
  duplicate.forEach(item => { item.json.receiptId = 'shared-receipt'; });
  assert.throws(() => code('Keep replay evidence', duplicate, {'Build normalized events':requests}), /does not match/);
});

test('two equally incorrect responses cannot establish a source-bound proposal', t => {
  const {desk, requests} = setup(t);
  const first = prepare(desk, requests);
  for (const mutate of [
    receipt => { delete receipt.sourceHash; },
    receipt => { receipt.sourceHash = '0'.repeat(64); },
    receipt => { receipt.expectedRevision = 999; },
    receipt => { receipt.before.OwnerId = 'foreign-owner'; },
    receipt => { receipt.receiptId = ''; },
    receipt => { receipt.patch = []; },
    receipt => { receipt.history = []; },
    receipt => { receipt.history[0].kind = 'review_recorded'; },
    receipt => { receipt.attempts = 1; },
    receipt => { receipt.reviewer = 'revops-reviewer'; },
    receipt => { receipt.externalActions = 1; },
  ]) {
    const changed = structuredClone(first); mutate(changed[0].json);
    assert.throws(() => code('Keep replay evidence', changed, {'Build normalized events':requests}), /does not match/);
  }
});

test('replay requires complete unique coverage and retains its authoritative binding', t => {
  const {desk, requests} = setup(t);
  const first = prepare(desk, requests);
  const retained = code('Keep replay evidence', first, {'Build normalized events':requests});
  const replay = prepare(desk, requests);
  for (const rows of [[], replay.slice(1), [...replay,replay[0]], [replay[0],replay[0],replay[2]], [...replay].reverse()])
    assert.throws(() => code('Verify proposal replay', rows, {'Keep replay evidence':retained}), /Replay changed/);
  for (const field of ['sourceHash','expectedRevision','before']) {
    const prior = structuredClone(retained), response = structuredClone(replay);
    if (field === 'before') {
      prior[0].json.first.before.OwnerId = response[0].json.before.OwnerId = 'foreign-owner';
    } else {
      const changed = field === 'sourceHash' ? '0'.repeat(64) : 999;
      prior[0].json.first[field] = response[0].json[field] = changed;
    }
    assert.throws(() => code('Verify proposal replay', response, {'Keep replay evidence':prior}), /Replay changed/);
  }
});

test('workflow rejects incompatible records, held evidence and mismatched first receipts', t => {
  const {desk, state, requests} = setup(t);
  assert.throws(() => code('Build normalized events', [{json:{...state, records:state.records.slice(1)}}]), /Unexpected/);
  const duplicate = {...state, records:[state.records[0],state.records[0],state.records[2]]};
  assert.throws(() => code('Build normalized events', [{json:duplicate}]), /three Salesforce objects/);
  const first = prepare(desk, requests);
  const forged = structuredClone(first);
  forged[0].json.recordId = 'foreign-record';
  assert.throws(() => code('Keep replay evidence', forged, {'Build normalized events':requests}), /does not match/);
  const held = setup(t, 'consent_hold');
  assert.throws(() => code('Keep replay evidence', prepare(held.desk,held.requests), {'Build normalized events':held.requests}), /does not match/);
});

test('workflow verification rejects changed receipt state, evidence and replay identity', t => {
  const {desk, requests} = setup(t);
  const first = prepare(desk, requests);
  const retained = code('Keep replay evidence', first, {'Build normalized events':requests});
  const replay = prepare(desk, requests);
  for (const patch of [
    {receiptId:'different'}, {localEffects:1}, {attempts:1}, {reviewer:'revops-reviewer'},
    {replayed:false}, {patch:{OwnerId:'foreign'}}, {history:[]},
  ]) {
    const mutated = structuredClone(replay);
    Object.assign(mutated[0].json, patch);
    assert.throws(() => code('Verify proposal replay', mutated, {'Keep replay evidence':retained}), /Replay changed/);
  }
});

test('workflow transports are bounded to local start and evaluate operations without credential nodes', () => {
  const http = workflow.nodes.filter(node => node.type === 'n8n-nodes-base.httpRequest');
  assert.deepEqual(http.map(node => node.parameters.url), [
    'http://127.0.0.1:5680/api/salesforce/start',
    'http://127.0.0.1:5680/api/salesforce/evaluate',
    'http://127.0.0.1:5680/api/salesforce/evaluate',
  ]);
  for (const node of workflow.nodes) assert.equal(Object.hasOwn(node,'credentials'), false);
  for (const node of http) {
    assert.equal(node.parameters.method, 'POST');
    assert.equal(node.parameters.options.timeout, 5000);
    assert.deepEqual(node.parameters.options.redirect, {redirect:{followRedirects:false}});
    assert.deepEqual(node.parameters.headerParameters.parameters, [{name:'X-Demo-Client',value:'local-showcase'}]);
  }
});
