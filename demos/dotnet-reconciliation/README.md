<!-- coderabbit-ai-generated:v1 -->

# Synthetic invoice webhook reconciliation

This C# demo receives a synthetic delivery over IPv4 loopback and moves one seeded invoice, `inv_demo_001`, from `open` to `reconciled` in a SQLite file. It complements the Case recovery workflow in PR #70 and the read client in PR #75. It uses no provider endpoints, credentials, or payment operations.

## Setup and tests

Install the .NET 10 SDK (verified with 10.0.116). The first restore needs access to NuGet or a populated package cache. The server and tests then run locally without an external service.

From the repository root:

```sh
cd demos/dotnet-reconciliation
dotnet restore Consumer.Tests/Consumer.Tests.csproj --locked-mode
dotnet test Consumer.Tests/Consumer.Tests.csproj --no-restore --configuration Release
```

The tests use Kestrel on ephemeral loopback ports and independent temporary SQLite files. They check validation, replay after stopping and recreating the host, conflicting receipts, concurrent replay, and invalid transitions. A SQLite trigger aborts the receipt insert after the invoice update; the test checks that the transaction leaves the invoice open with no receipt and that the same delivery succeeds after the trigger is removed.

## Offline walkthrough

Use two terminals in `demos/dotnet-reconciliation`. In the first, use an unused port and a fresh temporary database:

```sh
demo_dir=$(mktemp -d)
dotnet run --project Consumer/Consumer.csproj --configuration Release --no-build --no-launch-profile -- "$demo_dir/invoices.sqlite" 5084
```

In the second, POST the three fixtures in order (the first fixture is sent twice):

```sh
for fixture in invoice invoice conflict; do
  curl --noproxy '*' -sS -w '\nHTTP %{http_code}\n' \
    -H 'Content-Type: application/json' --data-binary "@fixtures/$fixture.json" \
    http://127.0.0.1:5084/webhooks/invoice
done
```

Expect `201 applied`, `200 duplicate`, and `409 conflicting_delivery`. The first two receipts both show `before: "open"` and `after: "reconciled"`. To check a process restart, stop the server with Ctrl+C, rerun the same `dotnet run` command with the same `demo_dir`, and send `invoice.json` again. Expect `200 duplicate`. After stopping the server, remove the temporary directory with `rm -r -- "$demo_dir"`.

## Delivery contract

`POST /webhooks/invoice` accepts a JSON object of at most 4 KiB containing exactly four string fields: `eventId`, `invoiceId`, `type`, and `reference`. The accepted type is `invoice.reconciled`. The IDs and reference must start with `evt_demo_`, `inv_demo_`, and `ref_demo_` respectively, followed by lowercase ASCII letters, digits, underscores, or hyphens (64 characters total per value). Property order and JSON formatting do not affect identity.

| HTTP | Outcome | Meaning |
| --- | --- | --- |
| 201 | `applied` | The transition and receipt committed together. |
| 200 | `duplicate` | The committed event ID and all delivery fields match; the receipt repeats the original transition. |
| 409 | `conflicting_delivery` | The event ID already has a receipt for different delivery fields. |
| 409 | `invalid_transition` | This new event ID targets an invoice that is already reconciled. |
| 404 | `unknown_invoice` | The invoice is absent from the local ledger. |
| 400 / 413 / 415 | Request rejected | Invalid JSON or fields, oversized body, or unsupported media type. |
| 500 | Processing error | No success receipt is returned; replay of the same event resolves against any committed receipt. |

Only successful transitions reserve event IDs. A SQLite write transaction serializes receipt lookup and the update, and the service returns success after commit. The loopback listener is for synthetic local testing; there is no provider authentication or live validation.
