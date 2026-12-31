using Microsoft.Data.Sqlite;

internal sealed record Receipt(
    string Outcome, string EventId, string InvoiceId, string? Before = null, string? After = null);

internal sealed class InvoiceStore(string database)
{
    private readonly string connectionString = new SqliteConnectionStringBuilder
    {
        DataSource = Path.GetFullPath(database),
        ForeignKeys = true,
        Pooling = false
    }.ToString();

    private SqliteConnection Open()
    {
        var connection = new SqliteConnection(connectionString);
        try
        {
            connection.Open();
            return connection;
        }
        catch
        {
            connection.Dispose();
            throw;
        }
    }

    public void Initialize()
    {
        using var connection = Open();
        using var command = connection.CreateCommand();
        command.CommandText = """
            CREATE TABLE IF NOT EXISTS invoices (
                invoice_id TEXT PRIMARY KEY NOT NULL,
                state TEXT NOT NULL CHECK (state IN ('open', 'reconciled'))
            );
            CREATE TABLE IF NOT EXISTS receipts (
                event_id TEXT PRIMARY KEY NOT NULL,
                invoice_id TEXT NOT NULL REFERENCES invoices(invoice_id),
                event_type TEXT NOT NULL,
                reference TEXT NOT NULL,
                before_state TEXT NOT NULL,
                after_state TEXT NOT NULL
            );
            INSERT INTO invoices VALUES ('inv_demo_001', 'open')
                ON CONFLICT(invoice_id) DO NOTHING;
            """;
        command.ExecuteNonQuery();
    }

    public Receipt Apply(InvoiceEvent delivery)
    {
        using var connection = Open();
        // Acquire the writer lock before reading, so competing deliveries see committed receipts.
        using var transaction = connection.BeginTransaction(deferred: false);
        using var command = connection.CreateCommand();
        command.Transaction = transaction;
        command.Parameters.AddWithValue("$event", delivery.EventId);
        command.Parameters.AddWithValue("$invoice", delivery.InvoiceId);
        command.Parameters.AddWithValue("$type", delivery.Type);
        command.Parameters.AddWithValue("$reference", delivery.Reference);
        command.CommandText = """
            SELECT invoice_id, event_type, reference, before_state, after_state
            FROM receipts WHERE event_id = $event
            """;

        using (var row = command.ExecuteReader())
        {
            if (row.Read())
            {
                bool same = row.GetString(0) == delivery.InvoiceId &&
                    row.GetString(1) == delivery.Type && row.GetString(2) == delivery.Reference;
                return same
                    ? new("duplicate", delivery.EventId, delivery.InvoiceId, row.GetString(3), row.GetString(4))
                    : new("conflicting_delivery", delivery.EventId, delivery.InvoiceId);
            }
        }

        command.CommandText = "SELECT state FROM invoices WHERE invoice_id = $invoice";
        var state = (string?)command.ExecuteScalar();
        if (state is null)
            return new("unknown_invoice", delivery.EventId, delivery.InvoiceId);
        if (state != "open")
            return new("invalid_transition", delivery.EventId, delivery.InvoiceId);

        command.CommandText = "UPDATE invoices SET state = 'reconciled' WHERE invoice_id = $invoice";
        command.ExecuteNonQuery();

        command.CommandText = """
            INSERT INTO receipts (event_id, invoice_id, event_type, reference, before_state, after_state)
            VALUES ($event, $invoice, $type, $reference, 'open', 'reconciled')
            """;
        command.ExecuteNonQuery();
        transaction.Commit();
        return new("applied", delivery.EventId, delivery.InvoiceId, "open", "reconciled");
    }
}
