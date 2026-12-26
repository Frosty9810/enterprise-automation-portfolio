using System.Net;
using System.Text;
using System.Text.Json;
using Microsoft.AspNetCore.Builder;
using Microsoft.Data.Sqlite;
using Xunit;

public sealed class WebhookTests : IDisposable
{
    private const string Delivery = """
        {"eventId":"evt_demo_001","invoiceId":"inv_demo_001","reference":"ref_demo_001","type":"invoice.reconciled"}
        """;

    private readonly DirectoryInfo directory = Directory.CreateTempSubdirectory("invoice-tests-");
    private string Database => Path.Combine(directory.FullName, "invoices.sqlite");

    [Fact]
    public async Task RestartPreservesReceiptAndSeparatesDuplicateFromConflict()
    {
        await using (var first = await Start())
        {
            Assert.Equal((HttpStatusCode.Created, "applied", "open", "reconciled"),
                await Send(first.Client, Delivery));
        }

        await using var restarted = await Start();
        const string reordered = """
            {"type":"invoice.reconciled", "reference":"ref_demo_001",
             "invoiceId":"inv_demo_001", "eventId":"evt_demo_001"}
            """;
        Assert.Equal((HttpStatusCode.OK, "duplicate", "open", "reconciled"),
            await Send(restarted.Client, reordered));
        Assert.Equal((HttpStatusCode.Conflict, "conflicting_delivery", null, null),
            await Send(restarted.Client, Delivery.Replace("ref_demo_001", "ref_demo_002")));
        Assert.Equal((HttpStatusCode.Conflict, "invalid_transition", null, null),
            await Send(restarted.Client, Delivery.Replace("evt_demo_001", "evt_demo_002")));
        Assert.Equal((HttpStatusCode.OK, "duplicate", "open", "reconciled"),
            await Send(restarted.Client, Delivery));
        AssertLedger("reconciled", 1);
    }

    [Fact]
    public async Task ReceiptInsertFailureRollsBackInvoiceAndAllowsRetry()
    {
        await using var server = await Start();
        Sql("""
            CREATE TRIGGER fail_receipt BEFORE INSERT ON receipts
            BEGIN
                SELECT RAISE(ABORT, 'synthetic write failure');
            END;
            """);

        using var failed = await Post(server.Client, Delivery);
        Assert.Equal(HttpStatusCode.InternalServerError, failed.StatusCode);
        AssertLedger("open", 0);

        Sql("DROP TRIGGER fail_receipt");
        Assert.Equal((HttpStatusCode.Created, "applied", "open", "reconciled"),
            await Send(server.Client, Delivery));
        AssertLedger("reconciled", 1);
    }

    [Fact]
    public async Task ConcurrentReplayAppliesExactlyOnce()
    {
        await using var server = await Start();
        var outcomes = await Task.WhenAll(
            Enumerable.Range(0, 8).Select(_ => Send(server.Client, Delivery)));
        Assert.Single(outcomes, outcome =>
            outcome == (HttpStatusCode.Created, "applied", "open", "reconciled"));
        Assert.Equal(7, outcomes.Count(outcome =>
            outcome == (HttpStatusCode.OK, "duplicate", "open", "reconciled")));
        AssertLedger("reconciled", 1);
    }

    [Theory]
    [InlineData("{")]
    [InlineData("[]")]
    [InlineData("""{"eventId":"evt_demo_001"}""")]
    [InlineData("""{"eventId":"evt_demo_001","invoiceId":"inv_demo_001","reference":null,"type":"invoice.reconciled"}""")]
    [InlineData("""{"eventId":"evt_demo_001","invoiceId":"inv_demo_001","reference":"ref_demo_001","type":"invoice.paid"}""")]
    [InlineData("""{"eventId":"evt_demo_001","invoiceId":"inv_demo_001","reference":"ref_demo_001","type":"invoice.reconciled","amount":500}""")]
    [InlineData("""{"eventId":"evt_demo_001","eventId":"evt_demo_002","invoiceId":"inv_demo_001","reference":"ref_demo_001","type":"invoice.reconciled"}""")]
    [InlineData("""{"eventId":"evt_live_001","invoiceId":"inv_demo_001","reference":"ref_demo_001","type":"invoice.reconciled"}""")]
    [InlineData("""{"eventId":"evt_demo_001","invoiceId":"inv_demo_001","reference":"ref_demo_\uD800","type":"invoice.reconciled"}""")]
    public async Task InvalidJsonOrSchemaCannotChangeLedger(string body)
    {
        await using var server = await Start();
        Assert.Equal((HttpStatusCode.BadRequest, "invalid_invoice_event", null, null),
            await Send(server.Client, body));
        AssertLedger("open", 0);
    }

    [Fact]
    public async Task WrongMediaTypeAndOversizedPayloadCannotChangeLedger()
    {
        await using var server = await Start();
        using var wrongType = await Post(server.Client, Delivery, "text/plain");
        using var tooLarge = await Post(server.Client, Delivery + new string(' ', 4096));
        Assert.Equal(HttpStatusCode.UnsupportedMediaType, wrongType.StatusCode);
        Assert.Equal(HttpStatusCode.RequestEntityTooLarge, tooLarge.StatusCode);
        AssertLedger("open", 0);
    }

    [Fact]
    public async Task UnknownInvoiceDoesNotReserveEventId()
    {
        await using var server = await Start();
        Assert.Equal((HttpStatusCode.NotFound, "unknown_invoice", null, null),
            await Send(server.Client, Delivery.Replace("inv_demo_001", "inv_demo_999")));
        AssertLedger("open", 0);
        Assert.Equal((HttpStatusCode.Created, "applied", "open", "reconciled"),
            await Send(server.Client, Delivery));
    }

    private async Task<Server> Start()
    {
        var app = WebhookHost.Create(Database, 0);
        try
        {
            await app.StartAsync();
            return new Server(app, new HttpClient { BaseAddress = new Uri(app.Urls.Single()) });
        }
        catch
        {
            await app.DisposeAsync();
            throw;
        }
    }

    private static async Task<HttpResponseMessage> Post(HttpClient client, string body,
        string mediaType = "application/json")
    {
        using var content = new StringContent(body, Encoding.UTF8, mediaType);
        return await client.PostAsync("/webhooks/invoice", content);
    }

    private static async Task<(HttpStatusCode, string?, string?, string?)> Send(
        HttpClient client, string body)
    {
        using var response = await Post(client, body);
        if (response.StatusCode == HttpStatusCode.InternalServerError)
            return (response.StatusCode, null, null, null);

        using var json = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        string? Get(string name) => json.RootElement.TryGetProperty(name, out var value)
            ? value.GetString() : null;
        return (response.StatusCode, Get("outcome") ?? Get("error"), Get("before"), Get("after"));
    }

    private object? Sql(string sql)
    {
        using var connection = new SqliteConnection(new SqliteConnectionStringBuilder
        {
            DataSource = Database,
            Pooling = false
        }.ToString());
        connection.Open();
        using var command = connection.CreateCommand();
        command.CommandText = sql;
        return command.ExecuteScalar();
    }

    private void AssertLedger(string state, long receipts)
    {
        Assert.Equal(state, Sql("SELECT state FROM invoices WHERE invoice_id = 'inv_demo_001'"));
        Assert.Equal(receipts, Sql("SELECT count(*) FROM receipts"));
    }

    public void Dispose() => directory.Delete(recursive: true);

    private sealed record Server(WebApplication App, HttpClient Client) : IAsyncDisposable
    {
        public async ValueTask DisposeAsync()
        {
            Client.Dispose();
            try
            {
                await App.StopAsync();
            }
            finally
            {
                await App.DisposeAsync();
            }
        }
    }
}
