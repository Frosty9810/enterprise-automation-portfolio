import { parseArgs } from 'node:util';

const { values } = parseArgs({ options: { live: { type: 'boolean' } } });

async function createResponse() {
  if (!values.live) {
    return {
      status: 'completed',
      output: [{ type: 'message', content: [{ type: 'output_text', text: 'Invoice overdue.' }] }],
    };
  }

  const { OPENAI_API_KEY, OPENAI_MODEL } = process.env;
  if (!OPENAI_API_KEY || !OPENAI_MODEL) {
    throw new Error('Set OPENAI_API_KEY and OPENAI_MODEL before using --live.');
  }
  const response = await fetch('https://api.openai.com/v1/responses', {
    method: 'POST',
    headers: { Authorization: `Bearer ${OPENAI_API_KEY}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({
      model: OPENAI_MODEL,
      input: 'Summarize in three words: A fictional invoice is now past due.',
      max_output_tokens: 128,
      store: false,
    }),
    redirect: 'error',
    signal: AbortSignal.timeout(30_000),
  });
  if (!response.ok) throw new Error(`Responses API returned HTTP ${response.status}.`);
  return response.json();
}

try {
  const result = await createResponse();
  if (result.status !== 'completed') throw new Error('The response did not complete.');
  const text = result.output
    .filter(item => item.type === 'message')
    .flatMap(item => item.content)
    .filter(part => part.type === 'output_text')
    .map(part => part.text)
    .join('\n');
  if (!text) throw new Error('The response did not contain output text.');
  console.log(`${values.live ? 'OpenAI' : 'Offline fixture'}: ${text}`);
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
