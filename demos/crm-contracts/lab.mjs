import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { field, links, location, startStub, version } from './stub.mjs';

const stages = new Map([
  ['lead', 'prospect'], ['salesqualifiedlead', 'qualified'], ['customer', 'customer'],
]);
const token = (value) => typeof value === 'string' && /^[a-zA-Z0-9_-]{1,64}$/.test(value);

export async function startLab(options) {
  const stub = await startStub(options);
  const receipts = new Map();
  const held = new Map();
  let queue = Promise.resolve();

  const request = (path, init) => fetch(new URL(path, stub.origin), {
    ...init, redirect: 'error', signal: AbortSignal.timeout(750),
  });

  async function list() {
    const records = new Map();
    const cursors = new Set();
    let after;
    do {
      const params = new URLSearchParams({ limit: '1', properties: 'email,firstname,lastname,lifecyclestage' });
      if (after) params.set('after', after);
      const res = await request(`/crm/v3/objects/contacts?${params}`);
      if (!res.ok) throw new Error(`HubSpot list: HTTP ${res.status}`);
      const page = await res.json();
      for (const { id, properties } of page.results) {
        if (records.has(id)) throw new Error('duplicate HubSpot ID');
        const { email, firstname, lastname, lifecyclestage } = properties;
        records.set(id, {
          id, email: email.trim().toLowerCase(),
          name: [firstname, lastname].map((s) => s?.trim()).filter(Boolean).join(' '),
          lifecycle: stages.get(lifecyclestage),
        });
      }
      after = page.paging?.next?.after;
      if (after !== undefined && (!token(after) || cursors.has(after) || cursors.size >= 20)) {
        throw new Error('invalid or repeated HubSpot cursor');
      }
      cursors.add(after);
    } while (after);
    return [...records.values()];
  }

  async function read(id) {
    const res = await request(`/contacts/${id}`, { headers: { version } });
    if (!res.ok) throw new Error(`GoHighLevel read: HTTP ${res.status}`);
    const { contact } = await res.json();
    if (contact.id !== id || contact.locationId !== location) throw new Error('destination identity mismatch');
    const fields = contact.customFields.filter((entry) => entry.id === field);
    if (fields.length !== 1) throw new Error('missing or ambiguous destination lifecycle field');
    return contact;
  }

  function current(contact) {
    return contact.customFields.find((entry) => entry.id === field).value;
  }

  async function apply(event) {
    if (!event || Object.keys(event).length !== 3 || !token(event.eventId)
      || !links.has(event.contactId) || ![...stages.values()].includes(event.lifecycle)) {
      throw new Error('invalid handoff');
    }
    const { eventId, contactId, lifecycle } = event;
    const id = links.get(contactId);
    const prior = receipts.get(eventId);
    if (prior && (prior.contactId !== contactId || prior.lifecycle !== lifecycle)) {
      throw new Error('event ID conflict');
    }
    if (prior && prior.status !== 'uncertain') return { ...prior, replay: true };
    if (held.has(id) && held.get(id) !== eventId) throw new Error('destination held for reconciliation');

    const save = (status) => {
      const receipt = { eventId, contactId, destinationId: id, lifecycle, status };
      receipts.set(eventId, receipt);
      if (status === 'uncertain') held.set(id, eventId);
      else held.delete(id);
      return { ...receipt };
    };

    const reconcile = async () => {
      // Record uncertainty first. Read failure or mismatch leaves the destination held.
      const uncertain = save('uncertain');
      try {
        if (current(await read(id)) === lifecycle) return save('reconciled');
      } catch {
        return uncertain;
      }
      return uncertain;
    };

    if (prior) return reconcile();
    const source = (await list()).find(({ id }) => id === contactId);
    if (source?.lifecycle !== lifecycle) throw new Error('handoff disagrees with HubSpot lifecycle');
    if (current(await read(id)) === lifecycle) return save('unchanged');

    for (let attempt = 0; attempt < 2; attempt += 1) {
      let res;
      try {
        res = await request(`/contacts/${id}`, {
          method: 'PUT', headers: { version, 'content-type': 'application/json' },
          body: JSON.stringify({ customFields: [{ id: field, value: lifecycle }] }),
        });
      } catch {
        return reconcile();
      }
      const retry = res.status === 429 && res.headers.get('retry-after') === '0' && attempt === 0;
      await res.body?.cancel().catch(() => {});
      if (retry) continue;
      if (res.status >= 500) return reconcile();
      if (!res.ok) throw new Error(`GoHighLevel update: HTTP ${res.status}`);
      // A successful status alone does not prove the intended field was applied.
      try {
        if (current(await read(id)) === lifecycle) return save('updated');
      } catch {
        return save('uncertain');
      }
      return save('uncertain');
    }
  }

  return {
    ...stub, list, read,
    apply(event) {
      const snapshot = structuredClone(event);
      const pending = queue.then(() => apply(snapshot));
      queue = pending.catch(() => {});
      return pending;
    },
  };
}

async function main([path, ...extra]) {
  if (extra.length) throw new Error('usage: node lab.mjs [handoff.json]');
  const lab = await startLab({ throttle: true });
  try {
    const contacts = await lab.list();
    const events = path ? [JSON.parse(await readFile(path, 'utf8'))] : contacts.map(({ id, lifecycle }) => ({
      eventId: `demo-${id}`, contactId: id, lifecycle,
    }));
    const receipts = [];
    for (const event of events) {
      receipts.push(await lab.apply(event), await lab.apply(event));
    }
    console.log(JSON.stringify({ contacts, receipts, trace: lab.trace }, null, 2));
    if (receipts.some(({ status }) => status === 'uncertain')) process.exitCode = 1;
  } finally {
    await lab.close();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main(process.argv.slice(2)).catch((error) => {
    console.error(error.message);
    process.exitCode = 1;
  });
}
