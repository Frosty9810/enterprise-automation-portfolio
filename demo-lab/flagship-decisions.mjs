import { createHash } from 'node:crypto';
import { extractAnswer, validateAnswer } from './engineering-evals.mjs';
import { extractScopedSupportAnswer, scopedIntentPolicy } from './support-intent-policy.mjs';
const hash = x => createHash('sha256').update(JSON.stringify(x)).digest('hex');
export const text = (x, n) => { if (typeof x !== 'string' || !x.trim() || x.length > 2000)
    throw Error(n + ' must be nonempty text'); return x.trim(); };
export const integer = (x, n, min = 0) => { if (!Number.isSafeInteger(x) || x < min || x > 1e9)
    throw Error(n + ' must be a bounded integer'); return x; };
const list = (x, n) => { if (!Array.isArray(x) || x.length > 100)
    throw Error(n + ' must be an array of at most 100 entries'); return x; };
const unique = (rows) => { const ids = new Set(); for (const row of rows) {
    text(row.id, 'ID');
    if (ids.has(row.id))
        throw Error('Conflicting or duplicate ID');
    ids.add(row.id);
} };
const bool = (x, n) => { if (typeof x !== 'boolean')
    throw Error(n + ' must be boolean'); };
export function instant(x) { text(x, 'Timestamp'); const m = x.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{3}))?(Z|[+-]\d{2}:\d{2})$/); if (!m)
    throw Error('Explicit ISO timestamp offset required'); const [y, mo, d, h, mi, s] = m.slice(1, 7).map(Number); const local = new Date(Date.UTC(y, mo - 1, d, h, mi, s)); if (local.getUTCFullYear() !== y || local.getUTCMonth() !== mo - 1 || local.getUTCDate() !== d || h > 23 || mi > 59 || s > 59)
    throw Error('Invalid calendar timestamp'); if (m[8] !== 'Z') {
    const [oh, om] = m[8].slice(1).split(':').map(Number);
    if (oh > 14 || om > 59 || (oh === 14 && om !== 0))
        throw Error('Invalid timezone offset');
} const result = Date.parse(x); if (!Number.isFinite(result))
    throw Error('Invalid timestamp'); return result; }
export function supportDesk(x) {
    text(x.tenant, 'Tenant');
    text(x.query, 'Query');
    list(x.documents, 'Documents');
    unique(x.documents);
    for (const d of x.documents) {
        text(d.tenant, 'Document tenant');
        text(d.text, 'Document text');
        bool(d.approved, 'Approved');
        bool(d.instructionLike, 'Instruction marker');
        list(d.topics, 'Topics');
        d.topics.forEach(t => text(t, 'Topic'));
    }
    if (x.retrievalPolicy !== undefined && x.retrievalPolicy !== scopedIntentPolicy)
        throw Error('Unknown support retrieval policy');
    const eligible = x.documents.filter(d => !d.instructionLike);
    const { result, policy } = x.retrievalPolicy === scopedIntentPolicy
        ? extractScopedSupportAnswer(x.query, x.tenant, eligible)
        : { result: extractAnswer(x.query, x.tenant, eligible) };
    if (!validateAnswer(result, x.tenant, eligible))
        throw Error('Evidence verification failed');
    return { ...result, action: result.status === 'abstain' ? 'escalation_review' : 'answer_review', citationEvidence: result.citations.map(id => { const d = eligible.find(d => d.id === id); return { id, quote: d.text, sha256: hash(d.text) }; }), excluded: x.documents.filter(d => d.tenant !== x.tenant || !d.approved || d.instructionLike).map(d => ({ id: d.id, reason: d.tenant !== x.tenant ? 'tenant_mismatch' : !d.approved ? 'not_approved' : 'flagged_instruction_text' })), ...(policy && { retrievalPolicy: policy }), externalActions: 0, scope: policy ? 'Exact approved excerpts and explicitly scoped question forms. Topic tags and instruction markers are supplied fixtures.' : 'Exact approved excerpts and lexical retrieval. Instruction markers are supplied fixtures, not a general injection detector or semantic truth test.' };
}
export function routingLab(x) {
    text(x.datasetVersion, 'Dataset version');
    integer(x.budgetUnits, 'Budget');
    list(x.cases, 'Cases');
    unique(x.cases);
    list(x.trainingIds, 'Training IDs');
    if (x.trainingIds.some(id => x.cases.some(c => c.id === id)))
        throw Error('Evaluation/training split overlaps');
    if (!x.cases.length)
        throw Error('At least one evaluation case required');
    x.trainingIds.forEach(id => text(id, 'Training ID'));
    const trials = [], latencies = [];
    let spent = 0;
    for (const c of x.cases) {
        text(c.query, 'Query');
        text(c.tenant, 'Tenant');
        list(c.documents, 'Documents');
        unique(c.documents);
        for (const d of c.documents) {
            text(d.text, 'Source');
            text(d.tenant, 'Source tenant');
            bool(d.approved, 'Approved');
            if (Object.hasOwn(d, 'instructionLike')) bool(d.instructionLike, 'Instruction marker');
            list(d.topics, 'Topics');
            d.topics.forEach(t => text(t, 'Topic'));
        }
        const eligible = c.documents.filter(d => d.tenant === c.tenant && d.approved && d.instructionLike !== true);
        const excludedSources = c.documents.filter(d => !eligible.includes(d)).map(d => ({ id: d.id, reason: d.tenant !== c.tenant ? 'tenant_mismatch' : !d.approved ? 'not_approved' : 'flagged_instruction_text' }));
        if (c.expectedCitation !== null)
            text(c.expectedCitation, 'Expected citation');
        const start = performance.now(), trace = [];
        let selected = null, route = 'no_verified_result';
        for (const [name, proposal] of [['cheap', c.cheap], ['escalation', c.escalation]]) {
            if (!proposal)
                continue;
            integer(proposal.units, 'Scenario units', 1);
            if (spent + proposal.units > x.budgetUnits) {
                route = 'budget_stop';
                trace.push({ name, status: 'budget_stop' });
                break;
            }
            spent += proposal.units;
            const valid = validateAnswer(proposal.result, c.tenant, eligible);
            const reference = extractAnswer(c.query, c.tenant, eligible);
            const relevant = valid && JSON.stringify(proposal.result.citations) === JSON.stringify(reference.citations) && proposal.result.status === reference.status;
            trace.push({ name, status: relevant ? 'verified' : 'rejected', units: proposal.units });
            if (relevant) {
                selected = proposal.result;
                route = name;
                break;
            }
        }
        const actual = selected?.citations[0] ?? null, passed = !!selected && actual === c.expectedCitation;
        const latency = performance.now() - start;
        latencies.push(latency);
        trials.push({ id: c.id, route, selected, trace, excludedSources, passed, expectedCitation: c.expectedCitation, localDurationMs: latency });
    }
    const sorted = [...latencies].sort((a, b) => a - b), accepted = trials.filter(t => t.selected).length;
    return { action: trials.every(t => t.passed) ? 'fixture_gate_passed' : 'evaluation_review', datasetHash: hash({ version: x.datasetVersion, cases: x.cases, trainingIds: x.trainingIds }), trials, passed: trials.filter(t => t.passed).length, total: trials.length, spentScenarioUnits: spent, budgetUnits: x.budgetUnits, scenarioUnitsPerVerifiedResult: accepted ? spent / accepted : null, p50LocalMs: sorted.length ? sorted[Math.ceil(sorted.length * .5) - 1] : null, p95LocalMs: sorted.length ? sorted[Math.ceil(sorted.length * .95) - 1] : null, sampleCount: latencies.length, externalActions: 0, scope: 'Proposals and unit costs are synthetic fixtures. Instruction markers are caller supplied; absent markers are not a safety guarantee. Durations measure the local verifier, not model latency. No paid inference, empirical provider cost, blind holdout or general semantic grounding claim.' };
}
export function validateMergeRecords(records) {
    list(records, 'Records');
    unique(records);
    for (const r of records) {
        text(r.tenant, 'Record tenant');
        text(r.name, 'Name');
        text(r.owner, 'Owner');
        integer(r.revision, 'Revision', 1);
        bool(r.consent, 'Consent');
        if (typeof r.email !== 'string' || (r.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(r.email.trim())))
            throw Error('Invalid email');
        for (const field of ['company', 'phone'])
            if (typeof r[field] !== 'string' || r[field].length > 200)
                throw Error('Invalid merge field');
    }
}
export function mergePreview(x) {
    text(x.tenant, 'Tenant');
    validateMergeRecords(x.records);
    if (!['preview', 'simulate_apply_undo', 'simulate_undo_conflict'].includes(x.mode))
        throw Error('Unknown merge mode');
    const keep = x.records.find(r => r.id === x.keepId), duplicate = x.records.find(r => r.id === x.duplicateId);
    if (!keep || !duplicate || keep.id === duplicate.id)
        throw Error('Two distinct records required');
    const reasons = [];
    if (keep.tenant !== x.tenant || duplicate.tenant !== x.tenant)
        reasons.push('cross_tenant');
    if (!keep.email || keep.email.trim().toLowerCase() !== duplicate.email.trim().toLowerCase())
        reasons.push('email_identity_differs');
    if (keep.name.trim().toLowerCase() !== duplicate.name.trim().toLowerCase())
        reasons.push('name_identity_conflict');
    if (keep.owner !== duplicate.owner)
        reasons.push('owner_conflict');
    if (keep.consent !== duplicate.consent)
        reasons.push('consent_conflict');
    const patch = {};
    for (const field of ['company', 'phone']) {
        if (keep[field] && duplicate[field] && keep[field] !== duplicate[field])
            reasons.push(field + '_conflict');
        else if (!keep[field] && duplicate[field])
            patch[field] = duplicate[field];
    }
    const plan = { keepId: keep.id, duplicateId: duplicate.id, expectedRevisions: [keep.revision, duplicate.revision], patch, protectedFields: ['tenant', 'owner', 'consent', 'email', 'name'], inputHash: hash(x.records) };
    const result = { action: reasons.length ? 'stewardship_hold' : 'merge_preview', reasons, plan, planHash: hash(plan), externalActions: 0, scope: 'Local cloned-record simulation and conditional reversal; not Salesforce merge/delete API acceptance or authenticated stewardship.' };
    if (reasons.length || x.mode === 'preview')
        return result;
    if (x.acknowledged !== true)
        return { ...result, action: 'review_required' };
    const before = structuredClone(x.records), after = structuredClone(x.records), survivor = after.find(r => r.id === keep.id), archived = after.find(r => r.id === duplicate.id);
    Object.assign(survivor, patch);
    survivor.revision++;
    archived.revision++;
    archived.archived = true;
    const appliedHash = hash(after), current = structuredClone(after);
    if (x.mode === 'simulate_undo_conflict')
        current.find(r => r.id === keep.id).revision++;
    const undoAllowed = hash(current) === appliedHash;
    return { ...result, action: undoAllowed ? 'simulated_merge_reversed' : 'undo_conflict_hold', before, after, current, restored: undoAllowed ? before : null, trace: ['exact_identity_candidate', 'demo_steward_acknowledged', 'local_survivor_fields_applied', 'duplicate_archived', undoAllowed ? 'conditional_undo_restored' : 'intervening_change_blocks_undo'], localWrites: 2, undoAllowed };
}
function normalizeConsentEvent(event, subjectBound) {
    const { id, personId, type, channel, purpose } = event;
    text(id, 'Event ID');
    if (!['grant', 'revoke'].includes(type) || !['email', 'sms'].includes(channel) || !['marketing', 'service'].includes(purpose))
        throw Error('Invalid consent event');
    if (subjectBound) {
        text(personId, 'Event person');
        const fields = ['id', 'personId', 'type', 'channel', 'purpose', 'occurredAt', 'knownAt'];
        if (type === 'grant')
            fields.push('expiresAt');
        if (Reflect.ownKeys(event).length !== fields.length || fields.some(field => !Object.hasOwn(event, field)))
            throw Error('Unexpected fields on a subject-bound consent event');
    }

    const occurredAt = instant(event.occurredAt);
    const knownAt = instant(event.knownAt);
    if (knownAt < occurredAt)
        throw Error('Known time precedes occurrence');
    const expiresAt = type === 'grant' ? instant(event.expiresAt) : null;
    if (expiresAt !== null && expiresAt <= occurredAt)
        throw Error('Grant expiry must follow occurrence');

    return { id, personId: subjectBound ? personId : null, type, channel, purpose, occurredAt, knownAt, expiresAt };
}

export function journey(x) {
    text(x.personId, 'Person');
    const asOf = instant(x.asOf);
    if (!['email', 'sms'].includes(x.channel) || !['marketing', 'service'].includes(x.purpose))
        throw Error('Unknown channel or purpose');
    list(x.events, 'Consent events');
    if (x.events.some(event => !event || typeof event !== 'object' || Array.isArray(event)))
        throw Error('Invalid consent event');
    const subjectBound = x.events.some(event => Object.hasOwn(event, 'personId'));
    if (subjectBound && x.events.some(event => !Object.hasOwn(event, 'personId')))
        throw Error('Mixed subject-bound and legacy consent events');

    const dedup = new Map();
    for (const input of x.events) {
        const event = normalizeConsentEvent(input, subjectBound);
        const previous = dedup.get(event.id);
        if (previous && JSON.stringify(previous) !== JSON.stringify(event))
            throw Error('Conflicting duplicate consent event');
        dedup.set(event.id, event);
    }
    const subjectEvents = [...dedup.values()].filter(event => !subjectBound || event.personId === x.personId);
    const relevant = subjectEvents
        .filter(event => event.channel === x.channel && event.purpose === x.purpose && event.knownAt <= asOf)
        .sort((a, b) => a.occurredAt - b.occurredAt ||
            Number(a.type === 'revoke') - Number(b.type === 'revoke') ||
            Number(a.id > b.id) - Number(a.id < b.id));
    const latest = relevant.at(-1);
    const concurrentExpiries = new Set(relevant
        .filter(event => event.type === 'grant' && event.occurredAt === latest?.occurredAt)
        .map(event => event.expiresAt));
    const reason = !latest ? 'no_applicable_consent'
        : latest.type === 'revoke' ? 'revoked'
        : concurrentExpiries.size > 1 ? 'conflicting_grants'
        : latest.expiresAt <= asOf ? 'expired'
        : 'active_scoped_grant';
    return {
        action: reason === 'active_scoped_grant' ? 'eligible_transition_preview' : 'communication_suppressed',
        reason,
        personId: x.personId,
        channel: x.channel,
        purpose: x.purpose,
        asOf: x.asOf,
        eventScope: subjectBound ? 'subject_bound' : 'legacy_pre_scoped',
        considered: relevant.map(event => event.id),
        latestEvent: latest?.id ?? null,
        uniqueEvents: subjectEvents.length,
        retention: { productionEnforcement: false, analysisInput: 'saved_in_local_receipt' },
        communicationSent: false,
        externalActions: 0,
        scope: 'Synthetic eligibility preview. Subject-bound IDs are supplied; legacy timelines are pre-scoped by the caller. No consent authentication, delivery or production retention enforcement.',
    };
}
export function usageLedger(x) {
    text(x.account, 'Account');
    text(x.currency, 'Currency');
    if (x.currency !== 'USD')
        throw Error('Only USD fixture supported');
    integer(x.priceCents, 'Unit price', 1);
    const start = instant(x.periodStart), end = instant(x.periodEnd), close = instant(x.closedAt);
    if (start >= end || close < end)
        throw Error('Invalid billing period or close');
    list(x.events, 'Usage events');
    const normalized = new Map();
    for (const event of x.events) {
        if (!event || typeof event !== 'object' || Array.isArray(event) ||
            Object.keys(event).some(key => !['id', 'units', 'occurredAt', 'postedAt', 'adjusts'].includes(key)))
            throw Error('Unsupported usage event fields');
        text(event.id, 'Usage ID');
        if (!Number.isSafeInteger(event.units) || event.units === 0 || Math.abs(event.units) > 1e6)
            throw Error('Whole nonzero bounded units required');
        const occurred = instant(event.occurredAt), posted = instant(event.postedAt);
        if (posted < occurred) throw Error('Posting precedes usage');
        if (occurred < start || occurred >= end) throw Error('Usage outside half-open period');
        if (event.units < 0) text(event.adjusts, 'Adjustment reference');
        else if (Object.hasOwn(event, 'adjusts')) throw Error('Adjustment reference only allowed for credits');
        const value = { id: event.id, units: event.units, occurredAt: new Date(occurred).toISOString(), postedAt: new Date(posted).toISOString(), ...(event.units < 0 ? { adjusts: event.adjusts } : {}) };
        const previous = normalized.get(value.id);
        if (previous && hash(previous) !== hash(value)) throw Error('Conflicting usage event identity');
        normalized.set(value.id, value);
    }
    const events = [...normalized.values()].sort((a, b) => Date.parse(a.postedAt) - Date.parse(b.postedAt) ||
        Number(a.units < 0) - Number(b.units < 0) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
    const entries = [], seen = new Map();
    let units = 0, nextPeriodUnits = 0;
    for (const e of events) {
        const posted = instant(e.postedAt);
        if (e.units < 0) {
            const original = seen.get(e.adjusts);
            if (!original || original.units <= 0 || original.occurredAt !== e.occurredAt || posted < original.posted)
                throw Error('Adjustment must reference earlier posted original usage at its occurrence');
            if (original.remaining + e.units < 0)
                throw Error('Adjustment exceeds original usage');
            original.remaining += e.units;
        }
        const late = posted > close;
        seen.set(e.id, { units: e.units, remaining: e.units, occurredAt: e.occurredAt, posted });
        if (late)
            nextPeriodUnits += e.units;
        else
            units += e.units;
        entries.push({ ...e, classification: late ? 'next_invoice_adjustment' : 'period_charge', adjusts: e.adjusts ?? null });
    }
    const amount = Number(BigInt(units) * BigInt(x.priceCents)), adjustment = Number(BigInt(nextPeriodUnits) * BigInt(x.priceCents));
    if (!Number.isSafeInteger(amount) || !Number.isSafeInteger(adjustment))
        throw Error('Monetary range exceeded');
    if (amount < 0)
        throw Error('Negative base invoice');
    const journal = [{ account: 'receivable', debitCents: amount, creditCents: 0 }, { account: 'usage_revenue', debitCents: 0, creditCents: amount }], balanced = journal.reduce((n, r) => n + r.debitCents - r.creditCents, 0) === 0;
    const evidence = { version: 'usage-ledger-v2', account: x.account, currency: x.currency, periodStart: new Date(start).toISOString(), periodEnd: new Date(end).toISOString(), closedAt: new Date(close).toISOString(), priceCents: x.priceCents, entries };
    return { action: 'invoice_review', currency: x.currency, periodUnits: units, amountCents: amount, nextInvoiceAdjustmentCents: adjustment, entries, journal, balanced, ledgerHashVersion: evidence.version, ledgerHash: hash(evidence), externalActions: 0, scope: 'Exact-cent local usage calculation and balanced draft journal. Late entries roll to a proposed next-invoice adjustment; no invoice issued, tax/revenue-recognition advice or live ledger integration.' };
}
export function scheduleBoard(x) {
    const now = instant(x.asOf);
    integer(x.bufferMinutes, 'Buffer');
    if (x.bufferMinutes > 120)
        throw Error('Buffer too large');
    list(x.slots, 'Slots');
    list(x.commitments, 'Commitments');
    unique(x.slots);
    unique(x.commitments);
    for (const c of x.commitments) {
        if (!['active', 'cancelled'].includes(c.status) || instant(c.start) >= instant(c.end))
            throw Error('Invalid commitment');
    }
    const decisions = x.slots.map(s => { const start = instant(s.start), end = instant(s.end); if (start >= end)
        throw Error('Invalid slot ordering'); for (const flag of ['accessConfirmed', 'vendorEligible', 'ownerReviewed'])
        bool(s[flag], flag); const conflicts = x.commitments.filter(c => c.status === 'active' && start < instant(c.end) + x.bufferMinutes * 60000 && end > instant(c.start) - x.bufferMinutes * 60000).map(c => c.id); const reasons = []; if (start < now)
        reasons.push('past_window'); if (!s.accessConfirmed)
        reasons.push('access_unconfirmed'); if (!s.vendorEligible)
        reasons.push('vendor_ineligible'); if (!s.ownerReviewed)
        reasons.push('owner_review_pending'); if (conflicts.length)
        reasons.push('calendar_conflict'); return { id: s.id, action: reasons.length ? 'scheduling_hold' : 'eligible_window_preview', reasons, conflicts, startUTC: new Date(start).toISOString(), endUTC: new Date(end).toISOString() }; });
    return { action: decisions.some(d => d.action === 'eligible_window_preview') ? 'dispatcher_review' : 'all_windows_held', decisions, externalActions: 0, scope: 'Explicit-offset slot checks with cancellation and buffer handling. No IANA timezone conversion, calendar authentication, reservation or vendor dispatch.' };
}
