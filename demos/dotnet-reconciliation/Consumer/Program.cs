using System.Net;
using System.Text.Json;

if (args is not [var database, var portText] ||
    !int.TryParse(portText, out int port) || port is < 1 or > 65535)
{
    Console.Error.WriteLine("Usage: Consumer <sqlite-file> <loopback-port>");
    return 2;
}

await using var app = WebhookHost.Create(database, port);
await app.RunAsync();
return 0;

public static class WebhookHost
{
    public static WebApplication Create(string database, int port)
    {
        var store = new InvoiceStore(database);
        store.Initialize();

        var builder = WebApplication.CreateSlimBuilder();
        builder.WebHost.ConfigureKestrel(options =>
        {
            options.Configure(new ConfigurationBuilder().Build());
            options.Listen(IPAddress.Loopback, port);
            options.Limits.MaxRequestBodySize = 4096;
        });
        var app = builder.Build();

        app.MapPost("/webhooks/invoice", async (HttpRequest request, CancellationToken cancellation) =>
        {
            if (!request.HasJsonContentType())
                return Results.Json(new { error = "expected_json" }, statusCode: 415);

            InvoiceEvent? delivery;
            try
            {
                using var document = await JsonDocument.ParseAsync(request.Body,
                    new JsonDocumentOptions { MaxDepth = 4 }, cancellation);
                delivery = InvoiceEvent.Parse(document.RootElement);
            }
            // JsonDocument also throws InvalidOperationException when decoding
            // a string that contains an invalid Unicode escape.
            catch (Exception error) when (error is JsonException or InvalidOperationException)
            {
                delivery = null;
            }

            if (delivery is null)
                return Results.BadRequest(new { error = "invalid_invoice_event" });

            var receipt = store.Apply(delivery);
            return Results.Json(receipt, statusCode: receipt.Outcome switch
            {
                "applied" => 201,
                "duplicate" => 200,
                "unknown_invoice" => 404,
                _ => 409
            });
        });
        return app;
    }
}

internal sealed record InvoiceEvent(string EventId, string InvoiceId, string Type, string Reference)
{
    public static InvoiceEvent? Parse(JsonElement root)
    {
        if (root.ValueKind != JsonValueKind.Object)
            return null;

        var values = new Dictionary<string, string>(StringComparer.Ordinal);
        foreach (var property in root.EnumerateObject())
        {
            if (property.Name is not ("eventId" or "invoiceId" or "type" or "reference") ||
                property.Value.ValueKind != JsonValueKind.String ||
                !values.TryAdd(property.Name, property.Value.GetString()!))
                return null;
        }

        if (values.Count != 4 || values["type"] != "invoice.reconciled" ||
            !ValidId(values["eventId"], "evt_demo_") ||
            !ValidId(values["invoiceId"], "inv_demo_") ||
            !ValidId(values["reference"], "ref_demo_"))
            return null;

        return new(values["eventId"], values["invoiceId"], values["type"], values["reference"]);
    }

    private static bool ValidId(string value, string prefix) =>
        value.Length > prefix.Length && value.Length <= 64 &&
        value.StartsWith(prefix, StringComparison.Ordinal) &&
        value.AsSpan(prefix.Length).IndexOfAnyExcept(
            "abcdefghijklmnopqrstuvwxyz0123456789_-") < 0;
}
