CREATE TABLE events (
    id text PRIMARY KEY,
    updated bigint NOT NULL,
    "time" bigint NOT NULL,
    mag numeric,
    place text,
    status text NOT NULL,
    type text NOT NULL,
    net text NOT NULL,
    longitude numeric NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    latitude numeric NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    depth numeric NOT NULL,
    digest text NOT NULL
);

CREATE TABLE batches (
    batch text PRIMARY KEY CHECK (batch ~ '^[0-9a-f]{64}$'),
    source jsonb NOT NULL,
    input_count integer NOT NULL CHECK (input_count >= 0),
    inserted integer NOT NULL CHECK (inserted >= 0),
    updated integer NOT NULL CHECK (updated >= 0),
    duplicate integer NOT NULL CHECK (duplicate >= 0),
    stale integer NOT NULL CHECK (stale >= 0),
    quarantined integer NOT NULL CHECK (quarantined >= 0),
    CHECK (input_count = inserted + updated + duplicate + stale + quarantined)
);

CREATE TABLE outcomes (
    batch text NOT NULL REFERENCES batches,
    record_index integer NOT NULL CHECK (record_index >= 0),
    feature_id text,
    outcome text NOT NULL CHECK (outcome IN ('inserted', 'updated', 'duplicate', 'stale', 'quarantined')),
    reason text,
    original text,
    PRIMARY KEY (batch, record_index),
    CHECK ((outcome = 'quarantined' AND reason IS NOT NULL AND original IS NOT NULL)
        OR (outcome <> 'quarantined' AND reason IS NULL AND original IS NULL))
);

CREATE VIEW quarantine AS
    SELECT batch, record_index, feature_id, reason, original
    FROM outcomes WHERE outcome = 'quarantined';

CREATE FUNCTION keep_receipts() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'batch receipts and outcomes are immutable';
END;
$$;

CREATE TRIGGER keep_batches BEFORE UPDATE OR DELETE OR TRUNCATE ON batches
    FOR EACH STATEMENT EXECUTE FUNCTION keep_receipts();
CREATE TRIGGER keep_outcomes BEFORE UPDATE OR DELETE OR TRUNCATE ON outcomes
    FOR EACH STATEMENT EXECUTE FUNCTION keep_receipts();
