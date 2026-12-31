<!-- coderabbit-ai-generated:v1 -->

# OpenAI Responses API

Run from the repository root with Node 24:

~~~sh
node demos/openai/responses.mjs
~~~

Expect `Offline fixture: Invoice overdue.` The built-in response exercises text extraction without an API key.

For a live [Responses API request](https://platform.openai.com/docs/api-reference/responses/create), configure `OPENAI_API_KEY` and set `OPENAI_MODEL` to a Responses API model available to your project. Then run:

~~~sh
node demos/openai/responses.mjs --live
~~~

This sends a fixed fictional invoice prompt. The request can incur usage charges; model wording can vary.
