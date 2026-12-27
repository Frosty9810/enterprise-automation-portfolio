CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY NOT NULL,
    tenant TEXT NOT NULL,
    provider TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'success', 'partial', 'failure')),
    pages INTEGER NOT NULL DEFAULT 0,
    applied INTEGER NOT NULL DEFAULT 0,
    replayed INTEGER NOT NULL DEFAULT 0,
    conflicts INTEGER NOT NULL DEFAULT 0,
    retries INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    rejected INTEGER CHECK (rejected >= 0)
);
CREATE TABLE IF NOT EXISTS receipts (
    tenant TEXT NOT NULL,
    provider TEXT NOT NULL,
    event_id TEXT NOT NULL,
    payload TEXT NOT NULL,
    receipt_id TEXT UNIQUE NOT NULL,
    PRIMARY KEY (tenant, provider, event_id)
);
CREATE TABLE IF NOT EXISTS effects (
    receipt_id TEXT PRIMARY KEY NOT NULL REFERENCES receipts(receipt_id),
    kind TEXT NOT NULL,
    subject TEXT,
    lifecycle TEXT,
    currency TEXT,
    amount_minor INTEGER
);
CREATE TABLE IF NOT EXISTS audit (
    receipt_id TEXT PRIMARY KEY NOT NULL REFERENCES receipts(receipt_id),
    run_id TEXT REFERENCES runs(id),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS attempts (
    run_id TEXT NOT NULL REFERENCES runs(id),
    page INTEGER NOT NULL,
    attempt INTEGER NOT NULL,
    outcome TEXT NOT NULL,
    status_code INTEGER,
    reason TEXT,
    delay_ms INTEGER NOT NULL,
    PRIMARY KEY (run_id, page, attempt)
);
