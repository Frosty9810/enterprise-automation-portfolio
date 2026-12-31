import { crmDuplicateReviewFixture } from './crm-duplicate-fixture.mjs';

export async function mountFlagships(document, api, download, initialId = 'F01') {
    const $ = id => document.getElementById(id);
    const node = (tag, text, className) => Object.assign(document.createElement(tag), { textContent: text, ...className ? { className } : {} });
    let projects = [], selected = null, receipt = null, report = null, busy = false, loading = false, generation = 0;
    const fmt = value => typeof value === 'object' ? JSON.stringify(value) : String(value ?? '—');
    function table(headers, rows) { const t = document.createElement('table'), head = document.createElement('tr'); headers.forEach(h => head.append(node('th', h))); t.append(head); for (const row of rows) {
        const tr = document.createElement('tr');
        row.forEach(value => tr.append(node('td', fmt(value))));
        t.append(tr);
    } return t; }
    function controls() { $('input').disabled = loading; $('evaluate').disabled = busy || loading || !selected; $('runAll').disabled = busy || loading; $('reset').disabled = busy || !selected; $('review').disabled = busy || loading || !receipt || !!receipt.review || !$('ack').checked || !$('actor').value.trim(); $('export').disabled = busy || loading || !receipt?.review;
        $('batchExample').hidden = selected?.id !== 'F07';
        $('batchExample').disabled = busy || loading || selected?.id !== 'F07';
        for (const button of document.querySelectorAll('[data-inspect-pair]')) button.disabled = busy || loading || button.dataset.invalidPair === 'true';
    }
    function setEvidence(value, message) {
        generation++; receipt = null; $('ack').checked = false;
        $('input').value = JSON.stringify(value, null, 2);
        render(); $('notice').textContent = message;
    }
    function canonicalJson(value) {
        if (value === null || typeof value === 'string' || typeof value === 'boolean') return JSON.stringify(value);
        if (typeof value === 'number' && Number.isFinite(value)) return JSON.stringify(value);
        if (Array.isArray(value)) return '[' + value.map(canonicalJson).join(',') + ']';
        if (value && typeof value === 'object') return '{' + Object.keys(value).sort().map(key => JSON.stringify(key) + ':' + canonicalJson(value[key])).join(',') + '}';
        throw Error('The returned evidence is not valid finite JSON. Reevaluate the current input.');
    }
    function matchesEvaluation(result, context) {
        return result && typeof result.receiptId === 'string' && result.receiptId.trim().length > 0 &&
            result.toolId === context.toolId && result.sourceHash === context.sourceHash &&
            canonicalJson(result.input) === context.input && result.result && typeof result.result === 'object' && !Array.isArray(result.result) &&
            (result.review === null || (result.replayed === true && typeof result.review?.actor === 'string' && result.review.actor.trim().length > 0));
    }
    function receiptContext(value) {
        const fields = ['receiptId', 'toolId', 'input', 'sourceHash', 'result', 'created', 'externalActions', 'scope'];
        return canonicalJson(Object.fromEntries(fields.map(field => [field, value[field]])));
    }
    function pairInput(saved, ids, revisions) {
        const input = saved?.input;
        if (saved?.toolId !== 'F07' || input?.mode !== 'review_batch' ||
            typeof input.tenant !== 'string' || !input.tenant.trim() || !Array.isArray(input.records) ||
            !Array.isArray(ids) || ids.length !== 2 || ids.some(id => typeof id !== 'string' || !id) || new Set(ids).size !== 2 ||
            !Array.isArray(revisions) || revisions.length !== 2) return null;
        const records = [];
        for (let index = 0; index < 2; index++) {
            const matches = input.records.filter(record => record?.id === ids[index]);
            if (matches.length !== 1 || matches[0].tenant !== input.tenant ||
                !Number.isSafeInteger(revisions[index]) || revisions[index] < 1 || matches[0].revision !== revisions[index]) return null;
            records.push(structuredClone(matches[0]));
        }
        const email = typeof records[0].email === 'string' ? records[0].email.trim().toLowerCase() : '';
        if (!email || typeof records[1].email !== 'string' || records[1].email.trim().toLowerCase() !== email) return null;
        // A valid pair must be the complete group from the saved batch. Two valid
        // members of a larger held cluster cannot silently exclude its conflicts.
        const group = input.records.filter(record => record?.tenant === input.tenant && typeof record.email === 'string' && record.email.trim().toLowerCase() === email);
        if (group.length !== 2 || group.some(record => !ids.includes(record.id))) return null;
        return { tenant: input.tenant, records, keepId: ids[0], duplicateId: ids[1], mode: 'preview' };
    }
    function duplicateQueue(box, result) {
        const saved = receipt, revision = generation;
        if (!Array.isArray(result.queue)) { box.append(node('p', 'Candidate evidence unavailable. Reevaluate the batch before selecting records.')); return; }
        box.append(node('p', `${result.scannedRecords} records checked · ${result.candidatePairs} ${result.candidatePairs === 1 ? 'pair preview' : 'pair previews'} · ${result.holds} ${result.holds === 1 ? 'hold' : 'holds'}`, 'duplicate-counts'));
        box.append(node('p', `${result.excludedForeign} outside this tenant · ${result.missingEmail} without an address · ${result.unmatched} unmatched`, 'small'));
        box.append(node('p', 'Inspect a pair to load its two saved records. Run the preview again before acknowledging anything. Larger groups stay together for a steward.', 'duplicate-guidance'));
        const queue = node('div', '', 'duplicate-queue');
        for (const row of result.queue) {
            const card = node('article', '', 'duplicate-card');
            if (!row || !Array.isArray(row.recordIds) || !row.recordIds.length || row.recordIds.some(id => typeof id !== 'string' || !id) ||
                !Array.isArray(row.reasons) || row.reasons.some(reason => typeof reason !== 'string') ||
                !['merge_preview', 'stewardship_hold'].includes(row.action)) {
                card.append(node('h4', 'Candidate evidence unavailable'), node('p', 'Reevaluate the batch before selecting records.'));
                queue.append(card); continue;
            }
            card.append(node('h4', row.recordIds.join(' + ')), node('strong', row.action === 'merge_preview' ? 'Pair ready to inspect' : 'Stewardship hold'));
            card.append(node('p', row.reasons.length ? row.reasons.map(reason => reason.replaceAll('_', ' ')).join(' · ') : 'Identity and protected fields agree.'));
            if (Array.isArray(row.expectedRevisions)) card.append(node('p', 'Expected revisions: ' + row.expectedRevisions.join(' / '), 'small'));
            if (Array.isArray(row.fillFields) && row.fillFields.length) card.append(node('p', 'Fields the preview could fill: ' + row.fillFields.join(', '), 'small'));
            if (row.recordIds.length === 2) {
                const ids = [...row.recordIds], revisions = Array.isArray(row.expectedRevisions) ? [...row.expectedRevisions] : [];
                const inspect = node('button', 'Inspect pair', 'secondary');
                inspect.dataset.inspectPair = 'true';
                inspect.dataset.invalidPair = String(!pairInput(saved, ids, revisions));
                inspect.addEventListener('click', () => {
                    if (busy || loading || selected?.id !== 'F07' || receipt !== saved || generation !== revision) return;
                    const input = pairInput(saved, ids, revisions);
                    if (!input) { $('notice').textContent = 'This pair no longer matches its saved tenant and revisions. Reevaluate the batch.'; return; }
                    setEvidence(input, 'Two saved records loaded for a read-only preview. Run this system to inspect the pair; previous acknowledgement was cleared.');
                    $('input').focus();
                });
                card.append(inspect);
            } else card.append(node('p', 'Manual review required. No pair is selected from this group.', 'small'));
            queue.append(card);
        }
        if (!result.queue.length) queue.append(node('p', 'No duplicate groups were found in this batch.'));
        box.append(queue);
    }
    function render() {
        document.querySelector('.lab-grid').classList.toggle('explorer-layout', selected?.id === 'F06');
        $('projects').replaceChildren();
        for (const p of projects) {
            const b = node('button', '', `project${selected?.id === p.id ? ' active' : ''}`), checked = report?.results.find(r => r.id === p.id);
            b.append(node('span', p.id + ' / LOCAL BUILD'), node('strong', p.title), node('small', checked ? (checked.passed ? 'Cross-check passed' : 'Needs attention') : p.discipline));
            b.addEventListener('click', () => select(p.id));
            $('projects').append(b);
        }
        $('summary').replaceChildren();
        $('details').replaceChildren();
        $('raw').textContent = receipt ? JSON.stringify(receipt.result, null, 2) : 'No receipt yet.';
        if (!receipt)
            $('summary').textContent = loading ? 'Loading the current fixture…' : 'Run this system to inspect its result.';
        else {
            const r = receipt.result, action = r.action ?? r.decision?.action ?? (r.passed === true ? 'local_flow_completed' : 'local_analysis');
            $('summary').append(node('strong', action.replaceAll('_', ' ')), node('p', r.scope ?? 'Synthetic local result.'));
            detail(r);
        }
        $('report').replaceChildren();
        if (report) {
            $('checked').textContent = report.passedProjects + '/12';
            $('checkCount').textContent = report.passedChecks + '/' + report.totalChecks;
            for (const r of report.results) {
                const row = node('div', '', 'result-row');
                row.append(node('span', r.id + ' · ' + r.title), node('strong', r.passed ? 'PASS' : 'REVIEW'));
                $('report').append(row);
            }
        }
        else
            $('report').textContent = 'Cross-check all twelve to inspect distinct expected domain results and adverse boundaries.';
        controls();
    }
    function detail(r) {
        const box = $('details'), id = selected.id;
        if (id === 'F01')
            box.append(table(['Object', 'State', 'Local effects'], r.results.map(x => [x.before.object, x.status, x.localEffects])));
        if (id === 'F02')
            box.append(table(['Transition', 'Status', 'Effects'], [['Before recovery', r.beforeRecovery.status, r.beforeRecovery.localEffects], ['After recovery', r.afterRecovery.status, r.afterRecovery.localEffects]]));
        if (id === 'F03') {
            if (r.retrievalPolicy) {
                const label = r.retrievalPolicy.intent?.replaceAll('_', ' ') ?? 'question held';
                box.append(node('p', 'Scoped retrieval: ' + label + ' / ' + r.retrievalPolicy.reason.replaceAll('_', ' ')));
            }
            box.append(node('p', r.answer, 'quote'));
            box.append(table(['Source', 'Exact excerpt hash'], r.citationEvidence.map(c => [c.id, c.sha256.slice(0, 16)])));
            box.append(table(['Excluded source', 'Reason'], r.excluded.map(c => [c.id, c.reason])));
        }
        if (id === 'F04') {
            box.append(node('p', `${r.spentScenarioUnits}/${r.budgetUnits} synthetic units · ${r.passed}/${r.total} labeled fixture checks`));
            box.append(table(['Case', 'Route', 'Fixture check'], r.trials.map(t => [t.id, t.route, t.passed ? 'pass' : 'review'])));
            const excluded = r.trials.flatMap(t => t.excludedSources.map(source => [t.id, source.id, source.reason]));
            if (excluded.length) box.append(table(['Case', 'Excluded source', 'Reason'], excluded));
        }
        if (id === 'F05') {
            const x = receipt.input;
            box.append(table(['Quantity', 'Invoice', 'Purchase / receipt'], [['Units', x.invoice.quantity, x.purchase.po_quantity + ' / ' + x.purchase.received_quantity], ['Unit price', x.invoice.unit_price, x.purchase.po_unit_price], ['Tax', x.invoice.tax, x.purchase.expected_tax]]));
            box.append(node('p', r.decision.reasons.length ? r.decision.reasons.join(' · ') : 'All supplied match controls passed. Payment release remains disabled.'));
        }
        if (id === 'F06') {
            const observed = new Map(r.observed.map(row => [row.toolId, row]));
            box.append(node('p', 'Evidence snapshot · ' + r.capturedAt, 'small'));
            box.append(node('p', 'Authored wiring describes the intended connection. Saved evaluations below are local execution evidence, checked against the listed source at capture time. A current source file alone does not prove execution.', 'architecture-intro'));
            for (const n of r.nodes) {
                const b = node('div', '', 'architecture-node');
                const saved = observed.get(n.id), state = !saved ? 'missing' : saved.sourceCurrent && n.sourceCurrent ? 'current' : 'stale';
                b.append(node('strong', n.id + ' · ' + n.title), node('p', 'Authored wiring → durable analysis receipt', 'small'));
                const evidence = node('section', '', 'architecture-evidence');
                evidence.dataset.evidenceState = state;
                evidence.append(node('strong', state === 'missing' ? 'No saved evaluation' : state === 'stale' ? 'Stale execution evidence' : 'Current execution evidence'));
                if (saved) {
                    const metadata = document.createElement('dl');
                    for (const [label, value] of [['Receipt', saved.receiptId], ['Saved at (UTC)', saved.created], ['Executed source SHA-256', saved.sourceHash], ['Current source SHA-256', saved.currentSourceHash], ['Result SHA-256', saved.resultHash]])
                        metadata.append(node('dt', label), node('dd', value));
                    evidence.append(metadata);
                    if (state === 'stale') evidence.append(node('p', 'Reevaluate this system before using its result as current evidence. The old receipt remains historical analysis.', 'small'));
                } else evidence.append(node('p', 'The source is inspectable, but no local run was saved for this system when this map was captured.', 'small'));
                b.append(evidence);
                const files = document.createElement('details');
                files.className = 'architecture-files';
                files.append(node('summary', `${n.sources.length} listed source and test files · ${n.sourceCurrent ? 'current at capture' : 'restart required'}`));
                for (const s of n.sources) {
                    const item = node('div', '', 'architecture-file'), a = node('a', s.path);
                    a.href = s.url;
                    item.append(a, node('small', s.role + ' · SHA-256 ' + s.sha256));
                    files.append(item);
                }
                const explore = node('button', 'Explore this system', 'secondary');
                explore.addEventListener('click', () => select(n.id));
                b.append(files, explore);
                box.append(b);
            }
            box.append(node('p', r.observed.length + ' systems have a saved evaluation in this snapshot. This is not a distributed trace or proof of live provider execution.', 'small'));
        }
        if (id === 'F07') {
            if (r.action === 'duplicate_review_queue') duplicateQueue(box, r);
            else {
                if (receipt.input.mode === 'preview' && r.action === 'merge_preview') {
                    const survivor = receipt.input.records.find(record => record.id === r.plan.keepId);
                    box.append(node('p', 'Read-only pair preview. These fields have not been applied.', 'duplicate-guidance'));
                    const fields = Object.entries(r.plan.patch);
                    box.append(fields.length ? table(['Field', 'Current survivor', 'Proposed fill'], fields.map(([field, value]) => [field, survivor[field] || 'Empty', value])) : node('p', 'No editable fields need filling.'));
                }
                if (receipt.input.mode === 'preview') box.append(node('p', 'Protected fields retained: ' + r.plan.protectedFields.join(', '), 'small'));
                else box.append(table(['Record', 'Before', 'Applied / restored'], [['Survivor company', r.before?.find(x => x.id === r.plan.keepId)?.company ?? 'Not applied', r.after?.find(x => x.id === r.plan.keepId)?.company ?? r.action], ['Protected fields', r.plan.protectedFields.join(', '), r.restored ? 'Restored exactly' : 'No reversal applied']]));
                box.append(node('p', r.reasons.join(' · ') || 'Exact identity and protected fields checked.'));
            }
        }
        if (id === 'F08')
            box.append(table(['Policy state', 'Reasons'], [[r.decision.action, r.decision.reasons.join(' · ') || 'Protected facts retained']]));
        if (id === 'F09') {
            const scope = r.eventScope === 'subject_bound' ? 'Subject-bound events' : 'Caller pre-scoped events';
            box.append(node('p', scope + ' · ' + r.personId + ' · ' + r.channel + ' / ' + r.purpose));
            box.append(table(['Decision cutoff', 'Reason', 'Latest event'], [[r.asOf, r.reason.replaceAll('_', ' '), r.latestEvent]]));
        }
        if (id === 'F10') {
            box.append(node('p', `Draft $${(r.amountCents / 100).toFixed(2)} USD · next adjustment $${(r.nextInvoiceAdjustmentCents / 100).toFixed(2)} USD`));
            box.append(table(['Journal account', 'Debit cents', 'Credit cents'], r.journal.map(j => [j.account, j.debitCents, j.creditCents])));
            box.append(node('p', r.balanced ? 'Draft journal balances. No invoice issued.' : 'Unbalanced draft.'));
        }
        if (id === 'F11') {
            box.append(table(['Slot', 'UTC start', 'Decision'], r.decisions.map(d => [d.id, d.startUTC, d.action])));
            box.append(node('h4', 'Separate local reservation exercise'));
            box.append(node('p', r.reservationExercise.scope, 'small'));
            box.append(table(['Fixed-calendar step', 'Local result', 'New local effects'], r.reservationExercise.steps.map(step => [step.step, step.action, step.newLocalEffects])));
            box.append(node('p', `${r.reservationExercise.activeReservations} active local reservation · ${r.reservationExercise.auditEvents} audit events · 0 external actions`, 'small'));
        }
        if (id === 'F12')
            box.append(table(['Regression case', 'Reference', 'Candidate'], r.cases.map(c => [c.id, c.reference.kind === 'value' ? c.reference.value : 'reject', c.passed ? 'matches' : fmt(c.actual)])));
    }
    async function select(id) { const p = projects.find(p => p.id === id); if (!p)
        return; const revision = ++generation; selected = p; receipt = null; loading = true; $('ack').checked = false; $('input').value = ''; $('discipline').textContent = p.discipline; $('title').textContent = p.title; $('problem').textContent = p.problem; $('deepLink').hidden = !p.deepLink; if (p.deepLink)
        $('deepLink').href = p.deepLink; $('sourceHash').textContent = 'Source ' + p.source.hash + ' · ' + (p.sourceCurrent ? 'current at startup' : 'restart required'); $('sources').replaceChildren(...p.sources.map(s => { const li = document.createElement('li'), a = node('a', s.name); a.href = s.url; li.append(a); return li; })); render(); try {
        const value = await api('example', id);
        if (revision !== generation)
            return;
        $('input').value = JSON.stringify(value, null, 2);
        $('notice').textContent = 'Fixture ready.';
    }
    catch (error) {
        if (revision === generation)
            $('notice').textContent = error.message;
    }
    finally {
        if (revision === generation) {
            loading = false;
            render();
        }
    } }
    async function act(kind) { if (busy)
        return; const revision = generation; busy = true; if (kind === 'evaluate') { receipt = null; $('ack').checked = false; render(); } else controls(); $('notice').textContent = 'Executing local source…'; try {
        const body = kind === 'evaluate' ? { toolId: selected.id, input: JSON.parse($('input').value) } : kind === 'run-all' ? {} : { receiptId: receipt.receiptId, actor: $('actor').value };
        const expected = kind === 'evaluate' ? {toolId: selected.id, sourceHash: selected.source.hash, input: canonicalJson(body.input)} :
            kind === 'review' || kind === 'export' ? {receipt: receiptContext(receipt), review: canonicalJson(receipt.review), actor: body.actor.trim()} : null;
        const result = await api(kind, body);
        if (revision !== generation)
            return;
        if (kind === 'evaluate' && !matchesEvaluation(result, expected))
            throw Error('The returned receipt does not match the requested system, input and source. Reevaluate the current evidence.');
        if ((kind === 'review' || kind === 'export') && receiptContext(result) !== expected.receipt)
            throw Error('The returned analysis does not match the selected receipt. Reevaluate the current evidence.');
        if (kind === 'review' && canonicalJson(result.review) !== canonicalJson({actor: expected.actor}))
            throw Error('The returned reviewer does not match the requested acknowledgement. Reevaluate the current evidence.');
        if (kind === 'export' && (canonicalJson(result.review) !== expected.review || result.format !== 'portfolio-flagship-analysis/v1' || result.authority !== 'reviewed_local_analysis_only'))
            throw Error('The export does not match the reviewed local analysis. Reevaluate the current evidence.');
        if (kind === 'run-all') {
            report = result;
            $('notice').textContent = result.passed ? `${result.passedProjects}/12 projects and ${result.passedChecks}/${result.totalChecks} checks passed.` : 'Cross-check exposed a failure; inspect the report.';
        }
        else if (kind === 'export') {
            download(JSON.parse(canonicalJson(result)));
            $('notice').textContent = 'Reviewed local analysis exported.';
        }
        else {
            receipt = JSON.parse(canonicalJson(result));
            $('notice').textContent = kind === 'review' ? 'Analysis acknowledged; no operational authority granted.' : 'Source executed. Inspect the decision and source evidence.';
        }
    }
    catch (error) {
        if (revision === generation) {
            if (['evaluate', 'review', 'export'].includes(kind)) { receipt = null; $('ack').checked = false; }
            $('notice').textContent = error.message;
        }
    }
    finally {
        busy = false;
        render();
    } }
    for (const kind of ['evaluate', 'review', 'export'])
        $(kind).addEventListener('click', () => act(kind));
    $('runAll').addEventListener('click', () => act('run-all'));
    $('reset').addEventListener('click', () => select(selected.id));
    $('batchExample').addEventListener('click', () => {
        if (busy || loading || selected?.id !== 'F07') return;
        setEvidence(structuredClone(crmDuplicateReviewFixture), 'Synthetic batch loaded. Run this system to review candidates and holds; no merge or review was performed.');
    });
    $('ack').addEventListener('change', controls);
    $('actor').addEventListener('input', controls);
    $('input').addEventListener('input', () => { generation++; receipt = null; $('ack').checked = false; render(); $('notice').textContent = 'Input changed; run the current evidence again.'; });
    try {
        projects = (await api('catalog')).projects;
        await select(projects.some(p => p.id === initialId) ? initialId : 'F01');
    }
    catch (error) {
        $('notice').textContent = error.message;
    }
}
if (typeof document !== 'undefined')
    mountFlagships(document, async (kind, body) => { const path = '/api/flagships/' + kind + (kind === 'example' ? '/' + encodeURIComponent(body) : ''); const response = await fetch(path, kind === 'catalog' || kind === 'example' ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Demo-Client': 'local-showcase' }, body: JSON.stringify(body) }); const result = await response.json(); if (!response.ok)
        throw Error(result.error || 'Local request failed'); return result; }, result => { const url = URL.createObjectURL(new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' })); const link = document.createElement('a'); link.href = url; link.download = result.toolId + '-analysis.json'; link.click(); URL.revokeObjectURL(url); }, new URLSearchParams(location.search).get('project') || location.hash.slice(1));
