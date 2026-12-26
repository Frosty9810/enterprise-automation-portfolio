<!-- coderabbit-ai-generated:v1 -->

# Playwright capability map smoke test

From the repository root, with Node 24:

~~~sh
cd demos/playwright
npm ci
npx playwright install chromium
npm test
~~~

On Linux, if Chromium reports missing system libraries, install them with `npx playwright install-deps chromium`. The test starts the demo lab with an in-memory SQLite database on loopback port 5681 and runs one Chromium scenario: search for GraphQL, check the source link, and clear the filter. Keep that port free for the test.
