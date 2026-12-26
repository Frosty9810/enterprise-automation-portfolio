<!-- coderabbit-ai-generated:v1 -->

# Salesforce REST, Tooling, and Bulk API 2.0 queries

Run from the repository root with Node 24:

~~~sh
node demos/salesforce/query.mjs
~~~

Fixture mode prints one Account match, one ApexClass match, and a synthetic Bulk CSV result. It makes no network requests.

To use a Salesforce sandbox, set `SALESFORCE_INSTANCE_URL` to its HTTPS My Domain origin and `SALESFORCE_ACCESS_TOKEN` to a sandbox OAuth token authorized to use the APIs and query Account and ApexClass. Then run:

~~~sh
node demos/salesforce/query.mjs --live
~~~

The client queries one Account ID via REST, one ApexClass ID via Tooling, then creates a [Bulk API 2.0 query job](https://developer.salesforce.com/docs/atlas.en-us.api_asynch.meta/api_asynch/query_create_job.htm) for one Account ID. It checks the job at most ten times and fetches the CSV once complete. Live mode creates a query job and prints limited query results; it does not modify CRM records.
