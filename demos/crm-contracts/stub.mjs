import { createServer } from 'node:http';
import { once } from 'node:events';

export const field = 'demo_hubspot_lifecycle';
export const location = 'demo-location';
export const links = new Map([['101', 'ghl-a'], ['102', 'ghl-b']]);
export const version = '2021-07-28';

export async function startStub({ throttle = false, timeout = 'committed', wrongLocation = false } = {}) {
  const source = [
    { id: '101', properties: { email: '  ADA@EXAMPLE.TEST ', firstname: ' Ada ', lastname: null, lifecyclestage: 'lead' } },
    { id: '102', properties: { email: 'sam@example.test', firstname: 'Sam', lastname: 'Test', lifecyclestage: 'salesqualifiedlead' } },
  ];
  const contacts = new Map([...links.values()].map((id) => [id, {
    id, locationId: wrongLocation && id === 'ghl-b' ? 'other-location' : location,
    email: 'local@example.test', firstName: 'Local', phone: '+15550100000',
    customFields: [{ id: 'local_note', value: 'keep me' }, { id: field, value: 'new' }],
  }]));
  const trace = [];
  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    const send = (status, body, headers = {}) => {
      res.writeHead(status, { 'content-type': 'application/json', ...headers });
      res.end(JSON.stringify(body));
    };
    try {
      if (req.method === 'GET' && url.pathname === '/crm/v3/objects/contacts') {
        const after = url.searchParams.get('after');
        trace.push(['page', after]);
        if (url.searchParams.get('limit') !== '1'
          || url.searchParams.get('properties') !== 'email,firstname,lastname,lifecyclestage'
          || ![null, 'page-2'].includes(after)) return send(400, { error: 'invalid page request' });
        return send(200, after ? { results: [source[1]] } : {
          results: [source[0]], paging: { next: { after: 'page-2' } },
        });
      }
      const id = /^\/contacts\/([^/]+)$/.exec(url.pathname)?.[1];
      const contact = contacts.get(id);
      if (!contact) return send(404, { error: 'not found' });
      if (req.headers.version !== version) return send(400, { error: 'invalid API version' });
      if (req.method === 'GET') {
        trace.push(['read', id]);
        return send(200, { contact });
      }
      if (req.method !== 'PUT') return send(405, { error: 'method not allowed' });
      trace.push(['attempt', id]);
      let raw = '';
      for await (const chunk of req) {
        raw += chunk;
        if (raw.length > 4096) return send(413, { error: 'body too large' });
      }
      const body = JSON.parse(raw);
      const [patch] = body.customFields ?? [];
      if (Object.keys(body).length !== 1 || body.customFields?.length !== 1
        || patch?.id !== field || !['prospect', 'qualified', 'customer'].includes(patch.value)) {
        return send(400, { error: 'only the dedicated lifecycle field is writable' });
      }
      if (id === 'ghl-a' && throttle) {
        throttle = false;
        return send(429, { error: 'fixture throttle before write' }, { 'retry-after': '0' });
      }
      if (contact.locationId !== location) return send(409, { error: 'location mismatch' });
      const fault = id === 'ghl-b' && timeout;
      if (fault) timeout = false;
      if (fault !== 'uncommitted') {
        contact.customFields.find(({ id }) => id === field).value = patch.value;
        trace.push(['write', id, patch.value]);
      }
      if (fault) return; // Leave the response pending until the client deadline.
      return send(200, { contact });
    } catch {
      if (!res.headersSent && !res.destroyed) send(400, { error: 'invalid request' });
    }
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  return {
    origin: `http://127.0.0.1:${server.address().port}`,
    trace,
    close: () => new Promise((resolve, reject) => {
      server.close((error) => error ? reject(error) : resolve());
      server.closeAllConnections();
    }),
  };
}
