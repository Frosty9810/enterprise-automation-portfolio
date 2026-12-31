import { parseArgs } from 'node:util';
import { setTimeout as delay } from 'node:timers/promises';

const { values } = parseArgs({ options: { live: { type: 'boolean' } } });
const version = 'v61.0';
const accountQuery = 'SELECT Id FROM Account LIMIT 1';
const rest = '/query?' + new URLSearchParams({ q: accountQuery });
const tooling = '/tooling/query?' + new URLSearchParams({ q: 'SELECT Id FROM ApexClass LIMIT 1' });
const bulk = '/jobs/query';
const accountId = '001000000000001AAA';
const fixtureJob = '750000000000001AAA';

function fixture(path, method) {
  switch (`${method} ${path}`) {
    case `GET ${rest}`: return { records: [{ Id: accountId }] };
    case `GET ${tooling}`: return { records: [{ Id: '01p000000000001AAA' }] };
    case `POST ${bulk}`: return { id: fixtureJob };
    case `GET ${bulk}/${fixtureJob}`: return { state: 'JobComplete' };
    case `GET ${bulk}/${fixtureJob}/results`: return `Id\n${accountId}\n`;
    default: throw new Error('Missing Salesforce fixture route.');
  }
}

function liveClient() {
  const { SALESFORCE_INSTANCE_URL, SALESFORCE_ACCESS_TOKEN } = process.env;
  if (!SALESFORCE_INSTANCE_URL || !SALESFORCE_ACCESS_TOKEN) {
    throw new Error('Set SALESFORCE_INSTANCE_URL and SALESFORCE_ACCESS_TOKEN before using --live.');
  }
  const instance = new URL(SALESFORCE_INSTANCE_URL);
  if (instance.protocol !== 'https:' || !instance.hostname.endsWith('.my.salesforce.com') ||
      instance.username || instance.password || instance.port ||
      instance.pathname !== '/' || instance.search || instance.hash) {
    throw new Error('Supply the HTTPS origin of a Salesforce My Domain instance.');
  }

  return async (path, method, body, csv) => {
    const response = await fetch(`${instance.origin}/services/data/${version}${path}`, {
      method,
      headers: {
        Authorization: `Bearer ${SALESFORCE_ACCESS_TOKEN}`,
        Accept: csv ? 'text/csv' : 'application/json',
        ...(body && { 'Content-Type': 'application/json' }),
      },
      body: body ? JSON.stringify(body) : undefined,
      redirect: 'error',
      signal: AbortSignal.timeout(15_000),
    });
    if (!response.ok) throw new Error(`Salesforce returned HTTP ${response.status} for ${method}.`);
    return csv ? response.text() : response.json();
  };
}

async function run(request) {
  const accounts = await request(rest, 'GET');
  const apex = await request(tooling, 'GET');
  const { id } = await request(bulk, 'POST', { operation: 'query', query: accountQuery });
  if (typeof id !== 'string' || !/^[a-zA-Z0-9]{15}(?:[a-zA-Z0-9]{3})?$/.test(id)) {
    throw new Error('Salesforce did not return a valid job ID.');
  }
  const job = `${bulk}/${id}`;
  for (let attempt = 0; attempt < 10; attempt++) {
    const { state } = await request(job, 'GET');
    if (state === 'JobComplete') {
      const csv = await request(job + '/results', 'GET', undefined, true);
      return { restAccounts: accounts.records.length, toolingApexClasses: apex.records.length, bulkCsv: csv };
    }
    if (state === 'Failed' || state === 'Aborted') throw new Error(`Bulk query job was ${state}.`);
    if (attempt < 9) await delay(1000);
  }
  throw new Error(`Bulk query job ${id} did not complete within ten checks.`);
}

try {
  const result = await run(values.live ? liveClient() : fixture);
  console.log(JSON.stringify({ mode: values.live ? 'live' : 'fixture', ...result }, null, 2));
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
