import { readFile } from 'node:fs/promises';
import { createServer } from 'node:http';

export async function startStub(port = 0) {
  const original = JSON.parse(await readFile(new URL('../../demo-lab/billing/event.json', import.meta.url)));
  const second = structuredClone(original);
  second.id = 'evt_demo_second';
  second.data.object.id = 'in_demo_second';
  second.data.object.amount_remaining = 1800;

  const server = createServer((req, res) => {
    const pages = {
      '/billing/events': { events: [original], nextCursor: 'page_2' },
      '/billing/events?cursor=page_2': { events: [second], nextCursor: null },
    };
    if (req.method !== 'GET') {
      res.writeHead(405, { Allow: 'GET' }).end();
    } else if (!Object.hasOwn(pages, req.url)) {
      res.writeHead(404).end();
    } else {
      res.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify(pages[req.url]));
    }
  });

  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, '127.0.0.1', resolve);
  });
  return server;
}

if (import.meta.main) {
  const rawPort = process.argv[2] ?? '8081';
  const port = Number(rawPort);
  if (process.argv.length > 3 || !/^[0-9]{1,5}$/.test(rawPort) || port > 65535) {
    console.error('Usage: node stub.mjs [PORT 0-65535]');
    process.exit(2);
  }
  const server = await startStub(port);
  console.log('Billing stub listening on http://127.0.0.1:' + server.address().port);
}
