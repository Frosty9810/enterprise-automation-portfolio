import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import test from 'node:test';
import { JSDOM } from 'jsdom';
import { mountFlagships } from './flagships-ui.mjs';
import { flagshipSuite } from './flagship-suite.mjs';
import { crmDuplicateReviewFixture } from './crm-duplicate-fixture.mjs';

const flush = () => new Promise(resolve => setImmediate(resolve));
function setup(t, wrap = api => api) {
  const dom = new JSDOM(readFileSync(new URL('./flagships.html', import.meta.url), 'utf8'));
  const db = new DatabaseSync(':memory:'), suite = flagshipSuite(db), calls = [];
  t.after(() => { dom.window.close(); db.close(); });
  const base = async (kind, body) => {
    calls.push({kind, body: structuredClone(body)});
    if (kind === 'catalog') return {projects: suite.catalog()};
    if (kind === 'example') return suite.example(body);
    if (kind === 'evaluate') return suite.evaluate(body.toolId, body.input);
    if (kind === 'review') return suite.review(body.receiptId, body.actor);
    if (kind === 'export') return suite.export(body.receiptId);
    throw Error('Unexpected test operation');
  };
  const d = dom.window.document;
  return {dom, db, suite, calls, d, api: wrap(base), get: id => d.getElementById(id)};
}
async function batch(x) {
  x.get('batchExample').click();
  x.get('evaluate').click();
  await flush();
}
function pairButton(x, label) {
  return [...x.d.querySelectorAll('.duplicate-card')].find(card => card.querySelector('h4').textContent.includes(label)).querySelector('button');
}

test('F07 loads a batch, keeps clusters held, and opens exactly two saved records for fresh preview', async t => {
  const x = setup(t);
  await mountFlagships(x.d, x.api, () => {}, 'F07');
  assert.equal(JSON.parse(x.get('input').value).mode, 'simulate_apply_undo');
  assert.equal(x.get('batchExample').hidden, false);
  const priorCalls = x.calls.length;
  x.get('batchExample').click();
  assert.deepEqual(JSON.parse(x.get('input').value), crmDuplicateReviewFixture);
  assert.equal(x.calls.length, priorCalls);
  x.get('evaluate').click(); await flush();
  assert.equal(x.d.querySelectorAll('.duplicate-card').length, 3);
  assert.equal(x.d.querySelectorAll('[data-inspect-pair]').length, 2);
  assert.match(x.get('details').textContent, /10 records checked.*1 pair preview.*2 holds/);
  assert.doesNotMatch(x.get('details').textContent, /Synthetic Assets|example\.test|owner-1/);
  const cluster = [...x.d.querySelectorAll('.duplicate-card')].find(card => card.textContent.includes('review-1'));
  assert.equal(cluster.querySelector('button'), null);
  x.get('ack').checked = true;
  x.get('ack').dispatchEvent(new x.dom.window.Event('change'));
  x.get('review').click(); await flush();
  assert.equal(x.get('export').disabled, false);
  const beforeInspect = x.calls.length;
  pairButton(x, 'merge-1').click();
  const input = JSON.parse(x.get('input').value);
  assert.equal(x.calls.length, beforeInspect);
  assert.equal(input.mode, 'preview');
  assert.equal(input.keepId, 'merge-1'); assert.equal(input.duplicateId, 'merge-2');
  assert.deepEqual(input.records, input.records.map(record => crmDuplicateReviewFixture.records.find(row => row.id === record.id)));
  assert.equal(input.records.length, 2);
  assert.equal(Object.hasOwn(input, 'acknowledged'), false);
  assert.equal(x.get('ack').checked, false);
  assert.equal(x.get('review').disabled, true); assert.equal(x.get('export').disabled, true);
  assert.equal(x.get('raw').textContent, 'No receipt yet.');
  x.get('evaluate').click(); await flush();
  const result = JSON.parse(x.get('raw').textContent);
  assert.equal(result.action, 'merge_preview');
  assert.deepEqual(result.plan.patch, {company:'Synthetic Assets'});
  assert.match(x.get('details').textContent, /Read-only pair preview.*not been applied/);
  assert.match(x.get('details').textContent, /Proposed fill.*Synthetic Assets/);
  assert.equal(JSON.parse(x.get('input').value).records[0].company, '');
});

test('a conflicting pair opens as a hold, while restoring the original example preserves legacy simulation', async t => {
  const x = setup(t);
  await mountFlagships(x.d, x.api, () => {}, 'F07'); await batch(x);
  pairButton(x, 'held-1').click();
  x.get('evaluate').click(); await flush();
  assert.equal(JSON.parse(x.get('raw').textContent).action, 'stewardship_hold');
  assert.match(x.get('details').textContent, /owner_conflict.*consent_conflict/);
  x.get('reset').click(); await flush();
  assert.equal(JSON.parse(x.get('input').value).mode, 'simulate_apply_undo');
  x.get('evaluate').click(); await flush();
  assert.equal(JSON.parse(x.get('raw').textContent).action, 'simulated_merge_reversed');
});

test('stale pair controls cannot restore evidence after editing, navigation or a pending request', async t => {
  let release;
  const x = setup(t, base => async (kind, body) => {
    if (kind === 'evaluate' && release === 'hold') return new Promise(resolve => { release = async () => resolve(await base(kind, body)); });
    return base(kind, body);
  });
  await mountFlagships(x.d, x.api, () => {}, 'F07'); await batch(x);
  let old = pairButton(x, 'merge-1');
  const edited = JSON.stringify({...crmDuplicateReviewFixture, records:[]});
  x.get('input').value = edited;
  x.get('input').dispatchEvent(new x.dom.window.Event('input'));
  old.click(); assert.equal(x.get('input').value, edited);
  await batch(x); old = pairButton(x, 'merge-1');
  x.d.querySelectorAll('.project')[9].click(); await flush();
  const other = x.get('input').value;
  old.click(); assert.equal(x.get('input').value, other);
  assert.equal(x.get('batchExample').hidden, true);
  x.d.querySelectorAll('.project')[6].click(); await flush(); await batch(x);
  old = pairButton(x, 'merge-1');
  release = 'hold'; x.get('evaluate').click();
  assert.equal(x.get('batchExample').disabled, true);
  const pending = x.get('input').value;
  old.click(); assert.equal(x.get('input').value, pending);
  await release(); await flush();
  assert.equal(x.get('ack').checked, false);
  assert.equal(JSON.parse(x.get('input').value).mode, 'review_batch');
});

test('foreign, duplicated or stale candidate identities cannot be loaded from a substituted queue row', async t => {
  for (const mutation of ['foreign','duplicate','revision','missing','malformed']) {
    await t.test(mutation, async t => {
      const x = setup(t, base => async (kind, body) => {
        const result = await base(kind, body);
        if (kind === 'evaluate' && body.input.mode === 'review_batch') {
          const row = result.result.queue.find(row => row.action === 'merge_preview');
          if (mutation === 'foreign') row.recordIds[0] = 'outside';
          if (mutation === 'duplicate') row.recordIds[1] = row.recordIds[0];
          if (mutation === 'revision') row.expectedRevisions[0]++;
          if (mutation === 'missing') row.recordIds[0] = 'absent';
          if (mutation === 'malformed') delete row.recordIds;
        }
        return result;
      });
      await mountFlagships(x.d, x.api, () => {}, 'F07'); await batch(x);
      const candidate = [...x.d.querySelectorAll('.duplicate-card')].find(card => card.textContent.includes('Pair ready'));
      if (candidate) assert.equal(candidate.querySelector('button').disabled, true);
      else assert.match(x.get('details').textContent, /Candidate evidence unavailable/);
      assert.equal(JSON.parse(x.get('input').value).mode, 'review_batch');
    });
  }
});

test('hostile synthetic IDs stay literal and fresh evaluation clears acknowledgement', async t => {
  const x = setup(t);
  await mountFlagships(x.d, x.api, () => {}, 'F07');
  const input = structuredClone(crmDuplicateReviewFixture);
  input.records.find(row => row.id === 'merge-1').id = '<img src=x onerror=alert(1)>';
  x.get('input').value = JSON.stringify(input);
  x.get('input').dispatchEvent(new x.dom.window.Event('input'));
  x.get('evaluate').click(); await flush();
  assert.equal(x.get('details').querySelector('img'), null);
  assert.match(x.get('details').textContent, /<img src=x onerror=alert\(1\)>/);
  x.get('ack').checked = true;
  x.get('ack').dispatchEvent(new x.dom.window.Event('change'));
  x.get('evaluate').click(); await flush();
  assert.equal(x.get('ack').checked, false);
  assert.equal(x.get('review').disabled, true);
});

test('a pair must cover one whole saved email group, never a subset or two unrelated groups', async t => {
  for (const ids of [['review-1','review-2'], ['merge-1','held-1']]) {
    await t.test(ids.join('/'), async t => {
      const x = setup(t, base => async (kind, body) => {
        const result = await base(kind, body);
        if (kind === 'evaluate' && body.input.mode === 'review_batch') {
          result.result.queue = [{recordIds:ids, expectedRevisions:[1,1], action:'merge_preview', reasons:[], fillFields:[]}];
        }
        return result;
      });
      await mountFlagships(x.d, x.api, () => {}, 'F07');
      x.get('batchExample').click();
      const input = JSON.parse(x.get('input').value);
      input.records.find(record => record.id === 'review-3').consent = false;
      x.get('input').value = JSON.stringify(input);
      x.get('input').dispatchEvent(new x.dom.window.Event('input'));
      x.get('evaluate').click(); await flush();
      const button = x.d.querySelector('[data-inspect-pair]');
      assert.equal(button.disabled, true);
      button.click();
      assert.deepEqual(JSON.parse(x.get('input').value), input);
      assert.equal(x.calls.filter(call => call.kind === 'evaluate').length, 1);
    });
  }
});

test('evaluation receipts must match the requested tool, typed input and source before any review is inherited', async t => {
  for (const mutation of ['tool','tenant','source','missing-id','typed-input','fresh-review','foreign-reviewed-replay']) {
    await t.test(mutation, async t => {
      let x;
      x = setup(t, base => async (kind, body) => {
        const result = await base(kind, body);
        if (kind !== 'evaluate') return result;
        if (mutation === 'tool') result.toolId = 'F03';
        if (mutation === 'tenant') result.input.tenant = 'foreign';
        if (mutation === 'source') result.sourceHash = '0'.repeat(64);
        if (mutation === 'missing-id') delete result.receiptId;
        if (mutation === 'typed-input') result.input.records[0].consent = 1;
        if (mutation === 'fresh-review') result.review = {actor:'Substituted analyst'};
        if (mutation === 'foreign-reviewed-replay') {
          const input = structuredClone(crmDuplicateReviewFixture);
          input.tenant = 'foreign';
          input.records = input.records.filter(record => record.id.startsWith('merge-')).map(record => ({...record, tenant:'foreign'}));
          const saved = await x.suite.evaluate('F07', input);
          return {...x.suite.review(saved.receiptId, 'Prior analyst'), replayed:true};
        }
        return result;
      });
      await mountFlagships(x.d, x.api, () => {}, 'F07'); await batch(x);
      assert.match(x.get('notice').textContent, /does not match the requested/);
      assert.equal(x.get('raw').textContent, 'No receipt yet.');
      assert.equal(x.get('details').querySelector('[data-inspect-pair]'), null);
      assert.equal(x.get('ack').checked, false);
      assert.equal(x.get('export').disabled, true);
      assert.equal(x.get('review').disabled, true);
      assert.equal(JSON.parse(x.get('input').value).tenant, 'demo');
      assert.equal(x.calls.some(call => call.kind === 'export'), false);
    });
  }
});

test('request context is captured before the API can mutate the submitted object', async t => {
  const x = setup(t, base => async (kind, body) => {
    if (kind === 'evaluate') body.input.tenant = 'foreign';
    return base(kind, body);
  });
  await mountFlagships(x.d, x.api, () => {}, 'F07'); await batch(x);
  assert.match(x.get('notice').textContent, /does not match the requested/);
  assert.equal(x.get('export').disabled, true);
  assert.equal(x.get('raw').textContent, 'No receipt yet.');
  assert.equal(JSON.parse(x.get('input').value).tenant, 'demo');
});

test('a new failed evaluation clears the prior reviewed receipt immediately and keeps stale selectors inert', async t => {
  let rejectRequest, fail = false;
  const x = setup(t, base => async (kind, body) => {
    if (kind === 'evaluate' && fail) return new Promise((_, reject) => { rejectRequest = reject; });
    return base(kind, body);
  });
  await mountFlagships(x.d, x.api, () => {}, 'F07'); await batch(x);
  x.get('ack').checked = true;
  x.get('ack').dispatchEvent(new x.dom.window.Event('change'));
  x.get('review').click(); await flush();
  assert.equal(x.get('export').disabled, false);
  const stale = pairButton(x, 'merge-1'), evidence = x.get('input').value;
  fail = true; x.get('evaluate').click();
  assert.equal(x.get('raw').textContent, 'No receipt yet.');
  assert.equal(x.get('export').disabled, true);
  assert.equal(x.get('ack').checked, false);
  stale.click(); assert.equal(x.get('input').value, evidence);
  rejectRequest(Error('Synthetic connection failure')); await flush();
  stale.click(); assert.equal(x.get('input').value, evidence);
  assert.equal(x.get('export').disabled, true);
  assert.equal(x.get('review').disabled, true);
});

test('an explicitly replayed reviewed receipt is historical only when the entire requested context matches', async t => {
  const seen = [];
  const x = setup(t, base => async (kind, body) => {
    const result = await base(kind, body);
    if (kind === 'evaluate') {
      // Property order is not a different JSON input; primitive types still are.
      result.input = {records: result.input.records, mode:result.input.mode, tenant:result.input.tenant};
      seen.push(result);
    }
    return result;
  });
  await mountFlagships(x.d, x.api, () => {}, 'F07'); await batch(x);
  x.get('ack').checked = true;
  x.get('ack').dispatchEvent(new x.dom.window.Event('change'));
  x.get('review').click(); await flush();
  x.get('evaluate').click(); await flush();
  assert.equal(seen.length, 2);
  assert.equal(seen[1].receiptId, seen[0].receiptId);
  assert.equal(seen[1].replayed, true);
  assert.equal(x.get('ack').checked, false);
  assert.equal(x.get('review').disabled, true);
  assert.equal(x.get('export').disabled, false);
  assert.match(x.get('raw').textContent, /duplicate_review_queue/);
});

test('review and export reject substituted immutable receipt fields or reviewer evidence', async t => {
  for (const phase of ['review','export']) {
    const mutations = ['receiptId','toolId','input','sourceHash','result','created','externalActions','scope','review'];
    if (phase === 'export') mutations.push('format','authority');
    for (const field of mutations) {
      await t.test(phase + '/' + field, async t => {
        let downloads = 0;
        const x = setup(t, base => async (kind, body) => {
          const result = await base(kind, body);
          if (kind === phase) {
            if (field === 'receiptId') result.receiptId = 'foreign-receipt';
            if (field === 'toolId') result.toolId = 'F03';
            if (field === 'input') result.input.tenant = 'foreign-tenant';
            if (field === 'sourceHash') result.sourceHash = '0'.repeat(64);
            if (field === 'result') result.result.queue[0].reasons = ['substituted_decision'];
            if (field === 'created') result.created = '2030-01-01T00:00:00.000Z';
            if (field === 'externalActions') result.externalActions = false;
            if (field === 'scope') result.scope = 'Substituted scope';
            if (field === 'review') result.review = {actor:'Foreign analyst'};
            if (field === 'format') result.format = 'unrelated-export/v1';
            if (field === 'authority') result.authority = 'operational_merge_authority';
          }
          return result;
        });
        await mountFlagships(x.d, x.api, () => { downloads++; }, 'F07'); await batch(x);
        x.get('ack').checked = true;
        x.get('ack').dispatchEvent(new x.dom.window.Event('change'));
        x.get('review').click(); await flush();
        if (phase === 'export') {
          assert.equal(x.get('export').disabled, false);
          x.get('export').click(); await flush();
        }
        assert.match(x.get('notice').textContent, /does not match|does not match the requested/);
        assert.equal(downloads, 0);
        assert.equal(x.get('export').disabled, true);
        assert.equal(x.get('review').disabled, true);
        assert.equal(x.get('ack').checked, false);
        assert.equal(x.get('raw').textContent, 'No receipt yet.');
        assert.equal(x.get('details').querySelector('[data-inspect-pair]'), null);
        assert.equal(JSON.parse(x.get('input').value).tenant, 'demo');
      });
    }
  }
});

test('in-place API alias mutation cannot replace the context captured before review or export', async t => {
  for (const phase of ['review','export']) {
    await t.test(phase, async t => {
      let alias, downloads = 0;
      const x = setup(t, base => async (kind, body) => {
        const result = await base(kind, body);
        if (kind === 'evaluate' || (kind === 'review' && phase === 'export')) alias = result;
        if (kind === phase) {
          alias.input.tenant = 'foreign-alias';
          Object.assign(alias, {review:result.review});
          if (phase === 'export') Object.assign(alias, {format:result.format, authority:result.authority});
          return alias;
        }
        return result;
      });
      await mountFlagships(x.d, x.api, () => { downloads++; }, 'F07'); await batch(x);
      const stale = pairButton(x, 'merge-1');
      x.get('ack').checked = true;
      x.get('ack').dispatchEvent(new x.dom.window.Event('change'));
      x.get('review').click(); await flush();
      if (phase === 'export') { x.get('export').click(); await flush(); }
      stale.click();
      assert.equal(downloads, 0);
      assert.equal(x.get('export').disabled, true);
      assert.equal(x.get('raw').textContent, 'No receipt yet.');
      assert.equal(JSON.parse(x.get('input').value).tenant, 'demo');
    });
  }
});

test('matching idempotent reviewer replay and reviewed export preserve the exact local analysis', async t => {
  let downloaded;
  const x = setup(t, base => async (kind, body) => {
    const result = await base(kind, body);
    return kind === 'review' ? base(kind, body) : result;
  });
  await mountFlagships(x.d, x.api, result => { downloaded = result; }, 'F07'); await batch(x);
  x.get('actor').value = '  Current analyst  ';
  x.get('ack').checked = true;
  x.get('ack').dispatchEvent(new x.dom.window.Event('change'));
  x.get('review').click(); await flush();
  assert.equal(x.get('export').disabled, false);
  x.get('export').click(); await flush();
  assert.equal(downloaded.input.tenant, 'demo');
  assert.equal(downloaded.review.actor, 'Current analyst');
  assert.equal(downloaded.format, 'portfolio-flagship-analysis/v1');
  assert.equal(downloaded.authority, 'reviewed_local_analysis_only');
  assert.equal(downloaded.externalActions, 0);
  assert.equal(x.get('export').disabled, false);
});
