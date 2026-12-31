import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import { JSDOM } from 'jsdom';
import { mountSalesforce } from './salesforce-ui.mjs';
import { salesforceDesk, salesforceScope } from './salesforce-core.mjs';
const flush = () => new Promise(r => setImmediate(r));
function setup(source) {
    const dom = new JSDOM(readFileSync(new URL('./salesforce.html', import.meta.url), 'utf8'));
    const db = new DatabaseSync(':memory:'), desk = salesforceDesk(db, source);
    let exported;
    const api = async (kind, body) => {
        if (kind === 'config')
            return { scope: salesforceScope };
        if (kind === 'start')
            return desk.start(body.scenario);
        if (kind === 'full-run')
            return desk.fullRun();
        if (kind === 'state')
            return desk.state(body.runId);
        if (kind === 'evaluate')
            return desk.submit(body.runId, desk.event(body.runId, body.recordId));
        if (kind === 'change')
            return desk.simulateChange(body.runId, body.recordId);
        if (kind === 'review')
            return desk.review(body.receiptId, body.profile);
        if (kind === 'execute')
            return desk.execute(body.receiptId, body.outcome);
        if (kind === 'reconcile')
            return desk.reconcile(body.receiptId);
        if (kind === 'export')
            return desk.export(body.receiptId);
        throw Error('Unknown action');
    };
    return { dom, db, desk, api, d: dom.window.document, download: x => { exported = x; }, exported: () => exported, close: () => { dom.window.close(); db.close(); } };
}
test('full UI run shows three actual confirmations and permits receipt export', async () => {
    const x = setup();
    try {
        await mountSalesforce(x.d, x.api, x.download);
        assert.equal(x.d.querySelectorAll('.record').length, 3);
        assert.equal(x.d.getElementById('confirmed').textContent, '0');
        x.d.getElementById('full').click();
        await flush();
        assert.equal(x.d.getElementById('confirmed').textContent, '3');
        assert.match(x.d.getElementById('notice').textContent, /3\/3 workflows confirmed/);
        assert.equal(x.d.getElementById('export').disabled, false);
        x.d.getElementById('export').click();
        await flush();
        assert.equal(x.exported().externalActions, 0);
        assert.equal(x.exported().status, 'completed');
        const lead = [...x.d.querySelectorAll('.record')].find(b => b.textContent.includes('LEAD'));
        lead.click();
        assert.match(x.d.getElementById('result').textContent, /005000000000002/);
    }
    finally {
        x.close();
    }
});
test('review acknowledgement, read-only rejection and uncertain recovery are visible', async () => {
    const x = setup();
    try {
        await mountSalesforce(x.d, x.api, x.download);
        x.d.getElementById('evaluate').click();
        await flush();
        assert.equal(x.d.getElementById('review').disabled, true);
        x.d.getElementById('ack').checked = true;
        x.d.getElementById('ack').dispatchEvent(new x.dom.window.Event('change'));
        x.d.getElementById('profile').value = 'analyst-readonly';
        x.d.getElementById('review').click();
        await flush();
        assert.match(x.d.getElementById('notice').textContent, /cannot approve/);
        x.d.getElementById('profile').value = 'revops-reviewer';
        x.d.getElementById('review').click();
        await flush();
        assert.equal(x.d.getElementById('execute').disabled, false);
        x.d.getElementById('outcome').value = 'timeout_after';
        x.d.getElementById('execute').click();
        await flush();
        assert.equal(x.d.getElementById('execute').disabled, true);
        assert.equal(x.d.getElementById('export').disabled, true);
        assert.equal(x.d.getElementById('reconcile').disabled, false);
        x.d.getElementById('reconcile').click();
        await flush();
        assert.equal(x.d.getElementById('confirmed').textContent, '1');
        assert.match(x.d.getElementById('history').textContent, /existing update reconciled/);
    }
    finally {
        x.close();
    }
});
test('scenario changes and operator changes invalidate visible approval', async () => {
    const x = setup();
    try {
        await mountSalesforce(x.d, x.api, x.download);
        x.d.getElementById('evaluate').click();
        await flush();
        x.d.getElementById('ack').checked = true;
        x.d.getElementById('ack').dispatchEvent(new x.dom.window.Event('change'));
        x.d.getElementById('review').click();
        await flush();
        x.d.getElementById('change').click();
        await flush();
        assert.equal(x.d.getElementById('ack').checked, false);
        assert.equal(x.d.getElementById('execute').disabled, true);
        x.d.getElementById('scenario').value = 'field_denied';
        x.d.getElementById('scenario').dispatchEvent(new x.dom.window.Event('change'));
        assert.equal(x.d.getElementById('evaluate').disabled, true);
        x.d.getElementById('start').click();
        await flush();
        x.d.getElementById('evaluate').click();
        await flush();
        assert.match(x.d.getElementById('result').textContent, /field_write_permission_denied/);
        assert.equal(x.d.getElementById('review').disabled, true);
    }
    finally {
        x.close();
    }
});
test('late evaluations do not restore receipts after scenario changes', async () => {
    const x = setup();
    let release;
    try {
        const api = async (kind, body) => kind === 'evaluate' ? new Promise(r => { release = async () => r(await x.api(kind, body)); }) : x.api(kind, body);
        await mountSalesforce(x.d, api, x.download);
        x.d.getElementById('evaluate').click();
        await flush();
        x.d.getElementById('scenario').value = 'stale_event';
        x.d.getElementById('scenario').dispatchEvent(new x.dom.window.Event('change'));
        await release();
        await flush();
        assert.equal(x.d.getElementById('review').disabled, true);
        assert.equal(x.d.getElementById('execute').disabled, true);
        assert.equal(x.d.getElementById('export').disabled, true);
        assert.equal(x.d.querySelectorAll('.record').length, 0);
    }
    finally {
        x.close();
    }
});

test('operator queue follows review, uncertainty and completion without granting an action', async () => {
    const x = setup();
    try {
        await mountSalesforce(x.d, x.api, x.download);
        assert.match(x.d.getElementById('queue').textContent, /Evaluate a record/);
        x.d.getElementById('evaluate').click();
        await flush();
        assert.match(x.d.getElementById('queue').textContent, /Review proposed fields/);
        x.d.querySelector('#queue button').click();
        assert.equal(x.d.getElementById('ack').checked, false);
        assert.equal(x.d.getElementById('review').disabled, true);
        x.d.getElementById('ack').checked = true;
        x.d.getElementById('ack').dispatchEvent(new x.dom.window.Event('change'));
        x.d.getElementById('review').click();
        await flush();
        x.d.getElementById('outcome').value = 'timeout_after';
        x.d.getElementById('execute').click();
        await flush();
        assert.match(x.d.getElementById('queue').textContent, /Reconcile saved update/);
        assert.equal(x.d.getElementById('execute').disabled, true);
        x.d.getElementById('reconcile').click();
        await flush();
        assert.match(x.d.getElementById('queue').textContent, /Completed history/);
    } finally {
        x.close();
    }
});

for (const status of ['pending_review', 'reviewed', 'retryable']) {
    test(`inspecting a stale ${status} proposal cannot restore review or apply`, async () => {
        const x = setup();
        try {
            await mountSalesforce(x.d, x.api, x.download);
            x.d.getElementById('evaluate').click();
            await flush();
            if (status !== 'pending_review') {
                x.d.getElementById('ack').checked = true;
                x.d.getElementById('ack').dispatchEvent(new x.dom.window.Event('change'));
                x.d.getElementById('review').click();
                await flush();
            }
            if (status === 'retryable') {
                x.d.getElementById('outcome').value = 'timeout_before';
                x.d.getElementById('execute').click();
                await flush();
                assert.equal(x.d.getElementById('execute').disabled, false);
            }
            x.d.getElementById('change').click();
            await flush();
            x.d.querySelector('#queue button').click();
            assert.match(x.d.getElementById('queue').textContent, /Reevaluate current evidence/);
            x.d.getElementById('ack').checked = true;
            x.d.getElementById('ack').dispatchEvent(new x.dom.window.Event('change'));
            for (const action of ['review', 'execute', 'reconcile', 'export'])
                assert.equal(x.d.getElementById(action).disabled, true, action);
            x.d.getElementById('evaluate').click();
            await flush();
            assert.match(x.d.getElementById('result').textContent, /pending review/);
            assert.equal(x.d.getElementById('ack').checked, false);
            assert.equal(x.d.getElementById('review').disabled, true);
            assert.equal(x.d.getElementById('execute').disabled, true);
        } finally { x.close(); }
    });
}

for (const status of ['pending_review', 'reviewed', 'retryable', 'uncertain', 'completed']) {
    test(`policy drift blocks actions when inspecting a saved ${status} receipt`, async () => {
        let source = 'source-v1';
        const x = setup(() => source);
        try {
            await mountSalesforce(x.d, x.api, x.download);
            const object = x.d.getElementById('record-title').textContent.split(' / ')[0];
            x.d.getElementById('evaluate').click();
            await flush();
            if (status !== 'pending_review') {
                x.d.getElementById('ack').checked = true;
                x.d.getElementById('ack').dispatchEvent(new x.dom.window.Event('change'));
                x.d.getElementById('review').click();
                await flush();
            }
            if (['retryable', 'uncertain', 'completed'].includes(status)) {
                x.d.getElementById('outcome').value = status === 'retryable' ? 'timeout_before' : status === 'uncertain' ? 'timeout_after' : 'success';
                x.d.getElementById('execute').click();
                await flush();
            }
            source = 'source-v2';
            // A new proposal refreshes the run's actual policy hash without altering
            // the first record or manufacturing an updated saved receipt.
            x.d.querySelectorAll('.record')[1].click();
            x.d.getElementById('evaluate').click();
            await flush();
            const row = [...x.d.querySelectorAll('#queue article')].find(item => item.querySelector('strong').textContent.startsWith(object + ' ·'));
            assert.match(row.textContent, /source changed/);
            row.querySelector('button').click();
            x.d.getElementById('ack').checked = true;
            x.d.getElementById('ack').dispatchEvent(new x.dom.window.Event('change'));
            for (const action of ['review', 'execute', 'reconcile', 'export'])
                assert.equal(x.d.getElementById(action).disabled, true, action);
        } finally { x.close(); }
    });
}

test('completed history still permits harmless replay and export after later record changes', async () => {
    const x = setup();
    try {
        await mountSalesforce(x.d, x.api, x.download);
        x.d.getElementById('full').click();
        await flush();
        const object = x.d.getElementById('record-title').textContent.split(' / ')[0];
        x.d.getElementById('change').click();
        await flush();
        const row = [...x.d.querySelectorAll('#queue article')].find(item => item.querySelector('strong').textContent.startsWith(object + ' ·'));
        row.querySelector('button').click();
        assert.equal(x.d.getElementById('execute').disabled, false);
        assert.equal(x.d.getElementById('export').disabled, false);
        x.d.getElementById('execute').click();
        await flush();
        assert.match(x.d.getElementById('notice').textContent, /no repeated update/);
        x.d.getElementById('export').click();
        await flush();
        assert.equal(x.exported().localEffects, 1);
        assert.equal(x.exported().attempts, 1);
        assert.equal(x.exported().currentRecord.revision, x.exported().expectedRevision + 2);
    } finally { x.close(); }
});
