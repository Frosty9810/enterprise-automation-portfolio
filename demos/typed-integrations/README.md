<!-- coderabbit-ai-generated:v1 -->

# Java billing event reader

Read two pages of synthetic failed invoices over local HTTP and print a typed summary for each event. The Node stub serves the [billing fixture from PR #70](../../demo-lab/billing/event.json) on page one and derives a second event on page two. The reader never submits the events for recovery or writes to a Case.

## Run from the repository root

Use JDK 21, Maven 3.9, and Node 24. The first Maven build downloads dependencies. Once built, the demo and contract tests use only loopback HTTP.

```sh
mvn -B -f demos/typed-integrations/pom.xml clean package
node demos/typed-integrations/stub.mjs 8081
```

Leave the stub running and open another terminal at the repository root:

```sh
java -jar demos/typed-integrations/target/billing-client.jar 8081
```

Expect a JSON array with `evt_demo` and `evt_demo_second` in that order. Both reference the fixture Case `500000000000001`; their remaining amounts are 4200 and 1800 in minor currency units. Press Ctrl+C in the stub terminal to stop it. If the port is busy, use another port in both commands, or pass `0` to the stub and use the port it prints.

## Wire contract and failure handling

- `GET /billing/events` returns `{"events":[...],"nextCursor":"page_2"}`. Send the cursor back as `GET /billing/events?cursor=page_2`. An explicit JSON `null` cursor ends the feed; an empty page with a cursor does not.
- The Java client validates the synthetic failed invoice discriminator, open status, IDs, positive integer attempt count and amount, and currency before creating a `FailedInvoice` record. It accepts IDs and values beyond the first fixture for readback; the [recovery service](../../demo-lab/billing/recovery.py) has its own stricter intake rules.
- The only destination is `127.0.0.1` at the supplied port. Redirects and proxies are disabled. The client checks HTTP 200, rejects malformed JSON, repeated or invalid cursors, and reads at most ten pages. Failures exit 1 and produce no partial JSON. Invalid port usage exits 2. This lab assumes a trusted local stub serving small pages.

## Verify

```sh
node --test demos/typed-integrations/contract.test.mjs
```

The tests launch the packaged Java CLI against both the bundled stub and an independent loopback provider. The independent provider uses its own payload and checks the requests, decoded output, error handling, and page budget.

## Coverage decision

[PR #72](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72) already demonstrates Salesforce REST, Tooling and Bulk SOQL queries in JavaScript. A useful Apex follow-up would test a least-field Case query and revision conflict inside a Salesforce runtime; a source-only snippet would leave those behaviors unverified here. A C# port of this reader would repeat the same contract without another consumer or behavior to verify, and this lab has no .NET test setup. This slice adds only the Java reader.
