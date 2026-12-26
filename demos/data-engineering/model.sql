CREATE TABLE IF NOT EXISTS dim_date (
    event_date TEXT PRIMARY KEY
) STRICT;

CREATE TABLE IF NOT EXISTS dim_account (
    account_id TEXT PRIMARY KEY
) STRICT;

CREATE TABLE IF NOT EXISTS fact_event (
    source TEXT NOT NULL CHECK (source IN ('billing', 'crm')),
    event_id TEXT NOT NULL,
    event_date TEXT NOT NULL REFERENCES dim_date(event_date),
    account_id TEXT NOT NULL REFERENCES dim_account(account_id),
    occurred_at TEXT NOT NULL,
    event_type TEXT NOT NULL,
    amount_cents INTEGER,
    PRIMARY KEY (source, event_id),
    CHECK (
        (source = 'billing' AND event_type = 'invoice_paid'
            AND amount_cents IS NOT NULL AND amount_cents BETWEEN 0 AND 1000000000)
        OR (source = 'crm' AND event_type IN ('lead_created', 'lead_qualified')
            AND amount_cents IS NULL)
    )
) STRICT;

-- One row per UTC date and account with at least one event. Aggregate the
-- unified fact once so several invoices and CRM events cannot multiply each other.
CREATE VIEW IF NOT EXISTS bi_daily_account AS
SELECT d.event_date, a.account_id,
       SUM(CASE WHEN f.event_type = 'invoice_paid' THEN 1 ELSE 0 END) AS paid_invoice_count,
       SUM(COALESCE(f.amount_cents, 0)) AS paid_amount_cents,
       SUM(CASE WHEN f.event_type = 'lead_created' THEN 1 ELSE 0 END) AS leads_created,
       SUM(CASE WHEN f.event_type = 'lead_qualified' THEN 1 ELSE 0 END) AS leads_qualified
FROM fact_event AS f
JOIN dim_date AS d ON d.event_date = f.event_date
JOIN dim_account AS a ON a.account_id = f.account_id
GROUP BY d.event_date, a.account_id;
